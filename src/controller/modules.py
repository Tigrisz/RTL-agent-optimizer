"""模块加载与占位实现。

- D（候选生成）：优先用 src.optimization.optimize；没有就用内置的“复制输入”占位版。
- B（验证）    ：优先用 src.verification.verify；没有就返回 None，表示“还没接入”。
- C（评估）    ：优先用 src.evaluation.evaluate；没有就返回 None。
"""
from __future__ import annotations

import importlib
import os
import shutil
import time
from typing import Any, Dict, Optional, Tuple


def _load(module_path: str, func_name: str) -> Tuple[Optional[Any], str]:
    """尝试导入模块里的函数，失败返回 (None, 原因)。"""
    try:
        mod = importlib.import_module(module_path)
    except Exception as exc:  # noqa: BLE001
        return None, f"{module_path} 未就绪（{exc.__class__.__name__}: {exc}）"
    fn = getattr(mod, func_name, None)
    if not callable(fn):
        return None, f"{module_path} 里没有可调用的 {func_name}()"
    return fn, ""


def load_optimizer():
    return _load("src.optimization", "optimize")


def load_verifier():
    return _load("src.verification", "verify")


def load_evaluator():
    return _load("src.evaluation", "evaluate")


_FALLBACK_CALLS = 0


def fallback_optimize(current_rtl: str, feedback: Optional[Dict], context: Dict,
                      history_path: str, backend: str) -> Dict[str, Any]:
    """D 还没推代码时的占位实现：把输入原样复制成候选。

    只用于冒烟测试，返回 is_mock=True，A 不会把它当成真实优化结果。
    """
    global _FALLBACK_CALLS
    _FALLBACK_CALLS += 1
    started = time.time()
    iter_dir = os.path.join(os.path.dirname(history_path),
                            f"iter_{_FALLBACK_CALLS:03d}")
    os.makedirs(iter_dir, exist_ok=True)
    candidate = os.path.join(iter_dir, "candidate.v")
    shutil.copyfile(current_rtl, candidate)
    return {
        "status": "success",
        "candidate_path": candidate,
        "strategy": "fallback_copy_input",
        "error_type": None,
        "error_log": None,
        "run_id": os.path.basename(iter_dir),
        "record_path": None,
        "prompt_path": None,
        "model": "none",
        "usage": None,
        "elapsed_seconds": round(time.time() - started, 3),
        "is_mock": True,
        "feedback_is_mock": True,
        "is_duplicate": False,
        "duplicate_of": None,
    }
