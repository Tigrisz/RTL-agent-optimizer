"""Shared dispatch for the V5 model-only search engines."""
from importlib import import_module

VERSIONS = ("v541",)


def planner(version):
    if version not in VERSIONS:
        raise ValueError(f"Unknown V5 engine: {version}")
    return import_module(f".{version}_engine", __package__)
