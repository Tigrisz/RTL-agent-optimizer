import logging
import os
import re
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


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


def _resolve_tools():
    """延迟加载并校验 YOSYS_BIN 与 LIB_FILE，避免顶层 import 时崩溃。"""
    _apply_env_file(_PROJECT_ROOT / ".env", override=False)
    _apply_env_file(_PROJECT_ROOT / "tools.env", override=True)

    yosys_bin = os.getenv("YOSYS_BIN")
    lib_file = os.getenv("LIB_FILE")

    if not yosys_bin or not Path(yosys_bin).exists():
        return None, None, "config_error", f"Yosys 路径未正确配置 (tools.env -> YOSYS_BIN): {yosys_bin}"
    if not lib_file or not Path(lib_file).exists():
        return None, None, "config_error", f"Liberty 文件路径未正确配置 (tools.env -> LIB_FILE): {lib_file}"
    return yosys_bin, lib_file, None, None


def _quoted(path: str) -> str:
    return '"' + str(path).replace("\\", "/").replace('"', '\\"') + '"'


def _strip_comments(text: str) -> str:
    return re.sub(r"//[^\n]*|/\*[\s\S]*?\*/", " ", text)


def _error_result(
    error_type: str,
    error_log: str,
    *,
    status: str = "error",
    report_path: str | None = None,
    runtime: float | None = None,
) -> dict:
    res = {
        "status": status,
        "area": None,
        "area_unit": "um^2",
        "delay": None,
        "delay_unit": "ns",
        "abc_delay_ps": None,
        "delay_ltp": None,
        "critical_path": None,
        "timing_met": None,
        "cell_count": None,
        "cell_area": {},
        "seq_area": None,
        "seq_area_ratio": None,
        "report_path": report_path,
        "error_type": error_type,
        "error_log": error_log,
    }
    if runtime is not None:
        res["runtime"] = runtime
    return res


@lru_cache(maxsize=4)
def _load_cell_areas(lib_path: str) -> dict[str, float]:
    """从 liberty 文件里解析每个标准单元的面积，结果缓存。"""
    if not lib_path or not Path(lib_path).is_file():
        return {}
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


def _parse_stat_and_timing(output: str, lib_path: str = "") -> dict:
    """解析 Yosys 0.71 / 0.52 stat -liberty 与 ABC stime / ltp 输出。"""
    area = None
    area_matches = re.findall(r"Chip area for module.*?:\s*([0-9.eE+-]+)", output)
    if area_matches:
        area = float(area_matches[-1])

    seq_area = None
    seq_area_ratio = None
    seq_matches = re.findall(
        r"of which used for sequential elements:\s*([0-9.eE+-]+)\s*\(([0-9.eE+-]+)%\)",
        output,
    )
    if seq_matches:
        seq_area = float(seq_matches[-1][0])
        seq_area_ratio = round(float(seq_matches[-1][1]) / 100.0, 4)

    delay_ltp = None
    critical_path = None
    ltp_headers = list(re.finditer(r"Longest topological path.*?length=(\d+).*?\n", output))
    if ltp_headers:
        last_ltp = ltp_headers[-1]
        delay_ltp = int(last_ltp.group(1))
        path_nodes = []
        for line in output[last_ltp.end():].splitlines():
            m_node = re.match(r"^\s*\d+:\s*(.+?)\s*$", line)
            if not m_node:
                break
            node = re.sub(r"\s*\(via\s+.*\)$", "", m_node.group(1).strip())
            node = node.replace("$0\\", "").lstrip("\\").strip()
            path_nodes.append(node)
        if path_nodes:
            critical_path = {
                "start": path_nodes[0],
                "end": path_nodes[-1],
                "length": delay_ltp,
            }

    abc_delay_ps = None
    delay = None
    delay_matches = re.findall(r"ABC:.*?\bDelay\s*=\s*([0-9.eE+-]+)\s*ps\b", output)
    if delay_matches:
        raw_ps = float(delay_matches[-1])
        abc_delay_ps = round(raw_ps, 2)
        delay = round(raw_ps / 1000.0, 4)
    elif re.search(r"Don't call ABC as there is nothing to map", output, re.I):
        abc_delay_ps = 0.0
        delay = 0.0

    cell_count = None
    cell_area: dict[str, float] = {}
    chip_pos = output.rfind("Chip area for module")
    search_space = output[:chip_pos] if chip_pos > 0 else output

    # Yosys 0.71 table format:
    #      74   46.816 cells
    #      24        -   $scopeinfo
    #      11    5.852   INV_X1
    headers_071 = list(
        re.finditer(r"(?m)^\s*\d+\s+(?:[0-9.eE+-]+|-)\s+cells\s*$", search_space)
    )
    if headers_071:
        last_hdr = headers_071[-1]
        tail_lines = search_space[last_hdr.end():].splitlines()
        mapped_count = 0
        unit_areas = None
        for line in tail_lines:
            if not line.strip():
                if mapped_count > 0:
                    break
                continue
            row = re.match(r"^\s*(\d+)\s+([0-9.eE+-]+|-)\s+([A-Za-z0-9_$.\\]+)\s*$", line)
            if not row:
                break
            cnt = int(row.group(1))
            area_tok = row.group(2)
            cell_name = row.group(3)
            if cell_name.startswith("$"):
                continue
            mapped_count += cnt
            if area_tok != "-":
                c_area = float(area_tok)
            else:
                if unit_areas is None:
                    unit_areas = _load_cell_areas(lib_path)
                c_area = cnt * unit_areas.get(cell_name, 0.0)
            cell_area[cell_name] = round(cell_area.get(cell_name, 0.0) + c_area, 3)
        cell_count = mapped_count
        cell_area = dict(sorted(cell_area.items(), key=lambda kv: kv[1], reverse=True))
    else:
        # Yosys 0.52 fallback:
        blocks = list(
            re.finditer(
                r"Number of cells:\s*(\d+)\n((?:\s+[A-Za-z0-9_$]+\s+\d+\s*\n)+)",
                search_space,
            )
        )
        if blocks:
            last = blocks[-1]
            cell_count = int(last.group(1))
            counts = {
                cell: int(count)
                for cell, count in re.findall(r"(?m)^\s+([A-Za-z0-9_$]+)\s+(\d+)\s*$", last.group(2))
                if not cell.startswith("$")
            }
            unit_areas = _load_cell_areas(lib_path)
            cell_area = {
                cell: round(count * unit_areas.get(cell, 0.0), 3)
                for cell, count in counts.items()
            }
            cell_area = dict(sorted(cell_area.items(), key=lambda kv: kv[1], reverse=True))

    return {
        "area": area,
        "seq_area": seq_area,
        "seq_area_ratio": seq_area_ratio,
        "delay_ltp": delay_ltp,
        "critical_path": critical_path,
        "abc_delay_ps": abc_delay_ps,
        "delay": delay,
        "cell_count": cell_count,
        "cell_area": cell_area,
    }


def evaluate(rtl_path: str, constraints: dict | None = None) -> dict:
    """模块 C：调用 Yosys + ABC stime 评估 RTL 的映射面积与物理延时（ns）。"""
    start_time = time.time()
    constraints = constraints or {}

    yosys_bin, lib_file, err_type, err_msg = _resolve_tools()
    if err_type:
        logger.error(err_msg)
        return _error_result(err_type, err_msg, runtime=round(time.time() - start_time, 2))

    delay_limit = constraints.get("delay_limit")
    req_unit = str(constraints.get("delay_unit") or "ns").lower()
    timeout_s = constraints.get("timeout_seconds") or 60

    top_module = constraints.get("top")
    if isinstance(top_module, str):
        top_module = top_module.strip() or None
    else:
        top_module = None

    try:
        rtl_content = Path(rtl_path).read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        msg = f"读取 RTL 文件失败: {exc}"
        logger.error(msg)
        return _error_result("io_error", msg, runtime=round(time.time() - start_time, 2))

    if top_module is None:
        stripped = _strip_comments(rtl_content)
        match = re.search(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)", stripped)
        if not match:
            msg = f"无法从 RTL 文件中解析出模块名: {rtl_path}"
            logger.error(msg)
            return _error_result("missing_top", msg, runtime=round(time.time() - start_time, 2))
        top_module = match.group(1)

    report_dir_cfg = constraints.get("report_dir")
    save_dir = Path(report_dir_cfg) if report_dir_cfg else (_PROJECT_ROOT / "runs" / "eval_reports")
    save_dir.mkdir(parents=True, exist_ok=True)
    file_stem = Path(rtl_path).stem
    timestamp = int(time.time() * 1000)
    final_report_path = save_dir / f"{file_stem}_{timestamp}.log"

    with tempfile.TemporaryDirectory() as tmpdir:
        ys_script = Path(tmpdir) / "run.ys"
        q_lib = _quoted(lib_file)
        q_rtl = _quoted(str(Path(rtl_path).resolve()))
        yosys_script_content = "\n".join(
            [
                f"read_liberty -ignore_miss_func {q_lib}",
                f"read_verilog -sv {q_rtl}",
                f"synth -top {top_module} -flatten",
                "ltp -noff",
                f"dfflibmap -liberty {q_lib}",
                f'abc -liberty {q_lib} -script "+strash;&get -n;&fraig -x;&put;scorr;dc2;dretime;strash;&get -n;&dch -f;&nf;&put;topo;stime"',
                f"stat -liberty {q_lib}",
                "",
            ]
        )
        ys_script.write_text(yosys_script_content, encoding="utf-8")

        try:
            result = subprocess.run(
                [yosys_bin, "-s", str(ys_script)],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout_s,
            )
            final_report_path.write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")

            if result.returncode != 0:
                err_tail = (result.stderr or result.stdout)[-1000:]
                logger.warning(f"Yosys 综合失败: {err_tail}")
                return _error_result(
                    "synthesis_error",
                    err_tail,
                    report_path=str(final_report_path),
                    runtime=round(time.time() - start_time, 2),
                )

            parsed = _parse_stat_and_timing(result.stdout, lib_file)
            area = parsed["area"]
            delay = parsed["delay"]
            abc_delay_ps = parsed["abc_delay_ps"]
            delay_ltp = parsed["delay_ltp"]

            if area is None or delay is None:
                msg = f"未能从 Yosys 输出中解析出有效面积或延时 (area={area}, delay={delay})"
                logger.warning(msg)
                return _error_result(
                    "metric_parse_error",
                    msg,
                    report_path=str(final_report_path),
                    runtime=round(time.time() - start_time, 2),
                )

            timing_met = None
            if delay_limit is not None:
                if req_unit == "ltp":
                    timing_met = bool(delay_ltp <= delay_limit) if delay_ltp is not None else None
                elif req_unit == "ps":
                    timing_met = bool(abc_delay_ps <= delay_limit)
                else:
                    timing_met = bool(delay <= delay_limit)

            return {
                "status": "success",
                "area": area,
                "area_unit": "um^2",
                "delay": delay,
                "delay_unit": "ns",
                "abc_delay_ps": abc_delay_ps,
                "delay_ltp": delay_ltp,
                "critical_path": parsed["critical_path"],
                "timing_met": timing_met,
                "cell_count": parsed["cell_count"],
                "cell_area": parsed["cell_area"],
                "seq_area": parsed["seq_area"],
                "seq_area_ratio": parsed["seq_area_ratio"],
                "report_path": str(final_report_path),
                "error_type": None,
                "error_log": None,
                "runtime": round(time.time() - start_time, 2),
            }

        except subprocess.TimeoutExpired:
            msg = f"Yosys 执行超时 ({timeout_s}s)"
            logger.warning(msg)
            return _error_result(
                "timeout",
                msg,
                status="timeout",
                runtime=round(time.time() - start_time, 2),
            )
        except Exception as exc:
            msg = f"评估过程发生异常: {exc}"
            logger.error(msg)
            return _error_result(
                "evaluator_exception",
                msg,
                runtime=round(time.time() - start_time, 2),
            )
