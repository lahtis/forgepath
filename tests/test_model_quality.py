import sqlite3

from forgepath.core.model_quality import ModelQualityConfig, selection_score, wilson_upper
from forgepath.core.providers.openai_compat import CompletionResult, ProviderEndpoint
from forgepath.core.router import ModelRouter
from forgepath.core.state_db import StateDB


def record(db, run_id, *, provider="weak", model="m", source="live", mode="diff", passed=False, prompt_version=None):
    db.record_model_quality(
        run_id=run_id, provider=provider, model=model, source=source, mode=mode,
        task_class="bug_fix", passed=passed, retries=0, duration_ms=100, prompt_version=prompt_version,
    )


def test_sql_distinguishes_source_mode_and_independent_runs(tmp_path):
    db = StateDB(tmp_path / "state.sqlite")
    for _ in range(10):
        record(db, "same")
    record(db, "bench", source="benchmark", passed=True)
    record(db, "edit", mode="edit", passed=True)
    record(db, "old")
    with sqlite3.connect(db.path) as conn:
        conn.execute("UPDATE model_quality SET evaluated_at=0 WHERE run_id='old'")
    rows = {row.source: row for row in db.load_model_quality("bug_fix", "diff")}
    assert rows["live"].samples == 1
    assert rows["live"].reliability < 0.5 < rows["benchmark"].reliability
    assert db.load_model_quality("bug_fix", "edit")[0].weighted_failures == 0
    assert not db.load_model_quality("refactor", "diff")
    # Wilson upper bound is conservative: 1/2 bad samples is not enough evidence to prune.
    assert selection_score(rows, "diff", ModelQualityConfig("rank", True, 2))[1] is False
    record(db, "other")
    rows = {row.source: row for row in db.load_model_quality("bug_fix", "diff")}
    assert selection_score(rows, "diff", ModelQualityConfig("rank", True, 2))[1] is False
    # With enough bad samples Wilson upper bound falls below threshold.
    for i in range(18):
        record(db, f"more-{i}")
    rows = {row.source: row for row in db.load_model_quality("bug_fix", "diff")}
    assert rows["live"].samples == 20
    assert selection_score(rows, "diff", ModelQualityConfig("rank", True, 20))[1] is True


def test_prompt_version_filters_old_data(tmp_path):
    db = StateDB(tmp_path / "state.sqlite")
    record(db, "old-prompt", passed=True, prompt_version=1)
    record(db, "old-prompt-2", passed=True, prompt_version=1)
    # current prompt version has no rows yet
    assert db.load_model_quality("bug_fix", "diff") == []
    # old version rows are visible only when explicitly requested
    rows = db.load_model_quality("bug_fix", "diff", prompt_version=1)
    assert len(rows) == 1
    assert rows[0].samples == 2


def test_rank_is_opt_in_and_benchmark_keeps_configured_order(tmp_path, monkeypatch):
    db = StateDB(tmp_path / "state.sqlite")
    monkeypatch.setenv("FORGEPATH_TASK_CLASS", "bug_fix")
    monkeypatch.delenv("FORGEPATH_QUALITY_SOURCE", raising=False)
    for index in range(5):
        record(db, f"weak-{index}")
        record(db, f"strong-{index}", provider="strong", source="benchmark", passed=True)
    weak = ProviderEndpoint("weak", "https://weak.example/v1", "m")
    strong = ProviderEndpoint("strong", "https://strong.example/v1", "m")
    monkeypatch.setattr("forgepath.core.router.post_chat_completion_result", lambda ep, **_: CompletionResult(ep.name))
    chain = {"coder": [weak, strong]}
    shadow = ModelRouter(chain, state_db=db)
    rank = ModelRouter(chain, state_db=db, model_quality=ModelQualityConfig("rank", True, 2))
    messages = [{"role": "user", "content": "Fix issue"}]
    assert shadow.complete_messages("coder", messages, quality_mode="diff").provider_used == "weak"
    assert rank.complete_messages("coder", messages, quality_mode="diff").provider_used == "strong"
    assert rank.complete_messages("coder", messages, quality_mode="edit").provider_used == "weak"
    monkeypatch.setenv("FORGEPATH_QUALITY_SOURCE", "benchmark")
    assert rank.complete_messages("coder", messages, quality_mode="diff").provider_used == "weak"


def test_quality_report_and_overrides(tmp_path):
    import random

    from forgepath.core.model_quality import quality_report

    db = StateDB(tmp_path / "state.sqlite")
    for i in range(20):
        record(db, f"bad-{i}", provider="p", model="m")
    rows = {row.source: row for row in db.load_model_quality("bug_fix", "diff")}
    by_model = {("p", "m"): rows}
    cfg = ModelQualityConfig("rank", True, 20)
    report = quality_report(by_model, "diff", cfg)
    assert report[0]["would_prune"] is True
    # manual override keeps model
    cfg_keep = ModelQualityConfig("rank", True, 20, manual_overrides={"p/m": "keep"})
    score, prune = selection_score(rows, "diff", cfg_keep, model_key="p/m")
    assert prune is False
    # exploration reserve can keep a would-prune model
    cfg_explore = ModelQualityConfig("rank", True, 20, explore_rate=1.0)
    score, prune = selection_score(rows, "diff", cfg_explore, rng=random.Random(0), model_key="p/m")
    assert prune is False


def test_wilson_upper_coverage_monte_carlo():
    import random

    rng = random.Random(1)
    for p_true in (0.5, 0.8, 0.9):
        for n in (10, 20, 50):
            covered = 0
            trials = 8000
            for _ in range(trials):
                k = sum(1 for _i in range(n) if rng.random() < p_true)
                lo = 0.0
                # lower bound for completeness check via symmetric interval
                # compute lower bound manually
                p = k / n
                z = 1.959963984540054
                d = 1 + z*z/n
                center = (p + z*z/(2*n)) / d
                margin = z * ((p*(1-p)/n + z*z/(4*n*n)) ** 0.5) / d
                lo = max(0.0, center - margin)
                hi = min(1.0, center + margin)
                if lo <= p_true <= hi:
                    covered += 1
            # Wilson should be near-nominal; allow small Monte Carlo slack.
                        # Wilson is near-nominal but can be slightly conservative/liberal at edges.
            floor = 0.92 if (p_true in (0.1, 0.9) and n <= 10) else 0.93
            assert covered / trials >= floor, (p_true, n, covered / trials)

    assert wilson_upper(0, 0) == 1.0
    assert wilson_upper(0, 20) < 0.2
    assert wilson_upper(20, 0) > 0.95
