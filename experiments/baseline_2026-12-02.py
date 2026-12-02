"""生成 8 个公开用例的基线面积/延时表。

用法（项目根目录）：
    python3 experiments/baseline_2026-12-02.py

口径：
    area  = Yosys `stat -liberty` 的 Chip area（Nangate45 库单位，约等于 µm²）
    delay = `ltp` 最长拓扑路径长度（逻辑级数，不是 ns）
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.evaluation import evaluate  # noqa: E402


def detect_top(text):
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)
    match = re.search(r"(?m)^\s*module\s+([A-Za-z_][A-Za-z0-9_$]*)", text)
    return match.group(1) if match else "?"


def main():
    print(f"{'case':<6}{'module':<26}{'area':>10}{'ltp':>6}{'sec':>7}  status")
    print("-" * 62)
    for i in range(1, 9):
        path = os.path.join(ROOT, "benchmarks", "public", "opti_cases",
                            f"case{i}", "rtl.v")
        text = open(path, encoding="utf-8").read()
        res = evaluate(path, {"delay_limit": None, "delay_unit": "ltp"})
        print(f"{i:<6}{detect_top(text):<26}{str(res.get('area')):>10}"
              f"{str(res.get('delay')):>6}{str(res.get('runtime')):>7}  "
              f"{res.get('status')}")


if __name__ == "__main__":
    main()
