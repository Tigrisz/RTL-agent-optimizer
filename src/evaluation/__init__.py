"""C：综合、面积和延时评估与基线对比。"""

__all__ = ["evaluate"]


def __getattr__(name):
    if name == "evaluate":
        from .evaluator import evaluate
        return evaluate
    raise AttributeError(name)
