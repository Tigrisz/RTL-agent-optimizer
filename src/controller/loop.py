"""A 的主控循环：调 D 生成候选 → B 验证 → C 评估 → 记录 → 选最优 → 停止。

接口对齐 D 模块调用.md：
    optimize(current_rtl, feedback, context, history_path, backend)
B/C 未接入时，对应步骤留空并如实记录，不伪造结果。
"""
from __future__ import annotations

import os
import shutil
import time
from typing import Any, Callable, Dict, Optional

from .modules import (fallback_optimize, load_evaluator, load_optimizer,
                      load_verifier)
from .state import RunState


class Controller:
    def __init__(self, workdir: str, case: str, top: str, design_id: str,
                 backend: str = "mock", max_iters: int = 3, patience: int = 2,
                 target_area: Optional[float] = None,
                 time_budget_s: float = 600.0,
                 log: Callable[[str], None] = print) -> None:
        self.workdir = workdir
        self.case = case
        self.top = top
        self.design_id = design_id
        self.backend = backend
        self.max_iters = max_iters
        self.patience = patience
        self.target_area = target_area
        self.time_budget_s = time_budget_s
        self.log = log

        self.optimizer, self.opt_note = load_optimizer()
        if self.optimizer is None:
            self.optimizer = fallback_optimize
        self.verifier, self.ver_note = load_verifier()
        self.evaluator, self.eval_note = load_evaluator()

    # ------------------------------------------------------------------
    def describe_modules(self) -> str:
        lines = []
        lines.append("D 候选生成：" + ("已接入 src.optimization.optimize"
                                       if self.opt_note == "" else
                                       f"未接入，使用占位实现（{self.opt_note}）"))
        lines.append("B 等价验证：" + ("已接入 src.verification.verify"
                                       if self.ver_note == "" else
                                       f"未接入，本轮跳过验证（{self.ver_note}）"))
        lines.append("C 综合评估：" + ("已接入 src.evaluation.evaluate"
                                       if self.eval_note == "" else
                                       f"未接入，本轮跳过评估（{self.eval_note}）"))
        return "\n".join(lines)

    # ------------------------------------------------------------------
    def run(self, baseline_path: str, parameters: Optional[Dict] = None,
            constraints: Optional[Dict] = None) -> RunState:
        parameters = parameters or {}
        constraints = constraints or {"delay_limit": None, "delay_unit": None}
        started = time.time()

        os.makedirs(self.workdir, exist_ok=True)
        history_path = os.path.join(self.workdir, "history.jsonl")

        state = RunState(self.case, self.top, self.design_id, self.backend)
        context = {
            "design_id": self.design_id,
            "top": self.top,
            "parameters": parameters,
            "constraints": constraints,
        }

        # ---- 基线评估（C 未接入就留空）----
        baseline_eval = None
        if self.evaluator is not None:
            try:
                baseline_eval = self.evaluator(baseline_path, constraints)
            except Exception as exc:  # noqa: BLE001
                self.log(f"[基线] 评估失败：{exc}")
        state.baseline = {
            "rtl": baseline_path,
            "evaluate": baseline_eval,
        }
        state.best = {"rtl": baseline_path, "source": "baseline",
                      "evaluate": baseline_eval, "iteration": 0}
        self.log(f"[基线] {baseline_path}")

        feedback: Optional[Dict] = None
        tried = []
        no_improve = 0
        stop_reason = "max_iters"
        current_rtl = baseline_path
        best_area = (baseline_eval or {}).get("area")

        for i in range(1, self.max_iters + 1):
            if time.time() - started > self.time_budget_s:
                stop_reason = "time_budget"
                break

            t0 = time.time()
            self.log(f"[{i}] 调 D 生成候选 ...")
            try:
                res = self.optimizer(
                    current_rtl=current_rtl,
                    feedback=feedback,
                    context=context,
                    history_path=history_path,
                    backend=self.backend,
                )
            except Exception as exc:  # noqa: BLE001
                res = {"status": "error", "candidate_path": None, "strategy": None,
                       "error_type": "optimizer_exception", "error_log": str(exc),
                       "is_mock": True, "is_duplicate": False}

            rec: Dict[str, Any] = {
                "iteration": i,
                "run_id": res.get("run_id"),
                "candidate_path": res.get("candidate_path"),
                "strategy": res.get("strategy"),
                "status": res.get("status"),
                "is_mock": bool(res.get("is_mock")),
                "is_duplicate": bool(res.get("is_duplicate")),
                "duplicate_of": res.get("duplicate_of"),
                "usage": res.get("usage"),
                "elapsed_s": round(time.time() - t0, 2),
                "verify_status": None,
                "equivalent": None,
                "area": None,
                "delay": None,
                "timing_met": None,
                "decision": "",
                "reason": "",
            }

            # ---- 生成失败 ----
            if res.get("status") != "success" or not res.get("candidate_path"):
                rec["decision"] = "error"
                rec["reason"] = f"{res.get('error_type')}: {res.get('error_log')}"
                state.add(rec)
                self.log(f"    生成失败：{rec['reason']}")
                no_improve += 1
                feedback = self._feedback(res, None, None, state, tried)
                if no_improve >= self.patience:
                    stop_reason = "no_improve"
                    break
                continue

            # ---- 重复候选 ----
            if res.get("is_duplicate"):
                rec["decision"] = "duplicate"
                rec["reason"] = f"与 {res.get('duplicate_of')} 重复"
                state.add(rec)
                self.log("    重复候选，跳过验证与评估")
                no_improve += 1
                tried.append(res.get("strategy"))
                feedback = self._feedback(res, None, None, state, tried)
                if no_improve >= self.patience:
                    stop_reason = "no_improve"
                    break
                continue

            # ---- B 验证 ----
            ver = None
            if self.verifier is not None:
                try:
                    ver = self.verifier(baseline_path, res["candidate_path"])
                except Exception as exc:  # noqa: BLE001
                    ver = {"status": "error", "equivalent": None,
                           "error_type": "verifier_exception", "error_log": str(exc)}
            if ver is not None:
                rec["verify_status"] = ver.get("status")
                rec["equivalent"] = ver.get("equivalent")

            # ---- C 评估（只有验证通过才做，遵循“先验证后评估”）----
            ev = None
            verified_ok = bool(ver and ver.get("status") == "success"
                               and ver.get("equivalent") is True)
            if verified_ok and self.evaluator is not None:
                try:
                    ev = self.evaluator(res["candidate_path"], constraints)
                except Exception as exc:  # noqa: BLE001
                    ev = {"status": "error", "area": None, "delay": None,
                          "timing_met": None, "error_type": "evaluator_exception",
                          "error_log": str(exc)}
            if ev is not None:
                rec["area"] = ev.get("area")
                rec["delay"] = ev.get("delay")
                rec["timing_met"] = ev.get("timing_met")

            # ---- 决策 ----
            decision, reason = self._decide(ver, ev, best_area, verified_ok)
            rec["decision"], rec["reason"] = decision, reason

            if decision == "accepted":
                best_area = rec["area"]
                best_path = os.path.join(self.workdir, "best.v")
                shutil.copyfile(res["candidate_path"], best_path)
                state.best = {"rtl": best_path, "source": res.get("run_id"),
                              "evaluate": ev, "iteration": i}
                current_rtl = res["candidate_path"]
                no_improve = 0
            else:
                no_improve += 1

            tried.append(res.get("strategy"))
            state.add(rec)
            self.log(f"    {decision}：{reason}")
            feedback = self._feedback(res, ver, ev, state, tried)

            if self.target_area is not None and best_area is not None \
                    and best_area <= self.target_area:
                stop_reason = "target_area"
                break
            if no_improve >= self.patience:
                stop_reason = "no_improve"
                break

        state.stop_reason = stop_reason
        state.save(self.workdir)
        return state

    # ------------------------------------------------------------------
    @staticmethod
    def _decide(ver, ev, best_area, verified_ok):
        if ver is None:
            return "unverified", "B 未接入，本轮不参与最优评选"
        if ver.get("status") in ("error", "timeout"):
            return "verify_error", f"验证工具{ver.get('status')}，不算不等价"
        if not verified_ok:
            return "rejected_verify", f"{ver.get('error_type')}: {(ver.get('error_log') or '')[:60]}"
        if ev is None:
            return "verified_no_eval", "C 未接入，无法判断面积/延时"
        if ev.get("status") != "success":
            return "eval_error", f"评估{ev.get('status')}：{ev.get('error_log')}"
        if ev.get("timing_met") is not True:
            return "rejected_timing", f"延时 {ev.get('delay')} 不满足约束"
        if best_area is not None and (ev.get("area") or 0) >= best_area:
            return "rejected_metric", f"面积 {ev.get('area')} 未优于当前最优 {best_area}"
        return "accepted", f"面积 {ev.get('area')} 下降且延时达标"

    # ------------------------------------------------------------------
    @staticmethod
    def _feedback(res, ver, ev, state, tried):
        return {
            "is_mock": bool(res.get("is_mock")) or ver is None or ev is None,
            "candidate_id": res.get("run_id"),
            "verify": ver,
            "evaluate": ev,
            "baseline": state.baseline,
            "tried_strategies": [t for t in tried if t],
        }
