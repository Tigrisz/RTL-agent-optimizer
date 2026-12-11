"""A 的主控循环：调 D 生成候选 → B 验证 → C 评估 → 记录 → 选最优 → 停止。

接口（与 B/C/D 的实际实现对齐）：
    D: optimize(current_rtl, feedback, context, history_path, backend)
    B: verify(golden_rtl, candidate_rtl, config=None)
    C: evaluate(rtl_path, constraints)
B/C 未接入时，对应步骤留空并如实记录，不伪造结果。
"""
from __future__ import annotations

import inspect
import os
import shutil
import time
from typing import Any, Callable, Dict, Optional

from .modules import (fallback_optimize, load_evaluator, load_optimizer,
                      load_verifier)
from .state import RunState


def _accepts_config(fn: Callable[..., Any]) -> bool:
    """判断 verify() 是否支持第三个 config 参数。"""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    params = list(sig.parameters.values())
    if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params):
        return True
    if "config" in sig.parameters:
        return True
    positional = [p for p in params
                  if p.kind in (inspect.Parameter.POSITIONAL_ONLY,
                                inspect.Parameter.POSITIONAL_OR_KEYWORD)]
    return len(positional) >= 3


class Controller:
    def __init__(self, workdir: str, case: str, top: str, design_id: str,
                 backend: str = "mock", max_iters: int = 3, patience: int = 2,
                 target_area: Optional[float] = None,
                 time_budget_s: float = 600.0,
                 verify_config: Optional[Dict[str, Any]] = None,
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
        self.verify_config = dict(verify_config or {})
        self.log = log

        self.optimizer, self.opt_note = load_optimizer()
        if self.optimizer is None:
            self.optimizer = fallback_optimize
        self.verifier, self.ver_note = load_verifier()
        self.evaluator, self.eval_note = load_evaluator()
        self._verifier_takes_config = (
            _accepts_config(self.verifier) if self.verifier is not None else False)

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
        if self.verifier is not None:
            lines.append("B 调用方式：" + ("三段式 verify(golden, candidate, config)"
                                           if self._verifier_takes_config else
                                           "两段式 verify(golden, candidate)"))
        return "\n".join(lines)

    # ------------------------------------------------------------------
    def run(self, baseline_path: str, parameters: Optional[Dict] = None,
            constraints: Optional[Dict] = None) -> RunState:
        parameters = parameters or {}
        constraints = dict(constraints or {"delay_limit": None,
                                           "delay_unit": None})
        constraints.setdefault("top", self.top)
        for control in ("clock", "reset"):
            if self.verify_config.get(control):
                constraints.setdefault(control, self.verify_config[control])
        has_timing_limit = constraints.get("delay_limit") is not None
        delay_unit = constraints.get("delay_unit")
        score_mode = os.getenv("D_ENGINE", "v2").lower() in {"v33", "v34", "v35"}
        if score_mode:
            from src.optimization.v33_engine import ppa_proxy
        best_ppa_proxy = 0.0
        started = time.time()

        os.makedirs(self.workdir, exist_ok=True)
        history_path = os.path.join(self.workdir, "history.jsonl")

        state = RunState(self.case, self.top, self.design_id, self.backend)
        state.constraints = dict(constraints)
        context = {
            "design_id": self.design_id,
            "top": self.top,
            "parameters": parameters,
            "constraints": constraints,
        }

        verify_cfg = dict(self.verify_config)
        if not verify_cfg.get("top"):
            verify_cfg["top"] = self.top

        # ---- 基线评估（C 未接入就留空）----
        baseline_eval = None
        if self.evaluator is not None:
            try:
                baseline_eval = self.evaluator(baseline_path, constraints)
            except Exception as exc:  # noqa: BLE001
                self.log(f"[基线] 评估失败：{exc}")
                baseline_eval = {"status": "error", "area": None, "delay": None,
                                 "timing_met": None, "error_type":
                                 "evaluator_exception", "error_log": str(exc)}

        # 基线先复制成 best.v：即使一轮都没接受，产物目录里也有可用的最优文件
        best_path = os.path.join(self.workdir, "best.v")
        try:
            shutil.copyfile(baseline_path, best_path)
        except OSError:
            best_path = baseline_path

        state.baseline = {
            "rtl": baseline_path,
            "evaluate": baseline_eval,
        }
        state.best = {"rtl": best_path, "source": "baseline",
                      "evaluate": baseline_eval, "iteration": 0}
        self.log(f"[基线] {baseline_path}")
        if baseline_eval:
            self.log(f"       面积={baseline_eval.get('area')} "
                     f"延时={baseline_eval.get('delay')} "
                     f"实际延时(ns)={baseline_eval.get('real_delay_ns')} "
                     f"timing_met={baseline_eval.get('timing_met')}")

        feedback: Optional[Dict] = None
        tried = []
        no_improve = 0
        stop_reason = "max_iters"
        current_rtl = baseline_path
        best_area = (baseline_eval or {}).get("area")
        # 连续被 B 判不等价的次数；用于限制“定点修复”的轮数
        consecutive_verify_fail = 0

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

            self._accumulate_usage(state, res.get("usage"))

            rec: Dict[str, Any] = {
                "iteration": i,
                "run_id": res.get("run_id"),
                "candidate_path": res.get("candidate_path"),
                "strategy": res.get("strategy"),
                "strategy_id": res.get("strategy_id"),
                "generation_source": res.get("source"),
                "status": res.get("status"),
                "is_mock": bool(res.get("is_mock")),
                "is_duplicate": bool(res.get("is_duplicate")),
                "duplicate_of": res.get("duplicate_of"),
                "usage": res.get("usage"),
                "elapsed_s": round(time.time() - t0, 2),
                "verify_status": None,
                "equivalent": None,
                "verify_method": None,
                "proof_level": None,
                "verify_error_type": None,
                "verify_error_log": None,
                "eval_status": None,
                "eval_error_log": None,
                "area": None,
                "delay": None,
                "delay_unit": delay_unit,
                "real_delay_ns": None,
                "real_delay_status": "not_evaluated",
                "real_delay_report_path": None,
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
                    if self._verifier_takes_config:
                        iteration_verify_cfg = dict(verify_cfg)
                        log_root = iteration_verify_cfg.get("run_dir") or os.path.join(self.workdir, "verification")
                        iteration_verify_cfg["run_dir"] = os.path.join(log_root, f"iter_{i:03d}")
                        ver = self.verifier(baseline_path, res["candidate_path"],
                                            iteration_verify_cfg)
                    else:
                        ver = self.verifier(baseline_path, res["candidate_path"])
                except Exception as exc:  # noqa: BLE001
                    ver = {"status": "error", "equivalent": None,
                           "error_type": "verifier_exception", "error_log": str(exc)}
            if ver is not None:
                rec["verify_status"] = ver.get("status")
                rec["equivalent"] = ver.get("equivalent")
                rec["verify_method"] = ver.get("verification_method")
                rec["proof_level"] = ver.get("proof_level")
                rec["verify_error_type"] = ver.get("error_type")
                rec["verify_error_log"] = (ver.get("error_log") or "")[:400] or None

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
                rec["eval_status"] = ev.get("status")
                rec["area"] = ev.get("area")
                rec["delay"] = ev.get("delay")
                rec["timing_met"] = ev.get("timing_met")
                rec["real_delay_ns"] = ev.get("real_delay_ns")
                rec["real_delay_status"] = ev.get("real_delay_status", "not_evaluated")
                rec["real_delay_report_path"] = ev.get("real_delay_report_path")
                rec["eval_error_log"] = (ev.get("error_log") or "")[:400] or None

            # ---- 决策 ----
            decision, reason = self._decide(ver, ev, None if score_mode else best_area, verified_ok,
                                            has_timing_limit)
            if score_mode and decision == "accepted":
                base = baseline_eval or {}
                score = ppa_proxy(ev.get("area"), ev.get("real_delay_ns"),
                                  base.get("area"), base.get("real_delay_ns"))
                rec["ppa_proxy"] = score
                if score is None:
                    decision, reason = "eval_error", "缺少基线或候选的 OpenSTA 延时"
                elif score <= best_ppa_proxy + 1e-7:
                    decision, reason = "rejected_metric", f"综合收益 {score:.3f} 未优于 {best_ppa_proxy:.3f}"
                else:
                    best_ppa_proxy = score
                    reason = f"面积和 OpenSTA 延时综合收益 {score:.3f}"
            rec["decision"], rec["reason"] = decision, reason

            repair = False
            if decision == "accepted":
                best_area = rec["area"]
                shutil.copyfile(res["candidate_path"], best_path)
                state.best = {"rtl": best_path, "source": res.get("run_id"),
                              "evaluate": ev, "iteration": i}
                current_rtl = res["candidate_path"]
                consecutive_verify_fail = 0
                no_improve = 0
            elif decision == "rejected_verify" and consecutive_verify_fail < 2:
                # 定点修复：把被拒的候选当作下一轮输入，只针对反例修补。
                # 修两轮还不行就放弃，回到已验证的最优版本换策略。
                consecutive_verify_fail += 1
                current_rtl = res["candidate_path"]
                repair = True
                rec["repair_round"] = consecutive_verify_fail
                no_improve += 1
            else:
                # 其它失败（超时、语法错、指标不达标）直接回到最优版本
                current_rtl = best_path
                consecutive_verify_fail = 0
                no_improve += 1

            tried.append(res.get("strategy"))
            state.add(rec)
            self.log(f"    {decision}：{reason}")
            reference_text = ""
            if repair:
                try:
                    with open(best_path, encoding="utf-8") as fh:
                        reference_text = fh.read()
                except OSError:
                    reference_text = ""
            feedback = self._feedback(res, ver, ev, state, tried, repair=repair,
                                      reference_rtl=reference_text)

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
    def _accumulate_usage(state: RunState, usage) -> None:
        """把每轮的 token 用量累加到整次运行的总账上。"""
        if not isinstance(usage, dict) or not usage:
            return
        counted = False
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = usage.get(key)
            if isinstance(value, int):
                state.usage_total[key] = state.usage_total.get(key, 0) + value
                counted = True
        if counted:
            state.model_calls += 1

    # ------------------------------------------------------------------
    @staticmethod
    def _decide(ver, ev, best_area, verified_ok, has_timing_limit=False):
        if ver is None:
            return "unverified", "B 未接入，本轮不参与最优评选"
        if ver.get("status") in ("error", "timeout"):
            return "verify_error", f"验证工具{ver.get('status')}，不算不等价"
        if not verified_ok:
            return "rejected_verify", (f"{ver.get('error_type')}: "
                                       f"{(ver.get('error_log') or '')[:60]}")
        if ev is None:
            return "verified_no_eval", "C 未接入，无法判断面积/延时"
        if ev.get("status") != "success":
            return "eval_error", f"评估{ev.get('status')}：{ev.get('error_log')}"
        timing_met = ev.get("timing_met")
        if timing_met is False:
            return "rejected_timing", f"延时 {ev.get('delay')} 超过设定上限"
        if has_timing_limit and timing_met is not True:
            return "rejected_timing", "有延时约束，但 C 没能给出达标结论"
        area = ev.get("area")
        if area is None:
            return "eval_error", "C 返回成功但没有面积数据"
        if best_area is not None and area >= best_area:
            return "rejected_metric", f"面积 {area} 未优于当前最优 {best_area}"
        return "accepted", f"面积 {area} 下降且延时达标"

    # ------------------------------------------------------------------
    @staticmethod
    def _feedback(res, ver, ev, state, tried, repair=False, reference_rtl=""):
        missing = [name for name, value in (("verify", ver), ("evaluate", ev))
                   if value is None]
        payload = {
            "repair": repair,
            # is_mock 只描述候选是否由模拟后端生成；某个阶段没跑用 missing_stages 表示。
            # 之前把“C 未运行”也算成 mock，会让模型误以为真实反例是演示数据。
            "is_mock": bool(res.get("is_mock")),
            "missing_stages": missing,
            "candidate_id": res.get("run_id"),
            "verify": ver,
            "evaluate": ev,
            "baseline": state.baseline,
            "tried_strategies": [t for t in tried if t],
        }
        if repair and reference_rtl:
            payload["reference_rtl"] = reference_rtl
        return payload
