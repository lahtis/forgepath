from __future__ import annotations

import json
import subprocess
from pathlib import Path

from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.git_ops import GitRepo
from forgepath.core.token_estimation import estimate_messages_tokens


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _make_repo(repo: Path) -> tuple[str, str]:
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    # 600 filler files to make a large repo map.
    for i in range(600):
        p = repo / "filler" / f"f_{i:03d}.py"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"def filler_{i}():\n    return {i}\n", encoding="utf-8")
    # Task-relevant file at end of path order, essential symbol at end of long file.
    target = repo / "z_last" / "target_feature.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# target feature module", "", "value = 0", ""]
    for i in range(260):
        lines.append(f"def noise_{i}():")
        lines.append(f"    return {i}")
        lines.append("")
    lines += [
        "def target_fix():",
        "    \"\"\"Essential symbol for the task.\"\"\"",
        "    return 'fixed'",
        "",
    ]
    target.write_text("\n".join(lines), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    task = "Fix target_fix in z_last/target_feature.py so it returns the fixed value."
    return task, "z_last/target_feature.py"


def _planner_response() -> str:
    return json.dumps({
        "files_to_read": ["z_last/target_feature.py"],
        "plan": "Update target_fix in z_last/target_feature.py to return the fixed value.",
    })


def _coder_diff() -> str:
    return (
        "diff --git a/z_last/target_feature.py b/z_last/target_feature.py\n"
        "--- a/z_last/target_feature.py\n"
        "+++ b/z_last/target_feature.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-# target feature module\n"
        "+# target feature module\n"
    )


def _config() -> AgentConfig:
    return AgentConfig.from_dict({
        "providers": {
            "planner-big": {"base_url": "https://planner-big.test/v1", "model": "planner-big", "max_ctx": 128000},
            "planner-small": {"base_url": "https://planner-small.test/v1", "model": "planner-small", "max_ctx": 4096},
            "coder-big": {"base_url": "https://coder-big.test/v1", "model": "coder-big", "max_ctx": 128000},
            "coder-small": {"base_url": "https://coder-small.test/v1", "model": "coder-small", "max_ctx": 4096},
        },
        "roles": {
            "planner": {"chain": ["planner-big", "planner-small"]},
            "coder": {"chain": ["coder-big", "coder-small"]},
        },
        "agent": {"load_dotenv": False, "rate_limits": {"enabled": False}, "state_db": False},
    })


def _run_engine(repo: Path, task: str, monkeypatch, *, fail_primary: bool):
    cfg = _config()
    calls: list[dict] = []

    def offline_chat(ep, messages, **kwargs):
        calls.append({
            "provider": ep.name,
            "model": ep.model,
            "messages": messages,
        })
        if fail_primary and ep.model in {"planner-big", "coder-big"}:
            raise RuntimeError(f"forced failure for {ep.model}")
        if "planner" in ep.name:
            return _planner_response(), None, None
        return _coder_diff(), None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    from forgepath.core.router import ModelRouter
    router = ModelRouter.from_config(cfg)
    engine = ForgepathEngine(repo, router, cfg)
    events = list(engine.run_task(task, dry_run=True, no_branch=True))
    return events, calls


def test_context_budget_rebuilds_material_per_model_and_keeps_essential_context(tmp_path, monkeypatch):
    task, target_path = _make_repo(tmp_path)

    # Primary path succeeds.
    events_ok, calls_ok = _run_engine(tmp_path, task, monkeypatch, fail_primary=False)
    assert not any(e.type == "error" for e in events_ok), [e.message for e in events_ok if e.type == "error"]
    planner_ok = [c for c in calls_ok if "planner" in c["provider"]]
    coder_ok = [c for c in calls_ok if "coder" in c["provider"]]
    assert planner_ok and planner_ok[0]["model"] == "planner-big"
    assert coder_ok and coder_ok[0]["model"] == "coder-big"

    # Fallback path forces primary model failure for both roles.
    events_fb, calls_fb = _run_engine(tmp_path, task, monkeypatch, fail_primary=True)
    assert not any(e.type == "error" for e in events_fb), [e.message for e in events_fb if e.type == "error"]

    planner_calls = [c for c in calls_fb if "planner" in c["provider"]]
    coder_calls = [c for c in calls_fb if "coder" in c["provider"]]
    assert [c["model"] for c in planner_calls[:2]] == ["planner-big", "planner-small"]
    assert [c["model"] for c in coder_calls[:2]] == ["coder-big", "coder-small"]

    # Large model gets more task-related material than small model.
    planner_big_user = planner_calls[0]["messages"][-1]["content"]
    planner_small_user = planner_calls[1]["messages"][-1]["content"]
    coder_big_user = coder_calls[0]["messages"][-1]["content"]
    coder_small_user = coder_calls[1]["messages"][-1]["content"]
    assert len(planner_big_user) > len(planner_small_user)
    assert len(coder_big_user) > len(coder_small_user)

    # Small model keeps essential task/path/symbol/plan/snippet.
    for content in (planner_small_user, coder_small_user):
        assert "target_fix" in content
        assert target_path in content
    assert "Update target_fix" in coder_small_user  # plan
    assert "def target_fix" in coder_small_user      # needed source snippet
    assert "Essential symbol for the task." in coder_small_user

    # Map text is bounded before prompt assembly (compacted repo map stays within budget).
    def repo_map_block(content: str) -> str:
        start = content.find("Repository map:\n")
        if start == -1:
            return ""
        end = content.find("\n\nRepository evidence", start)
        if end == -1:
            end = content.find("\n\nTask:", start)
        return content[start:end if end != -1 else None]

    planner_small_map = repo_map_block(planner_small_user)
    coder_small_map = repo_map_block(coder_small_user)
    planner_big_map = repo_map_block(planner_big_user)
    coder_big_map = repo_map_block(coder_big_user)
    assert planner_small_map and coder_small_map
    assert len(planner_small_map) < len(planner_big_map)
    assert len(coder_small_map) < len(coder_big_map)
    # Bounded by per-model budget (and stays bounded even with 600 filler files).
    assert len(planner_small_map) <= 7000
    assert len(coder_small_map) <= 4000
    # Essential file is still present despite 600 filler files.
    assert target_path in planner_small_map
    assert target_path in coder_small_map

    # Each model attempt fits its own window (estimated input + response reserve).
    windows = {"planner-big": 128000, "planner-small": 4096, "coder-big": 128000, "coder-small": 4096}
    reserves = {"planner-big": 1024, "planner-small": 1024, "coder-big": 4096, "coder-small": 1024}
    for call in planner_calls[:2] + coder_calls[:2]:
        model = call["model"]
        est = estimate_messages_tokens(call["messages"], model=model, provider=call["provider"])
        assert est + reserves[model] <= windows[model], (model, est, reserves[model], windows[model])


def test_read_files_for_context_focuses_relevant_regions_and_keeps_end_symbol(tmp_path):
    from forgepath.core.context import read_files_for_context

    src = tmp_path / "mod.py"
    lines = ["# module header", "import os", ""]
    for i in range(80):
        lines += [f"def filler_{i}():", f"    return {i}", ""]
    lines += [
        "def important_middle():",
        "    \"\"\"Relevant helper.\"\"\"",
        "    return 'middle'",
        "",
    ]
    for i in range(80, 160):
        lines += [f"def filler_{i}():", f"    return {i}", ""]
    lines += [
        "def target_fix():",
        "    \"\"\"Essential symbol for the task.\"\"\"",
        "    return 'fixed'",
        "",
    ]
    src.write_text("\n".join(lines), encoding="utf-8")

    out = read_files_for_context(
        tmp_path,
        ["mod.py"],
        max_files=1,
        max_chars_per_file=900,
        max_total_chars=900,
        focus_keywords=["target_fix", "important_middle"],
    )
    assert "def target_fix" in out
    assert "def important_middle" in out
    # Irrelevant early filler should be trimmed away.
    assert "def filler_10():" not in out


def test_retry_feedback_is_budgeted_and_keeps_task_and_error(tmp_path, monkeypatch):
    task, target_path = _make_repo(tmp_path)
    cfg = AgentConfig.from_dict({
        "providers": {
            "planner": {"base_url": "https://planner.test/v1", "model": "planner", "max_ctx": 8192},
            "coder": {"base_url": "https://coder.test/v1", "model": "coder", "max_ctx": 4096},
        },
        "roles": {"planner": {"chain": ["planner"]}, "coder": {"chain": ["coder"]}},
        "agent": {"load_dotenv": False, "rate_limits": {"enabled": False}, "state_db": False},
    })
    calls = []
    responses = [_planner_response(), "Here is a plain explanation without any patch.", _coder_diff()]

    def offline_chat(ep, messages, **kwargs):
        calls.append({"provider": ep.name, "model": ep.model, "messages": messages})
        if responses:
            return responses.pop(0), None, None
        return _coder_diff(), None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    from forgepath.core.router import ModelRouter
    engine = ForgepathEngine(tmp_path, ModelRouter.from_config(cfg), cfg)
    events = list(engine.run_task(task, dry_run=True, no_branch=True))
    assert not any(e.type == "error" for e in events), [e.message for e in events if e.type == "error"]

    coder_calls = [c for c in calls if c["provider"] == "coder"]
    assert len(coder_calls) >= 2
    retry_user = coder_calls[1]["messages"][-1]["content"]
    assert task[:20] in retry_user
    assert "target_fix" in retry_user
    assert "unified diff" in retry_user.lower()
    est = estimate_messages_tokens(coder_calls[1]["messages"], model="coder", provider="coder")
    assert est + 1024 <= 4096


def test_context_trim_report_records_omitted_line_ranges_locally(tmp_path, monkeypatch):
    from forgepath.core.context import read_files_for_context

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    src = tmp_path / "mod.py"
    lines = ["# header", ""]
    for i in range(120):
        lines += [f"def filler_{i}():", f"    return {i}", ""]
    lines += ["def target_fix():", "    return 'fixed'", ""]
    src.write_text("\n".join(lines), encoding="utf-8")

    report = []
    out = read_files_for_context(
        tmp_path,
        ["mod.py"],
        max_files=1,
        max_chars_per_file=500,
        max_total_chars=500,
        focus_keywords=["target_fix"],
        trim_report=report,
    )
    assert "def target_fix" in out
    assert report
    entry = report[0]
    assert entry["path"] == "mod.py"
    assert entry["omitted_line_ranges"]
    # No source code content is stored in the report.
    blob = json.dumps(report, ensure_ascii=False)
    assert "return 'fixed'" not in blob
    assert "filler_50" not in blob

    engine = object.__new__(ForgepathEngine)
    engine.repo_path = tmp_path
    engine._record_context_trim(report, role="coder")
    files = list((tmp_path / "home" / ".cache" / "forgepath" / "context_trim").glob("*.jsonl"))
    assert files
    saved = files[0].read_text(encoding="utf-8")
    record = json.loads(saved.strip().splitlines()[-1])
    assert record["role"] == "coder"
    assert record["repo"] == str(tmp_path)
    assert record["omitted"][0]["path"] == "mod.py"
    assert "return 'fixed'" not in saved
