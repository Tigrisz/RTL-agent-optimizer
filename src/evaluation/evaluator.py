import subprocess
import tempfile
import os
import re
import time
import logging
from functools import lru_cache
from pathlib import Path
from .sta import METHOD, measure, timing_ports


def _apply_env_file(path: Path, override: bool) -> None:
    """不依赖第三方库，直接解析 KEY=VALUE 配置。"""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if not key:
            continue
        value = value.strip().strip('"').strip("'")
        if override or key not in os.environ:
            os.environ[key] = value


# --- 环境配置加载（标准库实现，不需要 python-dotenv）---
_project_root = Path(__file__).resolve().parent.parent.parent
_apply_env_file(_project_root / ".env", override=False)
_apply_env_file(_project_root / "tools.env", override=True)

YOSYS_BIN = os.getenv("YOSYS_BIN")
LIBERTY_FILE = os.getenv("LIB_FILE")

if not YOSYS_BIN or not Path(YOSYS_BIN).exists():
    raise RuntimeError(f"Yosys 路径未正确配置 (tools.env -> YOSYS_BIN): {YOSYS_BIN}")
if not LIBERTY_FILE or not Path(LIBERTY_FILE).exists():
    raise RuntimeError(f"Liberty 文件路径未正确配置 (tools.env -> LIBERTY_FILE): {LIBERTY_FILE}")

logger = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _load_cell_areas(lib_path):
    """从 liberty 文件里解析每个标准单元的面积，结果缓存。"""
    text = Path(lib_path).read_text(encoding="utf-8", errors="replace")
    areas = {}
    for match in re.finditer(r"\bcell\s*\(\s*([A-Za-z0-9_]+)\s*\)\s*\{", text):
        name = match.group(1)
        start = match.end() - 1
        depth = 0
        index = start
        while index < len(text):
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
                if depth == 0:
                    break
            index += 1
        body = text[start:index]
        area_match = re.search(r"\barea\s*:\s*([0-9.eE+-]+)\s*;", body)
        if area_match:
            areas[name] = float(area_match.group(1))
    return areas

def evaluate(rtl_path: str, constraints: dict) -> dict:
    """
    模块 C：调用 Yosys 评估 RTL 的面积和逻辑深度。
    """
    start_time = time.time()
    
    delay_limit = constraints.get("delay_limit") if constraints else None
    
    top_module = None
    try:
        rtl_content = Path(rtl_path).read_text()
        # 匹配 module 后面的第一个单词作为模块名
        match = re.search(r"module\s+(\w+)", rtl_content)
        if match:
            top_module = (constraints or {}).get("top") or match.group(1)
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top_module):
                raise ValueError("Invalid top module name")
        else:
            # 如果正则没匹配到，说明代码可能被改坏了，或者不是合法的 Verilog
            logger.error(f"无法从 RTL 文件中解析出模块名: {rtl_path}")
            return {"status": "error", "area": None, "delay": None, "timing_met": None}
    except Exception as e:
        logger.error(f"读取 RTL 文件失败: {e}")
        return {"status": "error", "area": None, "delay": None, "timing_met": None}

    with tempfile.TemporaryDirectory() as tmpdir:
        ys_script = Path(tmpdir) / "run.ys"
        mapped = Path(tmpdir) / "mapped.v"
        
        # 使用从环境变量读取的 LIBERTY_FILE
        yosys_script_content = f"""
        read_liberty -ignore_miss_func "{LIBERTY_FILE}"
        read_verilog -sv "{rtl_path}"
        
        synth -top {top_module} -flatten
        
        ltp -noff
        
        dfflibmap -liberty "{LIBERTY_FILE}"
        abc -liberty "{LIBERTY_FILE}"
        
        stat -liberty "{LIBERTY_FILE}"
        write_verilog -noattr -noexpr -simple-lhs "{mapped}"
        """
        ys_script.write_text(yosys_script_content)

        try:
            # 使用从环境变量读取的 YOSYS_BIN
            result = subprocess.run(
                [YOSYS_BIN, "-s", str(ys_script)],
                capture_output=True,
                text=True,
                timeout=30
            )
            
            save_dir = Path("experiments/reports")
            save_dir.mkdir(parents=True, exist_ok=True)
            file_stem = Path(rtl_path).stem
            # 使用毫秒级时间戳（乘以1000），解决同一秒内覆盖的问题
            timestamp = int(time.time() * 1000)
            final_report_path = save_dir / f"{file_stem}_{timestamp}.log"
            final_report_path.write_text(result.stdout + "\n" + result.stderr)
            
            if result.returncode != 0:
                logger.warning(f"Yosys 综合失败: {result.stderr}")
                return {"status": "error", "area": None, "delay": None, "timing_met": None, "report_path": str(final_report_path)}
            
            output = result.stdout
            
            area = None
            area_match = re.search(r"Chip area for module.*?:\s*([\d\.]+)", output)
            if area_match:
                area = float(area_match.group(1))
            
            delay = None
            ltp_match = re.search(r"Longest topological path.*?length=(\d+)", output)
            if ltp_match:
                delay = int(ltp_match.group(1))

            cell_count = None
            cell_area = {}
            # Yosys 会打印多个 "Number of cells"：synth 之后是内部门（$_AND_ 等），
            # 真正映射到标准单元的是 "Chip area" 前面那一块，取最后一个。
            chip_pos = output.rfind("Chip area for module")
            search_space = output[:chip_pos] if chip_pos > 0 else output
            blocks = list(re.finditer(
                r"Number of cells:\s*(\d+)\n((?:\s+[A-Za-z0-9_$]+\s+\d+\s*\n)+)",
                search_space))
            if blocks:
                last = blocks[-1]
                cell_count = int(last.group(1))
                counts = {cell: int(count) for cell, count in
                          re.findall(r"(?m)^\s+([A-Za-z0-9_$]+)\s+(\d+)\s*$", last.group(2))}
                unit_areas = _load_cell_areas(LIBERTY_FILE)
                cell_area = {cell: round(count * unit_areas.get(cell, 0.0), 3)
                             for cell, count in counts.items()}
                cell_area = dict(sorted(cell_area.items(), key=lambda kv: kv[1], reverse=True))

            timing_met = None
            if delay_limit is not None and delay is not None:
                timing_met = bool(delay <= delay_limit)
            try:
                clock, reset = timing_ports(rtl_content, constraints or {})
                timing = measure(mapped, LIBERTY_FILE, top_module, clock, reset,
                                 final_report_path.with_suffix(".sta.log"))
            except ValueError as exc:
                timing = dict(real_delay_ns=None, real_delay_status="unsupported",
                              real_delay_method=METHOD, real_delay_paths_ns={},
                              real_delay_report_path=None, real_delay_error=str(exc))
            if delay_limit is not None and (constraints or {}).get("delay_unit") == "ns":
                actual = timing.get("real_delay_ns")
                timing_met = actual <= delay_limit if actual is not None else None
            return {
                "status": "success",
                "area": area,
                "delay": delay,
                "timing_met": timing_met,
                "cell_count": cell_count,
                "cell_area": cell_area,
                "report_path": str(final_report_path),
                "runtime": round(time.time() - start_time, 2),
                **timing,
            }

        except subprocess.TimeoutExpired:
            logger.warning("Yosys 执行超时 (30s)")
            return {"status": "timeout", "area": None, "delay": None, "timing_met": None, "report_path": None}
        except Exception as e:
            logger.error(f"评估过程发生异常: {str(e)}")
            return {"status": "error", "area": None, "delay": None, "timing_met": None, "report_path": None}
