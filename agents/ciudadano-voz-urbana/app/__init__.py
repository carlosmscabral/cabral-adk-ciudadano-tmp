"""Lazy package entrypoint exporting `root_agent` and `app` for `ciudadano-voz-urbana`.

Avoids eager ADK/GenAI SDK imports at package import time so offline unit tests
and static contract validators run cleanly without ambient GCP credentials.
"""
from __future__ import annotations

from typing import Any

__all__ = ["app", "root_agent"]


def __getattr__(name: str) -> Any:
    """Delegates lazy `root_agent` and `app` resolution to `app.agent`."""
    if name in ("root_agent", "app"):
        from . import agent as agent_mod

        return getattr(agent_mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
