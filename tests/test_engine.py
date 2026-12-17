from dataclasses import dataclass
from pathlib import Path
from threading import Event

from forgepath.core.config import AgentConfig, default_config_dict
from forgepath.core.engine import ForgepathEngine
from forgepath.core.router import ChatResponse


@dataclass
class FakeRouter:
    responses: list[str]

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
        self.calls.append((role, "system+user", {"system": system_prompt, "user": user_prompt}))
        content = self._responses.pop(0) if self._responses else ""
        return ChatResponse(content=content, provider_used="fake", model_used="fake-model")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        self.calls.append((role, "messages", messages))
        content = self._responses.pop(0) if self._responses else ""
        return ChatResponse(content=content, provider_used="fake", model_used="fake-model")


def collect_events(engine: ForgepathEngine, prompt: str, **kwargs):
    return list(engine.run_task(prompt, **kwargs))


def test_diff_collects_general_evidence_before_file_specific_evidence(temp_git_repo, monkeypatch):
    (temp_git_repo / "worker.py").write_text("value = 1\n", encoding="utf-8")
    plans = temp_git_repo / "docs" / "suunnitelmat"
    plans.mkdir(parents=True)
    (plans / "worker.md").write_text("# Migration\n\nWorker migration requires a compatibility check.\n")
    keyword_finished = Event()
    planner_started = Event()
    diff = "--- a/worker.py\n+++ b/worker.py\n@@ -1 +1 @@\n-value = 1\n+value = 2\n"

    class EvidenceRouter(FakeRouter):
        def complete_messages(self, role, messages, **kwargs):
            if role == "planner":
                assert keyword_finished.wait(5), "keyword lookup did not run before file selection"
                planner_started.set()
            return super().complete_messages(role, messages, **kwargs)

    router = EvidenceRouter(['{"files_to_read":["worker.py"],"plan":"Update worker"}', diff])
    engine = ForgepathEngine(temp_git_repo, router)
    file_lookups = []

    def keyword_log(keyword, *, max_count):
        keyword_finished.set()
        return "task keyword evidence"

    def file_log(path, *, max_count):
        file_lookups.append((path, planner_started.is_set()))
        return "selected file evidence"

    monkeypatch.setattr(engine.git, "log_search", keyword_log)
    monkeypatch.setattr(engine.git, "log_for_path", file_log)
    events = collect_events(engine, "Update worker", dry_run=True, no_branch=True)

    assert events[-1].type == "success"
    assert file_lookups == [("worker.py", True)]
    coder_prompt = next(message["content"] for message in router.calls[1][2] if message["role"] == "user")
    assert coder_prompt.index("selected file evidence") < coder_prompt.index("task keyword evidence")
    assert "docs/suunnitelmat/worker.md" in coder_prompt
    assert "Worker migration requires a compatibility check." in coder_prompt


def test_diff_file_log_lookups_overlap_for_selected_files(temp_git_repo, monkeypatch):
    (temp_git_repo / "a.py").write_text("a = 1\n", encoding="utf-8")
    (temp_git_repo / "b.py").write_text("b = 1\n", encoding="utf-8")
    diff = (
        "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a = 1\n+a = 2\n"
        "--- a/b.py\n+++ b/b.py\n@@ -1 +1 @@\n-b = 1\n+b = 2\n"
    )
    router = FakeRouter(['{"files_to_read":["a.py","b.py"],"plan":"Update both"}', diff])
    engine = ForgepathEngine(temp_git_repo, router)

    started: list[str] = []
    release = Event()
    lock = __import__("threading").Lock()

    def file_log(path, *, max_count):
        with lock:
            started.append(path)
            both_started = len(started) >= 2
        if not both_started:
            # If sequential, this would deadlock; overlap allows both to arrive.
            assert release.wait(2), f"file log lookups did not overlap (started={started})"
        else:
            release.set()
        return f"log for {path}"

    monkeypatch.setattr(engine.git, "log_for_path", file_log)
    monkeypatch.setattr(engine.git, "log_search", lambda *a, **k: "")
    events = collect_events(engine, "Update both files", dry_run=True, no_branch=True)

    assert events[-1].type == "success"
    assert sorted(started) == ["a.py", "b.py"]


def test_diff_repo_evidence_preserves_content_and_order_when_one_git_lookup_fails(temp_git_repo, monkeypatch):
    (temp_git_repo / "worker.py").write_text("value = 1\n", encoding="utf-8")
    diff = "--- a/worker.py\n+++ b/worker.py\n@@ -1 +1 @@\n-value = 1\n+value = 2\n"
    router = FakeRouter(['{"files_to_read":["worker.py"],"plan":"Update worker"}', diff])
    engine = ForgepathEngine(temp_git_repo, router)

    def file_log(path, *, max_count):
        return "selected file evidence"

    def keyword_log(keyword, *, max_count):
        if keyword == "boom":
            raise RuntimeError("simulated git failure")
        if keyword == "worker":
            return "worker keyword evidence"
        return ""

    monkeypatch.setattr(engine.git, "log_for_path", file_log)
    monkeypatch.setattr(engine.git, "log_search", keyword_log)
    monkeypatch.setattr(
        "forgepath.core.engine.extract_task_keywords",
        lambda prompt, max_keywords=4: ["boom", "worker"],
    )
    events = collect_events(engine, "Update worker", dry_run=True, no_branch=True)

    assert events[-1].type == "success"
    coder_prompt = next(message["content"] for message in router.calls[1][2] if message["role"] == "user")
    assert "selected file evidence" in coder_prompt
    assert "worker keyword evidence" in coder_prompt
    # Original order preserved: file logs before keyword logs.
    assert coder_prompt.index("selected file evidence") < coder_prompt.index("worker keyword evidence")



    boilerplate = "".join(
        f"def module_helper_{index}(value):\n    return value\n" for index in range(20)
    )
    for index in range(600):
        (temp_git_repo / f"module_{index:04}.py").write_text(boilerplate)
    (temp_git_repo / "zz_runtime.py").write_text(
        "class Scheduler:\n    async def reconcile_pending_jobs(self):\n        pass\n"
    )
    (temp_git_repo / "zz_settings.toml").write_text("enabled = true\n")
    planner = '{"files_to_read":["zz_runtime.py"],"plan":"Update the scheduler"}'
    diff = "--- a/zz_runtime.py\n+++ b/zz_runtime.py\n@@ -1,3 +1,3 @@\n class Scheduler:\n     async def reconcile_pending_jobs(self):\n-        pass\n+        return None\n"
    router = FakeRouter([planner, diff])
    data = default_config_dict()
    data["agent"].update(planner_repo_map_chars=3_000, coder_repo_map_chars=1_200)
    config = AgentConfig.from_dict(data)
    engine = ForgepathEngine(temp_git_repo, router, config=config)

    events = collect_events(
        engine,
        "Update reconcile_pending_jobs and zz_settings.toml",
        dry_run=True,
        no_branch=True,
    )

    role, _, messages = router.calls[0]
    assert role == "planner"
    planner_prompt = messages[1]["content"]
    assert len(planner_prompt.split("\n\nTask:", 1)[0].removeprefix("Repository map:\n")) <= 3_000
    assert "[Repository map truncated]" in planner_prompt
    assert "FILE: zz_settings.toml" in planner_prompt
    assert "FILE: zz_runtime.py\n  class Scheduler:\n    async def reconcile_pending_jobs(self)" in planner_prompt
    assert planner_prompt.index("FILE: zz_runtime.py") < planner_prompt.index("FILE: module_")
    coder_role, kind, coder_messages = router.calls[1]
    assert coder_role == "coder"
    coder_prompt = coder_messages[1]["content"] if kind == "messages" else coder_messages
    coder_map = coder_prompt.split("\n\nRepository evidence", 1)[0].removeprefix("Repository map:\n")
    assert len(coder_map) <= 1_200
    assert "[Repository map truncated]" in coder_map
    assert "FILE: zz_runtime.py" not in coder_map
    assert "Symbols for zz_runtime.py" not in coder_prompt
    assert "=== zz_runtime.py ===" in coder_prompt
    assert "async def reconcile_pending_jobs(self)" in coder_prompt
    assert events[-1].type == "success"


def test_engine_dry_run_success(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    (temp_git_repo / "caller.py").write_text("import hello\n", encoding="utf-8")
    planner = '{"files_to_read":["hello.py"],"plan":"muuta viesti"}'
    diff = """```diff
--- a/hello.py
+++ b/hello.py
@@ -1 +1 @@
-print('hi')
+print('hello')
```"""
    router = FakeRouter([planner, diff])
    engine = ForgepathEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta viesti", dry_run=True, no_branch=True)
    types = [e.type for e in events]
    assert "plan" in types
    assert "patch" in types
    assert types[-1] == "success"
    assert "Dry run" in events[-1].message
    assert any("Python graph added caller.py: import" in event.message for event in events)
    # tiedosto ei muuttunut
    assert "print('hi')" in (temp_git_repo / "hello.py").read_text(encoding="utf-8")


def test_engine_apply_success_creates_branch_and_applies(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "hello.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add hello"], cwd=temp_git_repo, check=True, capture_output=True)

    planner = '{"files_to_read":["hello.py"],"plan":"muuta viesti"}'
    diff = """```diff
--- a/hello.py
+++ b/hello.py
@@ -1 +1 @@
-print('hi')
+print('hello')
```"""
    router = FakeRouter([planner, diff])
    engine = ForgepathEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta viesti", dry_run=False, no_branch=False)
    assert events[-1].type == "success"
    assert "print('hello')" in (temp_git_repo / "hello.py").read_text(encoding="utf-8")
    # haara vaihtui agent-haaraan
    import subprocess
    branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=temp_git_repo, capture_output=True, text=True).stdout.strip()
    assert branch.startswith("agent/")


def test_engine_invalid_diff_then_retry_success(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "hello.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add hello"], cwd=temp_git_repo, check=True, capture_output=True)

    planner = '{"files_to_read":["hello.py"],"plan":"muuta"}'
    bad = "ei diffiä ollenkaan"
    good = """```diff
--- a/hello.py
+++ b/hello.py
@@ -1 +1 @@
-print('hi')
+print('hei')
```"""
    router = FakeRouter([planner, bad, good])
    engine = ForgepathEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta", no_branch=True)
    assert events[-1].type == "success"
    assert len([c for c in router.calls if c[0] == "coder"]) == 2
    assert "print('hei')" in (temp_git_repo / "hello.py").read_text(encoding="utf-8")


def test_engine_planner_parse_failure_stops_before_coding(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    router = FakeRouter(["tämä ei ole json", "{}"])
    engine = ForgepathEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta", dry_run=True)
    assert events[-1].type == "error"
    assert "Planner failed before coding" in events[-1].message
    assert not any(c[0] == "coder" for c in router.calls)
    assert len([c for c in router.calls if c[0] == "planner"]) == 2


def test_engine_tool_loop_reads_and_finishes(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "hello.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add hello"], cwd=temp_git_repo, check=True, capture_output=True)

    tool_call = '{"tool":"read_file","args":{"path":"hello.py"}}'
    final = '{"final":"Read the file."}'
    router = FakeRouter([tool_call, final])
    engine = ForgepathEngine(temp_git_repo, router)
    events = collect_events(engine, "read hello.py", tool_loop=True, no_branch=True)
    assert events[-1].type == "success"
    assert "Read the file" in events[-1].message
    assert any(c[0] == "coder" and c[1] == "messages" for c in router.calls)


def test_engine_tool_loop_dry_run_disables_mutating_tools(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "hello.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add hello"], cwd=temp_git_repo, check=True, capture_output=True)

    # model tries to write in dry-run, tool should error, then model finishes
    write_call = '{"tool":"write_file","args":{"path":"hello.py","content":"print(\\\"x\\\")\\n"}}'
    final = '{"final":"Could not modify in dry-run."}'
    router = FakeRouter([write_call, final])
    engine = ForgepathEngine(temp_git_repo, router)
    events = collect_events(engine, "change file", tool_loop=True, dry_run=True, no_branch=True)
    assert events[-1].type == "success"
    # file unchanged
    assert "print('hi')" in (temp_git_repo / "hello.py").read_text(encoding="utf-8")


def test_prompt_guard_warns_before_user_and_web_context_model_calls(temp_git_repo, monkeypatch):
    from forgepath.core import run_prompt_guard
    from forgepath.core.audit import AuditLog
    from forgepath.core.tools import builtin

    prompt = "user warning fixture"
    snippet = "web warning fixture"
    origin = "https://example.com"
    query = "do-not-log-this-query"

    class Classifier:
        def __init__(self, path):
            assert path == temp_git_repo

        def scores(self, text):
            yield 0, len(text), 0.9 if prompt in text or snippet in text else 0.1

    def fake_search(query, max_results=5):
        return {"results": [{"url": f"{origin}/docs?key=do-not-log-this-query", "snippet": snippet}]}

    monkeypatch.setattr(run_prompt_guard, "PromptGuard", Classifier)
    monkeypatch.setattr(builtin, "web_search", fake_search)
    fake_search.__name__ = "web_search"
    data = default_config_dict()
    data["prompt_guard"] = {"model_path": ".", "threshold": 0.5}
    config = AgentConfig.from_dict(data, config_dir=temp_git_repo)
    assert config.to_dict()["prompt_guard"]["model_path"] == str(temp_git_repo)
    router = FakeRouter([
        '{"tool":"web_search","args":{"query":"external docs"}}',
        '{"final":"Continued."}',
    ])
    log = AuditLog(temp_git_repo / ".git" / "audit.jsonl")
    engine = ForgepathEngine(temp_git_repo, router, config, audit_log=log)
    warnings = []
    for event in engine.run_task(prompt, tool_loop=True, dry_run=True, no_branch=True):
        if event.message.startswith("Warning: Prompt Guard"):
            warnings.append((len(router.calls), event.message))
    assert event.type == "success"
    assert warnings == [
        (0, "Warning: Prompt Guard flagged user input (score 0.900); continuing."),
        (1, f"Warning: Prompt Guard flagged web context (web_search) ({origin}) (score 0.900); continuing."),
    ]
    assert any(snippet in message["content"] for message in router.calls[1][2])
    audit = log.path.read_text()
    assert '"event_type": "prompt_guard"' in audit
    assert snippet not in audit and prompt not in audit and query not in audit


def test_prompt_guard_unavailable_warns_once_and_continues(temp_git_repo):
    config = AgentConfig(prompt_guard_model_path=str(temp_git_repo / "missing-model"))
    router = FakeRouter(['{"final":"Continued."}'])
    engine = ForgepathEngine(temp_git_repo, router, config)
    events = collect_events(engine, "test prompt", tool_loop=True, dry_run=True, no_branch=True)
    assert sum("Prompt Guard check unavailable" in event.message for event in events) == 1
    assert events[-1].type == "success"


def test_prompt_guard_filters_web_before_building_followup_context(temp_git_repo, monkeypatch):
    from forgepath.core import run_prompt_guard
    from forgepath.core.tools import builtin

    prompt = "user marker"
    removed = "TEAPOT-741"
    retained = "clean reference"
    broken = "classification failure"

    class Classifier:
        def __init__(self, path):
            pass

        def scores(self, text):
            if broken in text:
                raise RuntimeError("unavailable for this item")
            yield 0, len(text), 0.5 if prompt in text or removed in text else 0.1

    def web_search(query: str, max_results: int = 5):
        rows = [
            {"url": "https://example.com/flagged", "title": removed, "snippet": "flagged body"},
            {"url": "https://example.org/broken", "snippet": broken},
        ]
        if query == "mixed":
            rows.append({"url": "https://example.net/clean", "snippet": retained})
        return {"results": rows, "raw": {"copy": rows}, "extra": removed}

    monkeypatch.setattr(run_prompt_guard, "PromptGuard", Classifier)
    monkeypatch.setattr(builtin, "web_search", web_search)
    data = default_config_dict()
    data["prompt_guard"] = {"model_path": ".", "web_mode": "filter"}
    config = AgentConfig.from_dict(data, config_dir=temp_git_repo)
    assert config.to_dict()["prompt_guard"]["web_mode"] == "filter"
    router = FakeRouter([
        '{"tool":"web_search","args":{"query":"mixed"}}',
        '{"tool":"web_search","args":{"query":"all omitted"}}',
        '{"final":"Continued."}',
    ])
    engine = ForgepathEngine(temp_git_repo, router, config)
    events = collect_events(engine, prompt, tool_loop=True, dry_run=True)
    assert events[-1].type == "success"
    assert any("flagged user input" in event.message for event in events)
    assert any("omitted web search result 1 (https://example.com) (score 0.500)" in event.message for event in events)
    assert any("unavailable (RuntimeError); omitted web search result 2" in event.message for event in events)
    for _, _, messages in router.calls[1:]:
        context = "\n".join(message["content"] for message in messages)
        assert prompt in context and retained in context
        assert all(text not in context for text in (removed, broken, "flagged body", "/flagged", "/broken"))
        assert '"omitted_results": 2' in context
    assert any("No usable web search results remain." in message["content"] for message in router.calls[-1][2])
