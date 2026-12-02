"""A 主控自测：验证流程、记录落盘、每轮都有决策。

不依赖仓库里的其他模块；跑之前会自动生成一个小 RTL。
"""
from __future__ import annotations

import json
import os
import shutil
import unittest

from src.controller.loop import Controller

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "tests", "_run")

RTL = """module opt_top #(
    parameter W = 8
) (
    input  wire [W-1:0] a,
    input  wire [W-1:0] b,
    output wire [2*W-1:0] y
);
    assign y = a * b;
endmodule
"""


class TestController(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(WORK, ignore_errors=True)
        os.makedirs(WORK, exist_ok=True)
        self.rtl = os.path.join(WORK, "opt_top.v")
        with open(self.rtl, "w", encoding="utf-8") as fh:
            fh.write(RTL)

    def tearDown(self):
        shutil.rmtree(WORK, ignore_errors=True)

    def test_runs_and_records(self):
        workdir = os.path.join(WORK, "case")
        ctrl = Controller(workdir=workdir, case="opt_top", top="opt_top",
                          design_id="self_test", backend="mock",
                          max_iters=3, patience=5, log=lambda _m: None)
        state = ctrl.run(self.rtl)

        self.assertTrue(state.records)
        self.assertEqual(state.stop_reason, "max_iters")
        self.assertTrue(os.path.isfile(os.path.join(workdir, "run.json")))
        self.assertTrue(os.path.isfile(os.path.join(workdir, "report.md")))

        with open(os.path.join(workdir, "run.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["design_id"], "self_test")
        self.assertTrue(data["has_mock"])
        for rec in data["records"]:
            # 每轮都必须有决策和原因，不能有空记录
            self.assertTrue(rec["decision"])
            self.assertTrue(rec["reason"])


if __name__ == "__main__":
    unittest.main()
