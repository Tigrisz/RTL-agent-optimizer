import subprocess
import tempfile
import os
import re
import time
import logging
from pathlib import Path
from dotenv import load_dotenv

# --- 环境配置加载 ---
_project_root = Path(__file__).resolve().parent.parent.parent
load_dotenv(_project_root / ".env")
load_dotenv(_project_root / "tools.env", override=True)

YOSYS_BIN = os.getenv("YOSYS_BIN")
LIBERTY_FILE = os.getenv("LIB_FILE")

if not YOSYS_BIN or not Path(YOSYS_BIN).exists():
    raise RuntimeError(f"Yosys 路径未正确配置 (tools.env -> YOSYS_BIN): {YOSYS_BIN}")
if not LIBERTY_FILE or not Path(LIBERTY_FILE).exists():
    raise RuntimeError(f"Liberty 文件路径未正确配置 (tools.env -> LIBERTY_FILE): {LIBERTY_FILE}")

logger = logging.getLogger(__name__)


# ---------- 单位转换：只对 ns 做保护，ps 为基准 ----------
def to_picoseconds(limit, unit):
    """将 delay_limit 转换为 ABC 所需的 ps。只处理 ns 到 ps 的转换。"""
    if limit is None:
        return None
    unit = str(unit).strip().lower() if unit else "ps"
    if unit == "ns":
        return float(limit) * 1000.0
    elif unit == "ps":
        return float(limit)
    else:
        logger.warning(f"未知延时单位 '{unit}'，按 ps 处理。")
        return float(limit)


# ---------- 从 stime -p 日志中提取延时（单位 ps） ----------
def extract_stime_delay(log_text: str):
    """
    在 ABC 日志中定位 stime -p 的输出，并提取延时值（ps）。
    策略：先找 "stime -p" 之后的内容，再用多模式匹配 Delay 数值。
    """
    # 定位 stime -p 执行位置
    marker = "stime -p"
    pos = log_text.rfind(marker)
    if pos == -1:
        return None
    search_text = log_text[pos:]

    patterns = [
        r"Delay\s*[:=]\s*Delay\s*=\s*([\d.]+)",
        r"Delay\s*=\s*([\d.]+)",
        r"Delay\s*:\s*([\d.]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, search_text, re.IGNORECASE)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                continue
    return None


def _probe_has_ff(rtl_path: str, top_module: str):
    """轻量探测：synth 后检查网表中是否含触发器单元。返回 True/False，失败返回 None。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        probe_script = Path(tmpdir) / "probe.ys"
        probe_script.write_text(f"""
        read_liberty -ignore_miss_func {LIBERTY_FILE}
        read_verilog -sv {rtl_path}
        synth -top {top_module} -flatten
        stat
        """)
        try:
            result = subprocess.run(
                [YOSYS_BIN, "-s", str(probe_script)],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode != 0:
                return None
            # synth 后触发器单元类型名包含 DFF / SDFF / DFFE 等
            return bool(re.search(r"\$[_A-Z]*DFF", result.stdout))
        except Exception:
            return None

# ---------- 主评估函数 ----------
def evaluate(rtl_path: str, constraints: dict) -> dict:
    start_time = time.time()

    delay_limit = constraints.get("delay_limit") if constraints else None
    delay_unit = constraints.get("delay_unit") if constraints else None
    delay_target_ps = to_picoseconds(delay_limit, delay_unit)

    # 从 RTL 中解析 top module 名
    top_module = None
    try:
        rtl_content = Path(rtl_path).read_text()
        match = re.search(r"module\s+(\w+)", rtl_content)
        if match:
            top_module = match.group(1)
        else:
            logger.error(f"无法从 RTL 文件中解析出模块名: {rtl_path}")
            return {"status": "error", "area": None, "delay_ltp": None,
                    "delay": None, "timing_met": None}
    except Exception as e:
        logger.error(f"读取 RTL 文件失败: {e}")
        return {"status": "error", "area": None, "delay_ltp": None,
                "delay": None, "timing_met": None}

    with tempfile.TemporaryDirectory() as tmpdir:
        ys_script = Path(tmpdir) / "run.ys"

        # ---------- ABC 命令：根据是否有 -D 约束分支 ----------
        if delay_target_ps is not None:
            abc_script = (
                f"+strash; &get -n; &dch -f; &nf -D {int(round(delay_target_ps))}; "
                f"&put; stime -p"
            )
        else:
            abc_script = "+strash; &get -n; &dch -f; &nf; &put; stime -p"
        
    
        # ---------- Yosys 脚本 ----------
        
        has_ff = _probe_has_ff(rtl_path, top_module)

        if has_ff:
         # 时序电路：一条 select 命令内完成“压入所有触发器 + 展开输出锥 + 遇任意 *DFF* 停止”
            ltp_block = (
                "select t:$*DFF* %co*:-$*DFF*\n"
                "select -count\n"
                "ltp -noff\n"
                "select *"
            )
        elif has_ff is False:
        # 纯组合电路：直接对全设计统计拓扑深度
            ltp_block = "ltp -noff"
        else:
            # 探测失败，保守走全设计
            ltp_block = "ltp -noff"
        
        
        yosys_script_content = f"""
        read_liberty -ignore_miss_func {LIBERTY_FILE}
        read_verilog -sv {rtl_path}
        synth -top {top_module} -flatten

        {ltp_block}

        dfflibmap -liberty {LIBERTY_FILE}
        abc -liberty {LIBERTY_FILE} -script "{abc_script}"
        stat -liberty {LIBERTY_FILE}
        """
        
        ys_script.write_text(yosys_script_content)

        try:
            result = subprocess.run(
                [YOSYS_BIN, "-s", str(ys_script)],
                capture_output=True,
                text=True,
                timeout=30,
            )

            save_dir = Path("experiments/reports")
            save_dir.mkdir(parents=True, exist_ok=True)
            file_stem = Path(rtl_path).stem
            timestamp = int(time.time() * 1000)
            final_report_path = save_dir / f"{file_stem}_{timestamp}.log"
            final_report_path.write_text(result.stdout + "\n" + result.stderr)

            if result.returncode != 0:
                logger.warning(f"Yosys 综合失败: {result.stderr}")
                return {"status": "error", "area": None, "delay_ltp": None,
                        "delay": None, "timing_met": None,
                        "report_path": str(final_report_path)}

            output = result.stdout

            # ---------- 面积 ----------
            area = None
            area_match = re.search(r"Chip area for module.*?:\s*([\d\.]+)", output)
            if area_match:
                area = float(area_match.group(1))

            # ---------- 判断设计是否含触发器，用于选择 delay_ltp 来源 ----------
          

            delay_ltp = None
            ltp_matches = re.findall(
                r"Longest topological path.*?length=(\d+)", output
            )
            if ltp_matches:
                delay_ltp = int(ltp_matches[0])

            # ---------- stime 延时（ps -> ns） ----------
            delay_ps = extract_stime_delay(output)
            delay_ns = round(delay_ps / 1000.0, 4) if delay_ps is not None else None

            # ---------- timing_met ----------
            timing_met = None
            timing_met = None
            if delay_limit is not None and delay_ps is not None:
                limit_ps = to_picoseconds(delay_limit, delay_unit)
                if limit_ps is not None:
                    timing_met = delay_ps <= limit_ps

            return {
                "status": "success",
                "area": area,
                "delay_ltp": delay_ltp,
                "delay": delay_ns,
                "timing_met": timing_met,
                "report_path": str(final_report_path),
                "runtime": round(time.time() - start_time, 2),
            }

        except subprocess.TimeoutExpired:
            logger.warning("Yosys 执行超时 (30s)")
            return {"status": "timeout", "area": None, "delay_ltp": None,
                    "delay": None, "timing_met": None, "report_path": None}
        except Exception as e:
            logger.error(f"评估过程发生异常: {str(e)}")
            return {"status": "error", "area": None, "delay_ltp": None,
                    "delay": None, "timing_met": None, "report_path": None}
