"""Module D for V3.5 model-only RTL optimization."""

from .controller_adapter import optimize
from .v35_engine import Optimizer

__all__ = ["Optimizer", "optimize", "optimize_batch"]


def optimize_batch(current_rtl, feedback=None, max_candidates=3):
    return [optimize(current_rtl, feedback) for _ in range(max_candidates)]
