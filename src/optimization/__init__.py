"""Module D for V5.4.1 model-only RTL optimization."""

from .controller_adapter import optimize
from .v541_engine import Optimizer

__all__ = ["Optimizer", "optimize", "optimize_batch"]


def optimize_batch(current_rtl, feedback=None, max_candidates=3):
    return [optimize(current_rtl, feedback) for _ in range(max_candidates)]
