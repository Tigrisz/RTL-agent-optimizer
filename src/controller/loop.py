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
                 objective: str = "score",
                 max_delay_ratio: float = 1.35,
                 max_area_ratio: float = 1.10,
                 reasoner_fallback: bool = False,
                 max_reasoner_calls: int = 1,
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
        self.objective = objective if objective in ("score", "area") else "score"
        self.max_delay_ratio = max_delay_ratio
        self.max_area_ratio = max_area_ratio
        self.reasoner_fallback = reasoner_fallback
        self.max_reasoner_calls = max(0, int(max_reasoner_calls))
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
    @staticmethod
    def _hw_score(base_eval: Optional[Dict[str, Any]],
                  cand_eval: Optional[Dict[str, Any]]) -> Optional[float]:
        """计算与评分公式一致的硬件综合收益：0.5 * 面积降幅 + 0.3 * 延时降幅。"""
        if not isinstance(base_eval, dict) or not isinstance(cand_eval, dict):
            return None
        b_area = base_eval.get("area")
        c_area = cand_eval.get("area")
        b_delay = base_eval.get("delay")
        c_delay = cand_eval.get("delay")
        if not (isinstance(b_area, (int, float)) and b_area > 0 and isinstance(c_area, (int, float))):
            return None
        if not (isinstance(b_delay, (int, float)) and isinstance(c_delay, (int, float))):
            return None
        area_gain = (b_area - c_area) / float(b_area)
        delay_gain = ((b_delay - c_delay) / float(b_delay)) if b_delay > 0 else 0.0
        return round(0.5 * area_gain + 0.3 * delay_gain, 6)

    # ------------------------------------------------------------------
    def run(self, baseline_path: str, parameters: Optional[Dict] = None,
            constraints: Optional[Dict] = None) -> RunState:
        parameters = parameters or {}
        constraints = dict(constraints or {"delay_limit": None,
                                           "delay_unit": None})
        has_timing_limit = constraints.get("delay_limit") is not None
        delay_unit = constraints.get("delay_unit")
        started = time.time()

        os.makedirs(self.workdir, exist_ok=True)
        history_path = os.path.join(self.workdir, "history.jsonl")

        state = RunState(self.case, self.top, self.design_id, self.backend)
        state.constraints = dict(constraints)

        verify_cfg = dict(self.verify_config)
        if not verify_cfg.get("top"):
            verify_cfg["top"] = self.top

        eval_constraints = dict(constraints)
        if not eval_constraints.get("top"):
            eval_constraints["top"] = self.top
        if not eval_constraints.get("report_dir"):
            eval_constraints["report_dir"] = os.path.join(self.workdir, "eval_reports")

        # ---- 基线评估（C 未接入就留空）----
        baseline_eval = None
        if self.evaluator is not None:
            try:
                baseline_eval = self.evaluator(baseline_path, eval_constraints)
            except Exception as exc:  # noqa: BLE001
                self.log(f"[基线] 评估失败：{exc}")
                baseline_eval = {"status": "error", "area": None, "delay": None,
                                 "timing_met": None, "error_type":
                                 "evaluator_exception", "error_log": str(exc)}
        if baseline_eval and state.constraints.get("delay_unit") is None:
            state.constraints["delay_unit"] = baseline_eval.get("delay_unit")
            eval_constraints["delay_unit"] = baseline_eval.get("delay_unit")
            delay_unit = state.constraints["delay_unit"]

        # 若未显式指定延时上限且基线延时有效，自动设置 1.35x 护栏上限（便于隐藏用例统一运行）
        if (not has_timing_limit and baseline_eval
                and baseline_eval.get("status") == "success"
                and isinstance(baseline_eval.get("delay"), (int, float))
                and baseline_eval["delay"] > 0):
            auto_limit = round(baseline_eval["delay"] * self.max_delay_ratio, 4)
            eval_constraints["delay_limit"] = auto_limit
            state.constraints["delay_limit"] = auto_limit
            baseline_eval["timing_met"] = True
            has_timing_limit = True

        context = {
            "design_id": self.design_id,
            "top": self.top,
            "parameters": parameters,
            "constraints": dict(state.constraints),
            "objective": self.objective,
        }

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
                      "evaluate": baseline_eval, "iteration": 0, "hw_score": 0.0}
        self.log(f"[基线] {baseline_path}")
        if baseline_eval:
            self.log(f"       面积={baseline_eval.get('area')} "
                     f"延时={baseline_eval.get('delay')} "
                     f"timing_met={baseline_eval.get('timing_met')}")

        feedback: Optional[Dict] = None
        tried = []
        no_improve = 0
        stop_reason = "max_iters"
        current_rtl = baseline_path
        base_area = (baseline_eval or {}).get("area")
        best_area = base_area
        best_hw_score = 0.0
        # 连续被 B 判不等价 / 连续超延时的次数；分别用于限制定点修复轮数
        consecutive_verify_fail = 0
        consecutive_timing_repair = 0
        delay_polish_done = False
        dual_rescue_done = False
        reasoner_calls = 0
        seen_metrics: set[tuple[float, float]] = set()
        if (baseline_eval and baseline_eval.get("status") == "success"
                and isinstance(baseline_eval.get("area"), (int, float))
                and isinstance(baseline_eval.get("delay"), (int, float))):
            seen_metrics.add((round(float(baseline_eval["area"]), 4),
                              round(float(baseline_eval["delay"]), 4)))
        same_metric_streak = 0
        near_zero_streak = 0
        base_cells = (baseline_eval or {}).get("cell_count")
        base_seq_ratio = (baseline_eval or {}).get("seq_area_ratio")
        base_seq_area = (baseline_eval or {}).get("seq_area")
        is_tiny = isinstance(base_cells, int) and base_cells <= 35
        is_heavy_ff = (
            isinstance(base_seq_ratio, (int, float)) and base_seq_ratio >= 0.60
            and isinstance(base_seq_area, (int, float)) and base_seq_area >= 400.0
        )

        for i in range(1, self.max_iters + 1):
            if time.time() - started > self.time_budget_s:
                stop_reason = "time_budget"
                break

            in_delay_polish = bool(feedback and feedback.get("delay_polish"))
            use_reasoner = False
            use_dual_rescue = False
            call_feedback = feedback
            if self.backend == "custom" and i == 1 and is_heavy_ff:
                # 重度 FF 流水线首轮直接并发 2 路（低温稳健 + 中温积极）抢占 -15~30% FF 瘦身，不增壁钟耗时
                use_dual_rescue = True
                call_feedback = {"baseline": state.baseline, "dual_rescue": True, "dual_focus": True}
            elif self.backend == "custom" and in_delay_polish and feedback is not None:
                # 高价值 delay_polish 并发 2 路生成并行 Carry-Select，单轮壁钟时间直接拉高命中率并择优录用
                use_dual_rescue = True
                call_feedback = dict(feedback)
                call_feedback["dual_rescue"] = True
                call_feedback["dual_focus"] = True
            elif (self.backend == "custom" and self.reasoner_fallback
                    and reasoner_calls < self.max_reasoner_calls
                    and feedback is not None
                    and best_hw_score <= 0.0):
                non_tiny = base_cells is None or base_cells >= 50
                escalate = (
                    bool(feedback.get("timing_repair"))
                    or (bool(feedback.get("repair")) and non_tiny and consecutive_verify_fail >= 2)
                    or (no_improve >= 2)
                )
                if escalate:
                    use_reasoner = True
                    reasoner_calls += 1
                    call_feedback = dict(feedback)
                    call_feedback["use_reasoner"] = True
            elif (self.backend == "custom"
                    and best_hw_score < 0.002
                    and no_improve >= 2
                    and not dual_rescue_done
                    and feedback is not None):
                # 破零优先：前 2 轮仍未破零时无条件触发 1 次双路并发救援（repair/timing_repair 时自动切换为“定点修复+基线新探索”混合双路）
                use_dual_rescue = True
                dual_rescue_done = True
                call_feedback = dict(feedback)
                call_feedback["dual_rescue"] = True
                if (feedback.get("repair") or feedback.get("timing_repair")) and best_path:
                    call_feedback["fresh_explore_rtl_path"] = best_path

            t0 = time.time()
            tag_str = " (reasoner)" if use_reasoner else (" (dual-rescue)" if use_dual_rescue else "")
            self.log(f"[{i}] 调 D 生成候选{tag_str} ...")
            try:
                res = self.optimizer(
                    current_rtl=current_rtl,
                    feedback=call_feedback,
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
                "delay_ltp": None,
                "timing_met": None,
                "hw_score": None,
                "used_reasoner": use_reasoner,
                "decision": "",
                "reason": "",
            }

            # ---- 重复候选 ----
            if res.get("is_duplicate") or res.get("error_type") == "duplicate":
                rec["is_duplicate"] = True
                rec["decision"] = "duplicate"
                rec["reason"] = f"与 {res.get('duplicate_of') or '历史候选'} 重复"
                state.add(rec)
                self.log("    重复候选，跳过验证与评估")
                current_rtl = best_path
                consecutive_verify_fail = 0
                consecutive_timing_repair = 0
                no_improve += 1
                tried.append(res.get("strategy"))
                feedback = self._feedback(res, None, None, state, tried)
                effective_patience = (
                    max(self.patience, self.max_iters)
                    if (self.backend == "custom" and best_hw_score <= 0.0 and self.max_iters <= 6)
                    else self.patience
                )
                if no_improve >= effective_patience:
                    stop_reason = "no_improve"
                    break
                if is_tiny and best_hw_score > 0.0 and no_improve >= 2:
                    stop_reason = "tiny_converged"
                    break
                continue

            # ---- 生成失败 ----
            if res.get("status") != "success" or not res.get("candidate_path"):
                rec["decision"] = "error"
                rec["reason"] = f"{res.get('error_type')}: {res.get('error_log')}"
                state.add(rec)
                self.log(f"    生成失败：{rec['reason']}")
                current_rtl = best_path
                consecutive_verify_fail = 0
                consecutive_timing_repair = 0
                no_improve += 1
                feedback = self._feedback(res, None, None, state, tried)
                effective_patience = (
                    max(self.patience, self.max_iters)
                    if (self.backend == "custom" and best_hw_score <= 0.0 and self.max_iters <= 6)
                    else self.patience
                )
                if no_improve >= effective_patience:
                    stop_reason = "no_improve"
                    break
                if is_tiny and best_hw_score > 0.0 and no_improve >= 2:
                    stop_reason = "tiny_converged"
                    break
                continue

            # ---- B 验证 ----
            ver = None
            if self.verifier is not None:
                try:
                    if self._verifier_takes_config:
                        ver = self.verifier(baseline_path, res["candidate_path"],
                                            verify_cfg)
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
                    ev = self.evaluator(res["candidate_path"], eval_constraints)
                except Exception as exc:  # noqa: BLE001
                    ev = {"status": "error", "area": None, "delay": None,
                          "timing_met": None, "error_type": "evaluator_exception",
                          "error_log": str(exc)}
            hw_score = None
            if ev is not None:
                rec["eval_status"] = ev.get("status")
                rec["area"] = ev.get("area")
                rec["delay"] = ev.get("delay")
                rec["delay_unit"] = ev.get("delay_unit") or delay_unit
                rec["delay_ltp"] = ev.get("delay_ltp")
                rec["timing_met"] = ev.get("timing_met")
                rec["eval_error_log"] = (ev.get("error_log") or "")[:400] or None
                hw_score = self._hw_score(baseline_eval, ev)
                rec["hw_score"] = hw_score

            # ---- 决策 ----
            decision, reason = self._decide(
                ver, ev, best_area, verified_ok, has_timing_limit,
                objective=self.objective,
                best_hw_score=best_hw_score,
                hw_score=hw_score,
                base_area=base_area,
                max_area_ratio=self.max_area_ratio,
            )

            # ---- 双路并发备选全量本地择优（零额外 LLM token）：只要存在 alt_candidate 即本地验证评估并取 hw_score 更高者 ----
            alt = res.get("alt_candidate") if isinstance(res, dict) else None
            if (isinstance(alt, dict) and alt.get("candidate_path")
                    and self.verifier is not None):
                try:
                    ver2 = (
                        self.verifier(baseline_path, alt["candidate_path"], verify_cfg)
                        if self._verifier_takes_config
                        else self.verifier(baseline_path, alt["candidate_path"])
                    )
                except Exception as exc:  # noqa: BLE001
                    ver2 = {"status": "error", "equivalent": None,
                            "error_type": "verifier_exception", "error_log": str(exc)}
                ok2 = bool(ver2 and ver2.get("status") == "success" and ver2.get("equivalent") is True)
                ev2 = None
                hw2 = None
                if ok2 and self.evaluator is not None:
                    try:
                        ev2 = self.evaluator(alt["candidate_path"], eval_constraints)
                    except Exception as exc:  # noqa: BLE001
                        ev2 = {"status": "error", "area": None, "delay": None,
                               "timing_met": None, "error_type": "evaluator_exception",
                               "error_log": str(exc)}
                    hw2 = self._hw_score(baseline_eval, ev2)
                dec2, rsn2 = self._decide(
                    ver2, ev2, best_area, ok2, has_timing_limit,
                    objective=self.objective,
                    best_hw_score=best_hw_score,
                    hw_score=hw2,
                    base_area=base_area,
                    max_area_ratio=self.max_area_ratio,
                )
                if decision == "accepted":
                    take_alt = (
                        dec2 == "accepted"
                        and hw2 is not None
                        and (hw_score is None or hw2 > hw_score)
                    )
                else:
                    take_alt = (
                        dec2 == "accepted"
                        or (ok2 and not verified_ok)
                        or (ok2 and verified_ok and hw2 is not None and (hw_score is None or hw2 > hw_score))
                    )
                if take_alt:
                    res = dict(res)
                    res["candidate_path"] = alt["candidate_path"]
                    res["run_id"] = alt.get("run_id") or res.get("run_id")
                    res["strategy"] = alt.get("strategy") or res.get("strategy")
                    ver, ev, verified_ok, hw_score, decision, reason = ver2, ev2, ok2, hw2, dec2, rsn2
                    rec["candidate_path"] = res["candidate_path"]
                    rec["run_id"] = res["run_id"]
                    rec["strategy"] = res["strategy"]
                    rec["verify_status"] = ver.get("status")
                    rec["equivalent"] = ver.get("equivalent")
                    rec["verify_method"] = ver.get("verification_method")
                    rec["proof_level"] = ver.get("proof_level")
                    rec["verify_error_type"] = ver.get("error_type")
                    rec["verify_error_log"] = (ver.get("error_log") or "")[:400] or None
                    if ev is not None:
                        rec["eval_status"] = ev.get("status")
                        rec["area"] = ev.get("area")
                        rec["delay"] = ev.get("delay")
                        rec["delay_unit"] = ev.get("delay_unit") or delay_unit
                        rec["delay_ltp"] = ev.get("delay_ltp")
                        rec["timing_met"] = ev.get("timing_met")
                        rec["eval_error_log"] = (ev.get("error_log") or "")[:400] or None
                        rec["hw_score"] = hw_score
                    rec["elapsed_s"] = round(time.time() - t0, 2)

            rec["decision"], rec["reason"] = decision, reason

            repair = False
            timing_repair = False
            delay_polish = False
            if decision == "accepted":
                best_area = rec["area"]
                if hw_score is not None:
                    best_hw_score = hw_score
                shutil.copyfile(res["candidate_path"], best_path)
                state.best = {"rtl": best_path, "source": res.get("run_id"),
                              "evaluate": ev, "iteration": i,
                              "hw_score": hw_score}
                current_rtl = res["candidate_path"]
                consecutive_verify_fail = 0
                consecutive_timing_repair = 0
                no_improve = 0
                same_metric_streak = 0
                near_zero_streak = 0
                if isinstance(rec["area"], (int, float)) and isinstance(rec["delay"], (int, float)):
                    seen_metrics.add((round(float(rec["area"]), 4),
                                      round(float(rec["delay"]), 4)))
                # 二阶段延时打磨（单轮并发 2 路择优，失败直接回退 best_path，稳赚不赔）：
                # 1) FF 主导大电路大幅降面积后（seq_area_ratio >= 0.45，面积降幅 >= 10%，ltp >= 20）；
                # 2) 中等时序电路关键路径明显落在加法/ALU 链（0.25 <= seq_area_ratio < 0.60，16 <= ltp <= 45，延时降幅 < 8%）；
                #    注意：FF 重度主导电路（seq_area_ratio >= 0.60）须先通过途径 1 完成 FF 瘦身（a_gain >= 10%）再进 delay_polish，避免微小改动提前抢跑。
                # 3) 组合宽单级算术链存在深进位关键路径（seq_area_ratio < 0.1，35 <= ltp <= 80，best_hw >= 0.025，延时降幅 < 25%）；
                #    上限 ltp <= 80 排除 >80 级超深串行恢复/迭代链，避免无效烧 token。
                b_area_v = (baseline_eval or {}).get("area")
                b_delay_v = (baseline_eval or {}).get("delay")
                c_ltp = ev.get("delay_ltp") if isinstance(ev, dict) else None
                seq_ratio = (ev.get("seq_area_ratio") if isinstance(ev, dict) else None)
                if seq_ratio is None and isinstance(baseline_eval, dict):
                    seq_ratio = baseline_eval.get("seq_area_ratio")
                cp_dict = (ev.get("critical_path") if isinstance(ev, dict) else None) or {}
                cp_text = f"{cp_dict.get('start', '')} {cp_dict.get('end', '')}".lower()
                is_adder_cp = any(tok in cp_text for tok in ("alu", "add", "sub", "wreduce", ".co"))
                if (not delay_polish_done
                        and isinstance(seq_ratio, (int, float))
                        and isinstance(b_area_v, (int, float)) and b_area_v > 0
                        and isinstance(b_delay_v, (int, float)) and b_delay_v > 0
                        and isinstance(rec["area"], (int, float))
                        and isinstance(rec["delay"], (int, float))
                        and isinstance(c_ltp, int)):
                    a_gain = (b_area_v - rec["area"]) / float(b_area_v)
                    d_gain = (b_delay_v - rec["delay"]) / float(b_delay_v)
                    ff_area_polish = (seq_ratio >= 0.45 and c_ltp >= 20 and a_gain >= 0.10 and d_gain < 0.08)
                    adder_cp_polish = (0.25 <= seq_ratio < 0.60 and 16 <= c_ltp <= 45 and d_gain < 0.08 and is_adder_cp)
                    comb_arith_polish = (seq_ratio < 0.1 and 35 <= c_ltp <= 80 and best_hw_score >= 0.025 and d_gain < 0.25)
                    if ff_area_polish or adder_cp_polish or comb_arith_polish:
                        delay_polish = True
                        delay_polish_done = True
            elif in_delay_polish:
                # delay_polish 已使用双路并发择优；两路均未达标则直接回到已验证最优 best_path，不再追加昂贵串行 repair
                current_rtl = best_path
                consecutive_verify_fail = 0
                consecutive_timing_repair = 0
                no_improve += 1
                same_metric_streak = 0
            elif (decision == "rejected_verify"
                  and consecutive_verify_fail < (1 if best_hw_score >= 0.03 else 2)
                  and not (best_hw_score >= 0.05 and delay_polish_done)):
                # 定点修复：把被拒的候选当作下一轮输入，只针对反例修补。
                consecutive_verify_fail += 1
                consecutive_timing_repair = 0
                current_rtl = res["candidate_path"]
                repair = True
                rec["repair_round"] = consecutive_verify_fail
                no_improve += 1
                same_metric_streak = 0
                near_zero_streak = 0
            else:
                delay_lim_val = (eval_constraints or {}).get("delay_limit")
                timing_exploded = (
                    isinstance(delay_lim_val, (int, float))
                    and delay_lim_val > 0
                    and isinstance(rec["delay"], (int, float))
                    and rec["delay"] > delay_lim_val * 1.5
                )
                if (verified_ok
                        and ev is not None
                        and ev.get("status") == "success"
                        and rec["area"] is not None
                        and consecutive_timing_repair < 1
                        and not timing_exploded
                        and ((decision == "rejected_timing" and (best_area is None or rec["area"] < best_area))
                             or (decision == "rejected_metric" and best_area is not None and rec["area"] <= best_area * 0.95))):
                    # Pareto 踏板：等价候选面积明显缩小且延时未严重爆表（<= 1.5x limit），给 1 轮压缩关键路径机会
                    consecutive_timing_repair += 1
                    consecutive_verify_fail = 0
                    current_rtl = res["candidate_path"]
                    timing_repair = True
                    no_improve += 1
                    same_metric_streak = 0
                    near_zero_streak = 0
                else:
                    # 其它失败（超时、语法错、指标不达标或严重拆流水线爆延时）直接回到最优版本
                    current_rtl = best_path
                    consecutive_verify_fail = 0
                    consecutive_timing_repair = 0
                    no_improve += 1
                    if (verified_ok and isinstance(rec["area"], (int, float))
                            and isinstance(rec["delay"], (int, float))):
                        m_key = (round(float(rec["area"]), 4), round(float(rec["delay"]), 4))
                        if m_key in seen_metrics:
                            same_metric_streak += 1
                        else:
                            seen_metrics.add(m_key)
                            same_metric_streak = 0
                        if hw_score is not None and (
                            (best_hw_score <= 0.0 and abs(hw_score) <= 0.005)
                            or (best_hw_score > 0.0 and abs(hw_score - best_hw_score) <= 0.003)
                        ):
                            near_zero_streak += 1
                        else:
                            near_zero_streak = 0
                    else:
                        same_metric_streak = 0
                        near_zero_streak = 0

            tried.append(res.get("strategy"))
            state.add(rec)
            self.log(f"    {decision}：{reason}")
            reference_text = ""
            # 只要进入 repair 或 timing_repair 一律附带 best.v 作为参考 RTL，显著提升修复命中率（重复调用保护已在 optimizer 侧封死大 Prompt 二次重试）
            if repair or timing_repair:
                try:
                    with open(best_path, encoding="utf-8") as fh:
                        reference_text = fh.read()
                except OSError:
                    reference_text = ""
            feedback = self._feedback(
                res, ver, ev, state, tried,
                repair=repair,
                timing_repair=timing_repair,
                delay_polish=delay_polish,
                reference_rtl=reference_text,
                metric_plateau=(same_metric_streak >= 1 or near_zero_streak >= 2),
            )

            if self.target_area is not None and best_area is not None \
                    and best_area <= self.target_area:
                stop_reason = "target_area"
                break
            effective_patience = (
                max(self.patience, self.max_iters)
                if (self.backend == "custom" and best_hw_score <= 0.0 and self.max_iters <= 6)
                else self.patience
            )
            if no_improve >= effective_patience:
                stop_reason = "no_improve"
                break
            if is_tiny and best_hw_score > 0.0 and (no_improve >= 2 or (i >= 3 and no_improve >= 1)):
                stop_reason = "tiny_converged"
                break
            # 非对称三档早停：未破零保留满预算死守基础分；已破零按收益分档快速收尾节省 token 与耗时
            if self.backend == "custom" and not repair and not timing_repair and not delay_polish:
                if ((best_hw_score >= 0.025 and no_improve >= 2)
                        or (best_hw_score >= 0.05 and no_improve >= 1 and (delay_polish_done or i >= 3))):
                    stop_reason = "high_gain_converged"
                    break
                if 0.0 < best_hw_score < 0.025 and no_improve >= 3:
                    stop_reason = "low_gain_converged"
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
    def _decide(ver, ev, best_area, verified_ok, has_timing_limit=False,
                *, objective="area", best_hw_score=0.0, hw_score=None,
                base_area=None, max_area_ratio=1.10):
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
        if base_area is not None and base_area > 0 and area > base_area * max_area_ratio:
            return "rejected_metric", f"面积 {area} 超过基线护栏上限 ({base_area * max_area_ratio:.3f})"
        if objective == "score" and hw_score is not None:
            if hw_score <= best_hw_score + 1e-6:
                return "rejected_metric", f"综合收益 {hw_score:+.4f} 未优于当前最优 {best_hw_score:+.4f}"
            return "accepted", f"综合收益提升至 {hw_score:+.4f}（面积 {area}，延时 {ev.get('delay')}）"
        if best_area is not None and area >= best_area:
            return "rejected_metric", f"面积 {area} 未优于当前最优 {best_area}"
        return "accepted", f"面积 {area} 下降且延时达标"

    # ------------------------------------------------------------------
    @staticmethod
    def _feedback(res, ver, ev, state, tried, repair=False,
                  timing_repair=False, delay_polish=False,
                  reference_rtl="", metric_plateau=False):
        missing = [name for name, value in (("verify", ver), ("evaluate", ev))
                   if value is None]
        best_hw = (state.best or {}).get("hw_score") if isinstance(state.best, dict) else 0.0
        payload = {
            "repair": repair,
            "timing_repair": timing_repair,
            "delay_polish": bool(delay_polish),
            "metric_plateau": bool(metric_plateau),
            "best_hw_score": float(best_hw) if isinstance(best_hw, (int, float)) else 0.0,
            # is_mock 只描述候选是否由模拟后端生成；某个阶段没跑用 missing_stages 表示。
            "is_mock": bool(res.get("is_mock")),
            "missing_stages": missing,
            "candidate_id": res.get("run_id"),
            "verify": ver,
            "evaluate": ev,
            "baseline": state.baseline,
            "tried_strategies": [t for t in tried if t],
        }
        if (repair or timing_repair) and reference_rtl:
            payload["reference_rtl"] = reference_rtl
        return payload
