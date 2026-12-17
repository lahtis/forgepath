"""Apply Prompt Guard warnings and optional web search filtering."""

from __future__ import annotations

import math
import re
from pathlib import Path
from urllib.parse import urlsplit

from .audit import AuditEvent, get_request_id, now_iso
from .prompt_guard import PromptGuard


class RunPromptGuard:
    def __init__(self, config, audit_log=None):
        self.model_path = getattr(config, "prompt_guard_model_path", "")
        self.threshold = getattr(config, "prompt_guard_threshold", 0.5)
        self.audit_log = audit_log
        self.classifier = None
        self.unavailable = False

    def check(
        self, source: str, text: str, *, web: bool = False, omit: bool = False
    ) -> str | None:
        if not self.model_path or self.unavailable:
            if omit:
                return f"Warning: Prompt Guard unavailable; omitted {source}. Continuing."
            return None
        if not text.strip():
            return None

        model_path = Path(self.model_path)
        score = 0.0
        status = "completed"
        error = None
        try:
            if self.classifier is None:
                if not model_path.is_dir():
                    raise ValueError("A local model directory is required")
                self.classifier = PromptGuard(model_path)
            for start, end, risk in self.classifier.scores(text):
                if not math.isfinite(risk) or not 0 <= risk <= 1:
                    raise ValueError("Invalid classifier score")
                if risk >= self.threshold and (status != "warning" or risk > score):
                    score = risk
                    status = "warning"
                    window = (start, end)
        except Exception as exc:
            self.unavailable = self.classifier is None
            status = "unavailable"
            error = type(exc).__name__

        if status == "warning" and web:
            # Search results may contain several unrelated links. Only label a
            # window with an origin when the association is unambiguous.
            origins = set()
            for match in re.findall(r'https?://[^\s"<>\\]+', text[window[0]:window[1]]):
                try:
                    parsed = urlsplit(match)
                    if parsed.hostname:
                        origins.add(f"{parsed.scheme}://{parsed.hostname}")
                except ValueError:
                    continue
            if len(origins) == 1:
                source = f"{source} ({origins.pop()})"

        if self.audit_log and getattr(self.audit_log, "enabled", False):
            self.audit_log.record(AuditEvent(
                timestamp=now_iso(),
                request_id=get_request_id(),
                event_type="prompt_guard",
                outcome="error" if error else "success",
                source=source,
                error_type=error,
                details={
                    "status": status,
                    "model": model_path.name,
                    "threshold": self.threshold,
                    **({"omitted": True} if omit and status != "completed" else {}),
                    **({"score": score} if status == "warning" else {}),
                },
            ))
        if error:
            if omit:
                return f"Warning: Prompt Guard check unavailable ({error}); omitted {source}. Continuing."
            return f"Warning: Prompt Guard check unavailable ({error}); continuing this run."
        if status == "warning":
            if omit:
                return f"Warning: Prompt Guard omitted {source} (score {score:.3f}); continuing."
            return f"Warning: Prompt Guard flagged {source} (score {score:.3f}); continuing."
        return None


    def filter_web_search(self, result: object) -> tuple[dict, list[str]]:
        rows = result.get("results") if isinstance(result, dict) else None
        if not isinstance(rows, list):
            status = result.get("status") if isinstance(result, dict) else None
            if status in ("error", "not_configured"):
                return {"status": status, "results": [], "message": "Web search unavailable."}, []
            return {"results": [], "message": "No usable web search results remain."}, [
                "Warning: Prompt Guard omitted an unrecognized web search response. Continuing."
            ]

        kept = []
        warnings = []
        for index, row in enumerate(rows, 1):
            source = f"web search result {index}"
            if not isinstance(row, dict):
                warnings.append(f"Warning: Prompt Guard omitted unrecognized {source}. Continuing.")
                continue
            fields = {
                key: value for key in ("url", "title", "snippet", "content", "description")
                if isinstance(value := row.get(key), str)
            }
            url = fields.get("url", "")
            try:
                parsed = urlsplit(url)
                if parsed.scheme in ("http", "https") and parsed.hostname:
                    source += f" ({parsed.scheme}://{parsed.hostname})"
            except ValueError:
                pass
            if not any(value.strip() for value in fields.values()):
                warnings.append(f"Warning: Prompt Guard omitted empty {source}. Continuing.")
                continue
            # Classify the complete result before rendering or truncating it.
            if warning := self.check(source, "\n".join(fields.values()), omit=True):
                warnings.append(warning)
            else:
                kept.append(fields)
        return {
            "omitted_results": len(rows) - len(kept),
            "message": "Web search results filtered." if kept else "No usable web search results remain.",
            "results": kept,
        }, warnings
