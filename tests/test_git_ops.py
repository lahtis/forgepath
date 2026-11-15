from pathlib import Path

from coding_agent.core.git_ops import GitRepo


def test_is_clean_and_branch(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    assert repo.is_clean() is True
    assert repo.current_branch() in {"main", "master"}


def test_generate_and_create_agent_branch(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    name = repo.generate_agent_branch_name("Fix parser bug!!")
    assert name.startswith("agent/")
    assert "fix-parser-bug" in name
    ok, branch, err = repo.ensure_agent_branch("Fix parser bug!!")
    assert ok is True, err
    assert repo.current_branch() == branch


def test_apply_patch_get_diff_and_rollback(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    diff = """--- a/README.md
+++ b/README.md
@@ -1 +1,2 @@
 hello
+world
"""
    res = repo.apply_patch(diff)
    assert res.success is True, res.error
    assert not repo.is_clean()
    shown = repo.get_diff()
    assert "+world" in shown

    rb = repo.rollback_uncommitted()
    assert rb.success is True
    assert repo.is_clean()


def test_apply_patch_failure(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    bad_diff = """--- a/README.md
+++ b/README.md
@@ -1 +1 @@
-not-there
+world
"""
    res = repo.apply_patch(bad_diff)
    assert res.success is False
    assert res.error or res.output


def test_grep_symbol(temp_git_repo: Path):
    (temp_git_repo / "a.py").write_text("def needle():\n    pass\n", encoding="utf-8")
    repo = GitRepo(temp_git_repo)
    out = repo.grep_symbol("needle")
    # untracked file may not appear in git grep; add it
    import subprocess
    subprocess.run(["git", "add", "a.py"], cwd=temp_git_repo, check=True)
    out = repo.grep_symbol("needle")
    assert "needle" in out
