"""Pre-layout timing on the same mapped netlist used for area evaluation."""

import math
import os
from pathlib import Path
import re
import shutil
import subprocess

METHOD = "OpenSTA Liberty pre-layout max path"
PERIOD_NS = 10.0

_PATH_CLASSES = ("input_to_output", "input_to_register", "register_to_register", "register_to_output")
_CLOCK_EVENT = r"\balways(?:_ff)?\s*@\s*\(\s*(?:posedge|negedge)\s+([A-Za-z_]\w*)([^)]*)"
_SIGNAL = r"[A-Za-z_][A-Za-z0-9_$]*"


def timing_ports(source, constraints):
    """Prefer benchmark metadata. Infer simple single-clock event controls otherwise."""
    source = re.sub(r"//[^\n]*|/\*.*?\*/", "", source, flags=re.S)
    events = re.findall(_CLOCK_EVENT, source)
    discovered = {clock for clock, _ in events}
    if len(discovered) > 1:
        raise ValueError("Multiple RTL clocks require a project-specific timing setup")
    clock = constraints.get("clock") or next(iter(discovered), None)
    reset = constraints.get("reset")
    if reset is None:
        for _, tail in events:
            edge = re.search(r"(?:posedge|negedge)\s+([A-Za-z_]\w*)", tail)
            if edge:
                reset = edge[1]
                break
    if any(not isinstance(x, str) or not re.fullmatch(_SIGNAL, x) for x in (clock, reset) if x):
        raise ValueError("Unsupported clock or reset identifier")
    return clock, reset


def _tcl_string(value):
    result = str(value)
    for char in '\\\"$[]':
        result = result.replace(char, "\\" + char)
    return f'"{result}"'


def measure(netlist, liberty, top, clock, reset, report):
    """Measure max path budgets with an ideal reference clock and zero I/O delays."""
    fields = dict(real_delay_ns=None, real_delay_status="error",
                  real_delay_method=METHOD, real_delay_paths_ns={},
                  real_delay_report_path=None, real_delay_error=None, real_delay_tool_version=None)
    sta = os.getenv("OPENSTA_BIN") or shutil.which("sta") or shutil.which("opensta")
    if not sta:
        return dict(fields, real_delay_status="tool_unavailable",
                    real_delay_error="Set OPENSTA_BIN or install OpenSTA (sta).")

    clock_port = f"[get_ports {_tcl_string(clock)}]" if clock else "{}"
    excluded = " ".join(_tcl_string(port) for port in (clock, reset) if port)
    commands = f"""
if {{[catch {{
    read_liberty {_tcl_string(liberty)}
    read_verilog {_tcl_string(netlist)}
    link_design {_tcl_string(top)}
    set_cmd_units -time ns
    set clock_ports {clock_port}
    if {{"{1 if clock else 0}" eq "1" && [llength $clock_ports] != 1}} {{
        error "The configured clock must identify exactly one input port"
    }}
    create_clock -name benchmark_clock -period {PERIOD_NS} {{*}}$clock_ports
    set excluded [list {excluded}]
    set pi [list]
    foreach port [all_inputs] {{
        if {{[lsearch -exact $excluded [get_full_name $port]] < 0}} {{ lappend pi $port }}
    }}
    set po [all_outputs]
    if {{[llength $pi]}} {{ set_input_delay -clock benchmark_clock 0 $pi }}
    if {{[llength $po]}} {{ set_output_delay -clock benchmark_clock 0 $po }}
    set rc [all_registers -clock_pins]
    set rd [all_registers -data_pins]
    if {{[llength $rc] != [llength [all_registers -clock [get_clocks benchmark_clock] -clock_pins]]}} {{
        error "One or more mapped registers are not clocked by the configured clock"
    }}
    proc measure_class {{class from to}} {{
        if {{![llength $from] || ![llength $to]}} {{ return }}
        set paths [find_timing_paths -from $from -to $to -path_delay max]
        foreach path $paths {{
            set value [expr {{{PERIOD_NS} - [get_property $path slack]}}]
            puts [format "RTL_DELAY_NS %s %.9f" $class $value]
        }}
        if {{[llength $paths]}} {{
            report_checks -from $from -to $to -path_delay max -digits 6
        }}
    }}
    measure_class input_to_output $pi $po
    measure_class input_to_register $pi $rd
    measure_class register_to_register $rc $rd
    measure_class register_to_output $rc $po
}} message]}} {{
    puts stderr "RTL_STA_ERROR $message"
    exit 1
}}
exit 0
"""
    netlist = Path(netlist)
    script = netlist.with_name("timing.tcl")
    try:
        # Old OpenSTA needs plain net declarations. Signedness no longer affects
        # connectivity once arithmetic has been mapped to Liberty cells.
        verilog = netlist.read_text(encoding="utf-8")
        plain = re.sub(r"(?m)^([ \t]*(?:wire|input|output|inout)\s+)signed\s+", r"\1", verilog)
        if plain != verilog:
            netlist.write_text(plain, encoding="utf-8")
        script.write_text(commands, encoding="utf-8")
        process = subprocess.run([sta, "-no_init", str(script)], text=True, encoding="utf-8",
                                 errors="replace", capture_output=True, timeout=30)
        output = process.stdout + "\n" + process.stderr
        report.write_text(output, encoding="utf-8")
        fields["real_delay_report_path"] = str(report)
    except subprocess.TimeoutExpired:
        return dict(fields, real_delay_status="timeout", real_delay_error="OpenSTA exceeded 30 seconds.")
    except OSError as exc:
        return dict(fields, real_delay_error=str(exc))
    version = re.search(r"(?m)^OpenSTA\s+(\S+)", output)
    if version:
        fields["real_delay_tool_version"] = version[1]
    if process.returncode or re.search(r"(?im)^(?:Error|RTL_STA_ERROR)\b|module .+ not found|black box", output):
        return dict(fields, real_delay_error="OpenSTA could not analyze a fully mapped design. See report.")
    values = {}
    for name, raw in re.findall(r"(?m)^RTL_DELAY_NS (\w+) ([+-]?\d+\.\d+)\s*$", output):
        delay = float(raw)
        if name in _PATH_CLASSES and math.isfinite(delay):
            values[name] = max(delay, values.get(name, 0.0))
    if not values:
        return dict(fields, real_delay_status="no_paths", real_delay_error="No constrained data paths found.")
    return dict(fields, real_delay_ns=max(values.values()), real_delay_status="success",
                real_delay_paths_ns=values)
