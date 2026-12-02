"""Quality observations for evaluated coding candidates."""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass

QUALITY_MODES = ("edit", "diff")
RECENT_DAYS = 90

QUALITY_QUERY = """
WITH per_run AS (
    SELECT provider, model, source, run_id, MAX(passed) AS passed,
        MAX(retries) AS retries, SUM(duration_ms) AS duration_ms, MAX(evaluated_at) AS observed
    FROM model_quality
    WHERE task_class = :task_class AND mode = :mode
        AND evaluated_at BETWEEN :since AND :now
    GROUP BY provider, model, source, run_id
), recent AS (
    SELECT *, 1.0 / (1 + MAX(0, :now - observed) / (30 * 86400.0)) AS weight
    FROM per_run
)
SELECT provider, model, source, COUNT(*),
    SUM(weight * passed), SUM(weight * (1 - passed)),
    SUM(weight * retries) / SUM(weight),
    SUM(weight * duration_ms) / SUM(weight)
FROM recent
GROUP BY provider, model, source
ORDER BY provider, model, source
"""


@dataclass(frozen=True)
class ModelQualityConfig:
    mode: str = "shadow"
    prune: bool = False
    min_samples: int = 20
    min_pass_rate: float = 0.60

    @classmethod
    def from_dict(cls, raw: object) -> ModelQualityConfig:
        if not isinstance(raw, dict):
            raise ValueError("agent.model_quality must be a table")
        mode = raw.get("mode", "shadow")
        prune = raw.get("prune", False)
        min_samples = raw.get("min_samples", 20)
        min_rate = raw.get("min_pass_rate", 0.60)
        if mode not in ("off", "shadow", "rank"):
            raise ValueError("agent.model_quality.mode must be off, shadow or rank")
        if type(prune) is not bool or (prune and mode != "rank"):
            raise ValueError("agent.model_quality.prune requires rank mode and a boolean")
        if type(min_samples) is not int or min_samples < 1:
            raise ValueError("agent.model_quality.min_samples must be a positive integer")
        if type(min_rate) not in (int, float) or not 0 <= min_rate <= 1:
            raise ValueError("agent.model_quality.min_pass_rate must be between 0 and 1")
        return cls(mode, prune, min_samples, float(min_rate))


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


def selection_score(
    rows: dict[str, ModelQuality], mode: str, config: ModelQualityConfig,
) -> tuple[float, bool]:
    live = rows.get("live")
    benchmark = rows.get("benchmark")
    chosen = live if live and live.samples >= config.min_samples else benchmark or live
    prune = bool(
        config.prune and live and live.samples >= config.min_samples
        and live.reliability < config.min_pass_rate
    )
    return (chosen.score(mode) if chosen else 0.5), prune
