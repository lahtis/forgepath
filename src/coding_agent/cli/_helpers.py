from __future__ import annotations

import logging
import sys
from pathlib import Path

from coding_agent.core.engine import AgentEvent

EXIT_CONFIG = 2
EXIT_REPO = 3
EXIT_AGENT = 4
EXIT_INTERRUPTED = 130


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def emit_json_event(event: AgentEvent) -> None:
    import json

    obj = {"type": event.type, "message": event.message, "data": event.data}
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def save_diff(path_str: str, diff_text: str) -> None:
    out = Path(path_str)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(diff_text if diff_text.endswith("\n") else diff_text + "\n", encoding="utf-8")
