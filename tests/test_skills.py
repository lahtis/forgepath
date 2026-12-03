import json
from pathlib import Path

import pytest

from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.orchestrator import orchestrate_diff_task
from forgepath.core.roles import Role
from forgepath.core.router import ChatResponse
from forgepath.core.skills import SkillLoader, SkillsConfig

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
    package = _package(config_dir / "skills", "style", "CODER_ONLY: See [rules](references/rules.md).")
    refs = package / "references"
    refs.mkdir()
    (refs / "rules.md").write_text("CODER_REFERENCE", encoding="utf-8")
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
reviewer = ["review"]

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
        assert ("A local skill for this test." in message["content"]) == (role != "planner")
        assert ("REVIEWER_ONLY" in message["content"]) == (role == "reviewer")
        assert "UNUSED_REFERENCE" not in message["content"]
    activations = [e["message"] for e in result.events if e["message"].startswith("Activated skill")]
    assert activations == [
        "Activated skill style for coder (matched task phrase 'change the greeting').",
        "Activated skill review for reviewer (assigned to role).",
    ]


@pytest.mark.parametrize(
    ("reference", "error"),
    [
        ("references/../../private.md", "unsafe path"),
        ("references/linked.md", "unsafe path"),
        ("references/large.md", "exceeds the skill context budget"),
    ],
)
def test_skill_reference_reads_are_bounded_and_stay_in_package(tmp_path, reference, error):
    pytest.importorskip("yaml")
    package = _package(tmp_path / "skills", "review", f"Read `{reference}`.")
    refs = package / "references"
    refs.mkdir()
    secret = tmp_path / "skills" / "private.md"
    secret.write_text("external content", encoding="utf-8")
    (refs / "linked.md").symlink_to(secret)
    (refs / "large.md").write_text("x" * (32 * 1024), encoding="utf-8")
    config = SkillsConfig.from_dict({"directory": "skills", "roles": {"reviewer": ["review"]}})
    loader = SkillLoader(config, tmp_path, "Review the patch", lambda _: None)
    with pytest.raises(ValueError, match=error):
        loader.add_to_messages(Role.REVIEWER, [{"role": "system", "content": "Review."}])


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
