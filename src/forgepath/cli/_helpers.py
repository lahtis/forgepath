from __future__ import annotations

import logging
import sys
from pathlib import Path

from forgepath.core.engine import AgentEvent
from forgepath.core.redaction import scrub_secret_text

EXIT_CONFIG = 2
EXIT_REPO = 3
EXIT_AGENT = 4
EXIT_INTERRUPTED = 130


class _RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            redacted = scrub_secret_text(msg)
            if redacted != msg:
                record.msg = redacted
                record.args = ()
            if record.exc_info:
                import traceback

                exc_text = "".join(traceback.format_exception(*record.exc_info))
                record.exc_text = scrub_secret_text(exc_text)
            elif record.exc_text:
                record.exc_text = scrub_secret_text(record.exc_text)
        except Exception:
            pass
        return True


def _install_redacting_filter() -> None:
    """Install redaction filter on all loggers/handlers (best-effort)."""
    f = _RedactingFilter()
    root = logging.getLogger()
    root.addFilter(f)
    for h in root.handlers:
        h.addFilter(f)
    # Cover existing non-root loggers/handlers.
    for lg in list(logging.Logger.manager.loggerDict.values()):
        if isinstance(lg, logging.Logger):
            lg.addFilter(f)
            for h in lg.handlers:
                h.addFilter(f)
    # Ensure future handlers get the filter, and prevent accidental removal.
    if not getattr(logging.Logger, "_forgepath_redaction_patched", False):
        orig_add_handler = logging.Logger.addHandler
        orig_logger_remove = logging.Logger.removeFilter
        orig_handler_remove = logging.Handler.removeFilter

        def _add_handler(self, hdlr):  # type: ignore[no-untyped-def]
            try:
                hdlr.addFilter(f)
            except Exception:
                pass
            return orig_add_handler(self, hdlr)

        def _logger_remove_filter(self, flt):  # type: ignore[no-untyped-def]
            if isinstance(flt, _RedactingFilter):
                return
            return orig_logger_remove(self, flt)

        def _handler_remove_filter(self, flt):  # type: ignore[no-untyped-def]
            if isinstance(flt, _RedactingFilter):
                return
            return orig_handler_remove(self, flt)

        logging.Logger.addHandler = _add_handler  # type: ignore[assignment]
        logging.Logger.removeFilter = _logger_remove_filter  # type: ignore[assignment]
        logging.Handler.removeFilter = _handler_remove_filter  # type: ignore[assignment]
        logging.Logger._forgepath_redaction_patched = True  # type: ignore[attr-defined]


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    _install_redacting_filter()


def scrub_cli_text(text: str) -> str:
    try:
        return scrub_secret_text(str(text))
    except Exception:
        return str(text)


def emit_json_event(event: AgentEvent) -> None:
    import json

    obj = {
        "type": event.type,
        "message": scrub_cli_text(event.message),
        "data": scrub_cli_text(event.data) if isinstance(event.data, str) else event.data,
    }
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def print_json(obj: object, *, indent: int | None = 2) -> None:
    import json

    text = json.dumps(obj, ensure_ascii=False, indent=indent)
    print(scrub_cli_text(text), flush=True)


def eprint(msg: str, *, flush: bool = False) -> None:
    print(scrub_cli_text(msg), file=sys.stderr, flush=flush)


def save_diff(path_str: str, diff_text: str) -> None:
    out = Path(path_str)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(diff_text if diff_text.endswith("\n") else diff_text + "\n", encoding="utf-8")
