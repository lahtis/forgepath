"""Quality observations for evaluated coding candidates."""

from __future__ import annotations

import math
import os
import random
import re
from dataclasses import dataclass

QUALITY_MODES = ("edit", "diff")
RECENT_DAYS = 90

QUALITY_QUERY = """
WITH per_run AS (
    SELECT provider, model, source, run_id, model_identity, MAX(passed) AS passed,
        MAX(retries) AS retries, SUM(duration_ms) AS duration_ms, MAX(evaluated_at) AS observed
    FROM model_quality
    WHERE task_class = :task_class AND mode = :mode
        AND prompt_version = :prompt_version
        AND evaluated_at BETWEEN :since AND :now
    GROUP BY provider, model, source, run_id, model_identity
), recent AS (
    SELECT *, 1.0 / (1 + MAX(0, :now - observed) / (30 * 86400.0)) AS weight
    FROM per_run
)
SELECT provider, model, source, model_identity, COUNT(*),
    SUM(weight * passed), SUM(weight * (1 - passed)),
    SUM(weight * retries) / SUM(weight),
    SUM(weight * duration_ms) / SUM(weight),
    MAX(observed) AS last_observed
FROM recent
GROUP BY provider, model, source, model_identity
ORDER BY provider, model, source, last_observed DESC
"""


@dataclass(frozen=True)
class ModelQualityConfig:
    mode: str = "shadow"
    prune: bool = False
    min_samples: int = 20
    min_pass_rate: float = 0.60
    explore_rate: float = 0.0
    manual_overrides: dict[str, str] | None = None

    @classmethod
    def from_dict(cls, raw: object) -> ModelQualityConfig:
        if not isinstance(raw, dict):
            raise ValueError("agent.model_quality must be a table")
        mode = raw.get("mode", "shadow")
        prune = raw.get("prune", False)
        min_samples = raw.get("min_samples", 20)
        min_rate = raw.get("min_pass_rate", 0.60)
        explore_rate = raw.get("explore_rate", 0.0)
        manual_overrides = raw.get("manual_overrides")
        if mode not in ("off", "shadow", "rank"):
            raise ValueError("agent.model_quality.mode must be off, shadow or rank")
        if type(prune) is not bool or (prune and mode != "rank"):
            raise ValueError("agent.model_quality.prune requires rank mode and a boolean")
        if type(min_samples) is not int or min_samples < 1:
            raise ValueError("agent.model_quality.min_samples must be a positive integer")
        if type(min_rate) not in (int, float) or not 0 <= min_rate <= 1:
            raise ValueError("agent.model_quality.min_pass_rate must be between 0 and 1")
        if type(explore_rate) not in (int, float) or not 0 <= float(explore_rate) <= 1:
            raise ValueError("agent.model_quality.explore_rate must be between 0 and 1")
        if manual_overrides is not None:
            if not isinstance(manual_overrides, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in manual_overrides.items()
            ):
                raise ValueError("agent.model_quality.manual_overrides must be a table of string keys/values")
        return cls(mode, prune, min_samples, float(min_rate), float(explore_rate), manual_overrides)


@dataclass(frozen=True)
class ModelQuality:
    provider: str
    model: str
    source: str
    samples: int
    weighted_passes: float
    weighted_failures: float
    avg_retries: float
    avg_duration_ms: float

    @property
    def reliability(self) -> float:
        return (self.weighted_passes + 2) / (self.weighted_passes + self.weighted_failures + 4)

    def score(self, mode: str) -> float:
        retry_penalty = min(0.35, self.avg_retries * (0.135 if mode == "diff" else 0.10))
        time_penalty = min(0.20, 0.08 * math.log1p(self.avg_duration_ms / 15_000))
        return self.reliability - retry_penalty - time_penalty


def quality_context() -> tuple[str, str]:
    source = "benchmark" if os.environ.get("FORGEPATH_QUALITY_SOURCE") == "benchmark" else "live"
    task_class = os.environ.get("FORGEPATH_TASK_CLASS", "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", task_class):
        task_class = "unclassified"
    return source, task_class


def wilson_upper(successes: float, failures: float, z: float = 1.959963984540054) -> float:
    """Upper bound of Wilson score interval. Conservative for small/weighted samples."""
    n = successes + failures
    if n <= 0:
        return 1.0
    p = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) / n) + (z2 / (4 * n * n))) / denom
    return min(1.0, center + margin)


def selection_score(
    rows: dict[str, ModelQuality], mode: str, config: ModelQualityConfig,
    *, rng: random.Random | None = None, model_key: str | None = None,
) -> tuple[float, bool]:
    live = rows.get("live")
    benchmark = rows.get("benchmark")
    chosen = live if live and live.samples >= config.min_samples else benchmark or live
    prune = bool(
        config.prune and live and live.samples >= config.min_samples
        and wilson_upper(live.weighted_passes, live.weighted_failures) < config.min_pass_rate
    )
    override = None
    if model_key and config.manual_overrides:
        override = config.manual_overrides.get(model_key) or config.manual_overrides.get(f"{model_key}/{mode}")
    if override == "keep":
        prune = False
    elif override == "prune" and live and live.samples >= config.min_samples:
        prune = True
    if prune and config.explore_rate > 0:
        r = rng.random() if rng is not None else random.random()
        if r < config.explore_rate:
            prune = False
    return (chosen.score(mode) if chosen else 0.5), prune


def quality_report(
    rows_by_model: dict[tuple[str, str], dict[str, ModelQuality]],
    mode: str,
    config: ModelQualityConfig,
) -> list[dict[str, object]]:
    """Offline/shadow report: what the policy would decide per model."""
    report: list[dict[str, object]] = []
    for (provider, model), rows in sorted(rows_by_model.items()):
        live = rows.get("live")
        score, prune = selection_score(rows, mode, config)
        report.append({
            "provider": provider,
            "model": model,
            "mode": mode,
            "samples": live.samples if live else 0,
            "reliability": round(live.reliability, 4) if live else None,
            "wilson_upper": round(wilson_upper(live.weighted_passes, live.weighted_failures), 4) if live else None,
            "score": round(score, 4),
            "would_prune": prune,
            "prune_enabled": config.prune,
        })
    return report
