import json
from pathlib import Path

import pytest

from forgepath.cli._parser import main
from forgepath.core import prompts
from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.orchestrator import orchestrate_diff_task
from forgepath.core.roles import Role
from forgepath.core.router import ChatResponse
from forgepath.core.skills import SkillLoader, SkillRegistry, SkillsConfig

_DIFF = "--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-hello\n+world\n"


def _package(root: Path, name: str, body: str) -> Path:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: >\n  A local skill for\n  this test.\n"
        f"metadata:\n  version: '1.0'\n---\n{body}\n",
        encoding="utf-8",
    )
    return directory


@pytest.mark.parametrize("edit_mode", [False, True])
def test_orchestration_loads_only_the_role_skills(temp_git_repo, tmp_path_factory, edit_mode):
    pytest.importorskip("yaml")
    config_dir = tmp_path_factory.mktemp("skill-config")
    package = _package(
        config_dir / "skills", "style",
        "CODER_ONLY: See [rules](references/rules.md), `references/manual.md` and `references/data.sqlite`.",
    )
    refs = package / "references"
    refs.mkdir()
    (refs / "rules.md").write_text("CODER_REFERENCE", encoding="utf-8")
    (refs / "manual.md").write_text(
        "UNRELATED_START\n" + "IRRELEVANT_MATERIAL\n" * 2500 + "\nGreeting uses the CODER_EXCERPT rule.\n",
        encoding="utf-8",
    )
    (refs / "data.sqlite").write_bytes(b"SQLite format 3\x00BINARY_PAYLOAD")
    (refs / "unused.md").write_text("UNUSED_REFERENCE", encoding="utf-8")
    _package(config_dir / "skills", "review", "REVIEWER_ONLY")
    config_path = config_dir / "config.toml"
    config_path.write_text(
        """
[providers.local]
base_url = "http://localhost:11434/v1"
model = "test"

[roles]
planner = ["local"]
coder = ["local"]
reviewer = ["local"]

[skills]
directory = "skills"

[skills.roles]
coder = ["style", "inactive"]
reviewer = ["optional-missing", "review"]

[skills.triggers]
style = ["change the greeting"]
inactive = ["greet"]
""",
        encoding="utf-8",
    )
    config = AgentConfig.load(config_path)
    assert AgentConfig.from_dict(config.to_dict()).skills == config.skills
    calls = []

    class Router:
        def complete_messages(self, role, messages, **kwargs):
            calls.append((role, messages[0]))
            if role == "planner":
                content = '{"files_to_read": ["README.md"], "plan": "Update the greeting"}'
            elif role == "reviewer":
                content = "APPROVED: looks good"
            elif not edit_mode:
                content = _DIFF
            elif kwargs.get("output_kind") == "edit_json":
                content = json.dumps({"edits": [{
                    "path": "README.md", "old_string": "hello", "new_string": "world",
                }]})
            else:
                content = ""
            return ChatResponse(content, "local", "test")

    engine = ForgepathEngine(temp_git_repo, Router(), config=config)
    result = orchestrate_diff_task(
        "CHANGE the   greeting to world", engine, dry_run=True, edit_mode=edit_mode,
    )

    assert result.outcome == "dry_run", result.events
    assert [role for role, _ in calls] == (
        ["planner", "coder", "coder", "reviewer"] if edit_mode else ["planner", "coder", "reviewer"]
    )
    for role, message in calls:
        assert message["role"] == "system"
        assert ("CODER_ONLY" in message["content"]) == (role == "coder")
        assert ("CODER_REFERENCE" in message["content"]) == (role == "coder")
        assert ("CODER_EXCERPT" in message["content"]) == (role == "coder")
        assert "UNRELATED_START" not in message["content"]
        assert message["content"].count("IRRELEVANT_MATERIAL") < 50
        assert "BINARY_PAYLOAD" not in message["content"]
        assert ("A local skill for this test." in message["content"]) == (role != "planner")
        assert ("REVIEWER_ONLY" in message["content"]) == (role == "reviewer")
        assert "UNUSED_REFERENCE" not in message["content"]
    activations = [e["message"] for e in result.events if e["message"].startswith("Activated skill")]
    assert activations == [
        "Activated skill style for coder (matched task phrase 'change the greeting').",
        "Activated skill review for reviewer (assigned to role).",
    ]
    warnings = [e["message"] for e in result.events if "Skipping optional skill" in e["message"]]
    assert len(warnings) == 1 and "Skill optional-missing" in warnings[0]


@pytest.mark.parametrize(
    ("contents", "warning"),
    [
        (None, "was not found in skills.directory"),
        ("", "requires YAML frontmatter"),
        ("---\nname: code-review\ndescription: Code review.\n---\n", "SKILL.md has no instructions"),
    ],
)
def test_missing_or_empty_reviewer_skill_uses_the_builtin_prompt(
    temp_git_repo, tmp_path_factory, contents, warning,
):
    pytest.importorskip("yaml")
    config_dir = tmp_path_factory.mktemp("skill-preflight")
    config = config_dir / "config.toml"
    config.write_text(
        '[providers.local]\nbase_url = "http://localhost:11434/v1"\nmodel = "test"\n'
        '[roles]\nplanner = ["local"]\ncoder = ["local"]\nreviewer = ["local"]\n'
        '[skills]\ndirectory = "skills"\n[skills.roles]\nreviewer = ["code-review"]\n',
        encoding="utf-8",
    )
    if contents is not None:
        package = config_dir / "skills" / "code-review"
        package.mkdir(parents=True)
        (package / "SKILL.md").write_text(contents, encoding="utf-8")
    calls = []

    class Router:
        def complete_messages(self, role, messages, **kwargs):
            calls.append(role)
            if role == "planner":
                content = '{"files_to_read": ["README.md"], "plan": "Update the greeting"}'
            elif role == "coder":
                content = _DIFF
            else:
                assert role == "reviewer"
                assert messages[0] == {"role": "system", "content": prompts.SYSTEM_REVIEWER}
                assert "world" in messages[1]["content"]
                content = "APPROVED: looks good"
            return ChatResponse(content, "local", "test")

    engine = ForgepathEngine(temp_git_repo, Router(), config=AgentConfig.load(config, read_dotenv=False))
    result = orchestrate_diff_task("Update README", engine, dry_run=True)
    assert result.outcome == "dry_run", result.events
    assert calls == ["planner", "coder", "reviewer"]
    assert sum(warning in event["message"] for event in result.events) == 1


@pytest.mark.parametrize(
    ("reference", "error"),
    [
        ("references/../../private.md", "unsafe path"),
        ("references/linked.md", "unsafe path"),
    ],
)
def test_skill_reference_reads_stay_in_package(tmp_path, reference, error):
    pytest.importorskip("yaml")
    package = _package(tmp_path / "skills", "review", f"Read `{reference}`.")
    refs = package / "references"
    refs.mkdir()
    secret = tmp_path / "skills" / "private.md"
    secret.write_text("external content", encoding="utf-8")
    (refs / "linked.md").symlink_to(secret)
    config = SkillsConfig.from_dict({"directory": "skills", "roles": {"reviewer": ["review"]}})
    loader = SkillLoader(config, tmp_path, "Review the patch", lambda _: None)
    with pytest.raises(ValueError, match=error):
        loader.add_to_messages(Role.REVIEWER, [{"role": "system", "content": "Review."}])


def test_large_reference_without_matches_leaves_other_skill_instructions_available(tmp_path):
    pytest.importorskip("yaml")
    root = tmp_path / "skills"
    package = _package(root, "review", "Review the patch using `references/manual.md`.")
    (package / "references").mkdir()
    (package / "references" / "manual.md").write_text("Unrelated material.\n" * 3000, encoding="utf-8")
    _package(root, "style", "SECOND_SKILL_INSTRUCTIONS")
    config = SkillsConfig.from_dict({"directory": "skills", "roles": {"reviewer": ["review", "style"]}})
    loader = SkillLoader(config, tmp_path, "Katselmoi korjaus", lambda _: None)

    messages = loader.add_to_messages(Role.REVIEWER, [{"role": "system", "content": "Review."}])

    assert "SECOND_SKILL_INSTRUCTIONS" in messages[0]["content"]
    assert "Unrelated material." not in messages[0]["content"]


def test_reference_excerpts_fit_the_role_budget_after_all_skill_instructions(tmp_path):
    pytest.importorskip("yaml")
    root = tmp_path / "skills"
    package = _package(root, "review", "Read `references/manual.md`.\n" + "A" * 16000)
    (package / "references").mkdir()
    (package / "references" / "manual.md").write_text(
        ("ylläpito " + "ä" * 500 + "\n") * 60, encoding="utf-8",
    )
    _package(root, "style", "B" * 16000 + "\nSECOND_SKILL_INSTRUCTIONS")
    config = SkillsConfig.from_dict({"directory": "skills", "roles": {"reviewer": ["review", "style"]}})
    loader = SkillLoader(config, tmp_path, "Katselmoi ylläpito", lambda _: None)

    messages = loader.add_to_messages(Role.REVIEWER, [{"role": "system", "content": "Review."}])

    context = messages[0]["content"].split("### Skill: ", 1)[1]
    assert "SECOND_SKILL_INSTRUCTIONS" in context
    assert "ylläpito" in context
    assert len(("### Skill: " + context).encode("utf-8")) <= 32 * 1024


def test_registry_discovers_metadata_without_loading_unassigned_instructions(tmp_path):
    pytest.importorskip("yaml")
    root = tmp_path / "skills"
    ready = _package(root, "review", "SELECTED_BODY")
    future = _package(root, "future", "UNASSIGNED_BODY")
    with (future / "SKILL.md").open("ab") as stream:
        stream.write(b"\xff" * (32 * 1024))
    invalid = _package(root, "invalid", "INVALID_BODY")
    (invalid / "SKILL.md").write_text("---\nname: different\ndescription: Mismatch\n---\n", encoding="utf-8")
    (root / "linked").symlink_to(ready, target_is_directory=True)

    registry = SkillRegistry.discover(root)

    assert list(registry.skills) == ["future", "review"]
    assert registry.require("future").description == "A local skill for this test."
    assert registry.require("review").path == ready / "SKILL.md"
    with pytest.raises(ValueError, match="matching name"):
        registry.require("invalid")
    config = SkillsConfig.from_dict({"directory": "skills", "roles": {"reviewer": ["review"]}})
    loader = SkillLoader(config, tmp_path, "Review the patch", lambda _: None)
    messages = [{"role": "system", "content": "Review."}]
    context = loader.add_to_messages(Role.REVIEWER, messages)[0]["content"]
    assert "SELECTED_BODY" in context
    assert "UNASSIGNED_BODY" not in context
    config.roles["coder"] = ["future"]
    with pytest.raises(ValueError, match="exceeds the skill context budget"):
        loader.add_to_messages(Role.CODER, messages)


def test_skill_loader_creates_a_configured_directory_before_any_skill_activates(tmp_path):
    directory = tmp_path / "nested" / "skills"
    config = SkillsConfig(directory="nested/skills")
    SkillLoader(config, tmp_path, "Review the patch", lambda _: None)

    assert directory.is_dir()
    assert list(directory.iterdir()) == []


def test_skills_list_creates_a_configured_home_directory(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    directory = tmp_path / ".config" / "forgepath" / "skills"
    config = tmp_path / "config.toml"
    config.write_text(
        '[providers.local]\nbase_url = "http://localhost:11434/v1"\nmodel = "test"\n'
        '[roles]\nplanner = ["local"]\ncoder = ["local"]\n'
        '[skills]\ndirectory = "~/.config/forgepath/skills"\n',
        encoding="utf-8",
    )

    for _ in range(2):
        assert main(["skills", "list", "--config", str(config), "--json"]) == 0
        assert json.loads(capsys.readouterr().out) == {
            "directory": str(directory), "skills": [], "errors": {},
        }
        assert directory.is_dir()


def test_skills_list_cli_reports_discovered_and_configured_skills(tmp_path, capsys, monkeypatch):
    pytest.importorskip("yaml")
    dotenv_loads: list[str] = []
    monkeypatch.setenv("FORGEPATH_LOAD_DOTENV", "1")
    monkeypatch.setattr("forgepath.cli._parser.load_global_dotenv", lambda: dotenv_loads.append("global"))
    monkeypatch.setattr("forgepath.core.config.load_dotenv_for_config", lambda _: dotenv_loads.append("config"))
    root = tmp_path / "skills"
    package = _package(root, "review", "REVIEWER_BODY")
    _package(root, "unused", "UNUSED_BODY")
    config = tmp_path / "config.toml"
    config.write_text(
        '[providers.local]\nbase_url = "http://localhost:11434/v1"\nmodel = "test"\n'
        '[roles]\nplanner = ["local"]\ncoder = ["local"]\n'
        '[skills]\ndirectory = "skills"\n[skills.roles]\nreviewer = ["review"]\n',
        encoding="utf-8",
    )

    assert main(["skills", "list", "--config", str(config), "--json"]) == 0
    assert not dotenv_loads
    output = capsys.readouterr().out
    assert "REVIEWER_BODY" not in output
    assert "UNUSED_BODY" not in output
    listed = json.loads(output)
    assert listed["directory"] == str(root)
    assert listed["errors"] == {}
    assert [(item["name"], item["roles"]) for item in listed["skills"]] == [
        ("review", ["reviewer"]), ("unused", []),
    ]
    assert listed["skills"][0]["path"] == str(package / "SKILL.md")


@pytest.mark.parametrize(
    "config",
    [
        {"roles": {"reviewer": ["review"]}},
        {"directory": "skills", "roles": {"tester": ["review"]}},
        {"directory": "skills", "roles": {"reviewer": ["../review"]}},
        {"directory": "skills", "roles": {"reviewer": ["review"]}, "triggers": {"other": ["x"]}},
    ],
)
def test_invalid_skills_config_fails_before_running(config):
    with pytest.raises(ValueError, match=r"skills\."):
        SkillsConfig.from_dict(config)
