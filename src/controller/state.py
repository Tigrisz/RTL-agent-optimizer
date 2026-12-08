"""运行状态：每轮记录、最优版本、落盘 JSON / JSONL / 报告。"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional


class RunState:
    def __init__(self, case: str, top: str, design_id: str, backend: str) -> None:
        self.case = case
        self.top = top
        self.design_id = design_id
        self.backend = backend
        self.baseline: Optional[Dict[str, Any]] = None
        self.best: Optional[Dict[str, Any]] = None
        self.constraints: Optional[Dict[str, Any]] = None
        self.usage_total: Dict[str, int] = {}
        self.model_calls = 0
        self.stop_reason = ""
        self.has_mock = False
        self.records: List[Dict[str, Any]] = []

    # ---- 记录 ----
    def add(self, record: Dict[str, Any]) -> None:
        self.records.append(record)
        if record.get("is_mock"):
            self.has_mock = True

    def last(self) -> Optional[Dict[str, Any]]:
        return self.records[-1] if self.records else None

    # ---- 落盘 ----
    def to_dict(self) -> Dict[str, Any]:
        return {
            "case": self.case,
            "top": self.top,
            "design_id": self.design_id,
            "backend": self.backend,
            "constraints": self.constraints,
            "usage_total": self.usage_total,
            "model_calls": self.model_calls,
            "stop_reason": self.stop_reason,
            "has_mock": self.has_mock,
            "baseline": self.baseline,
            "best": self.best,
            "records": self.records,
        }

    def save(self, workdir: str) -> None:
        os.makedirs(workdir, exist_ok=True)
        with open(os.path.join(workdir, "run.json"), "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, ensure_ascii=False, indent=2)
        with open(os.path.join(workdir, "records.jsonl"), "w", encoding="utf-8") as fh:
            for rec in self.records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        with open(os.path.join(workdir, "report.md"), "w", encoding="utf-8") as fh:
            fh.write(self.report() + "\n")

    # ---- 报告 ----
    def report(self) -> str:
        lines = [
            "# RTL 优化运行报告",
            "",
            f"- 用例：`{self.case}`  顶层：`{self.top}`  设计标识：`{self.design_id}`",
            f"- 候选生成后端：`{self.backend}`",
            f"- 停止原因：`{self.stop_reason}`",
        ]
        if self.constraints:
            limit = self.constraints.get("delay_limit")
            unit = self.constraints.get("delay_unit")
            if limit is None:
                lines.append("- 延时约束：无")
            else:
                lines.append(f"- 延时约束：≤ {limit} {unit}")
        if self.usage_total:
            lines.append(
                "- 模型用量：调用 {calls} 次，输入 {p} / 输出 {c} / 合计 {t} token".format(
                    calls=self.model_calls,
                    p=self.usage_total.get("prompt_tokens", 0),
                    c=self.usage_total.get("completion_tokens", 0),
                    t=self.usage_total.get("total_tokens", 0)))
        if self.has_mock:
            lines.append("- ⚠️ 本次运行包含 mock 数据，**不能作为真实验证/评估结果**。")
        lines.append("")
        if self.baseline:
            lines.append(f"- 基线：{self.baseline}")
        if self.best:
            lines.append(f"- 最优：{self.best}")
        lines += [
            "",
            "| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in self.records:
            hs = r.get("hw_score")
            hs_str = f"{hs:+.4f}" if isinstance(hs, (int, float)) else "-"
            lines.append(
                "| {it} | {rid} | {st} | {status} | {mock} | {dup} | {ver} | {area} | {delay} | {score} | {dec} | {why} |".format(
                    it=r.get("iteration"),
                    rid=r.get("run_id") or "-",
                    st=r.get("strategy") or "-",
                    status=r.get("status"),
                    mock="是" if r.get("is_mock") else "否",
                    dup="是" if r.get("is_duplicate") else "否",
                    ver=r.get("verify_status") or "-",
                    area=r.get("area"),
                    delay=r.get("delay"),
                    score=hs_str,
                    dec=r.get("decision"),
                    why=(r.get("reason") or "")[:40],
                )
            )
        return "\n".join(lines)
