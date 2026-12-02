import sqlite3

from forgepath.core.model_quality import ModelQualityConfig, selection_score
from forgepath.core.providers.openai_compat import CompletionResult, ProviderEndpoint
from forgepath.core.router import ModelRouter
from forgepath.core.state_db import StateDB


def record(db, run_id, *, provider="weak", model="m", source="live", mode="diff", passed=False):
    db.record_model_quality(
        run_id=run_id, provider=provider, model=model, source=source, mode=mode,
        task_class="bug_fix", passed=passed, retries=0, duration_ms=100,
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
    assert selection_score(rows, "diff", ModelQualityConfig("rank", True, 2))[1] is False
    record(db, "other")
    rows = {row.source: row for row in db.load_model_quality("bug_fix", "diff")}
    assert selection_score(rows, "diff", ModelQualityConfig("rank", True, 2))[1] is True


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
