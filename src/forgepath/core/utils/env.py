from __future__ import annotations

import os


def get_env(name: str, default: str = "") -> str:
    """Read FORGEPATH_* env var, falling back to legacy CODING_AGENT_*."""
    value = os.environ.get(name)
    if value is not None:
        return value
    if name.startswith("FORGEPATH_"):
        legacy = "CODING_AGENT_" + name[len("FORGEPATH_"):]
        legacy_value = os.environ.get(legacy)
        if legacy_value is not None:
            return legacy_value
    return default
