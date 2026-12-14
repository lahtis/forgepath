from pathlib import Path

from forgepath.core.git_ops import GitRepo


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


def test_apply_patch_check_only_success_does_not_modify(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    diff = """--- a/README.md
+++ b/README.md
@@ -1 +1,2 @@
 hello
+world
"""
    assert repo.is_clean()
    res = repo.apply_patch(diff, check_only=True)
    assert res.success is True, res.error or res.output
    assert repo.is_clean()
    assert "+world" not in repo.get_diff()


def test_apply_patch_check_only_failure_does_not_modify(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    bad_diff = """--- a/README.md
+++ b/README.md
@@ -1 +1 @@
-not-there
+world
"""
    assert repo.is_clean()
    res = repo.apply_patch(bad_diff, check_only=True)
    assert res.success is False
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


def test_git_history_helpers(temp_git_repo: Path):
    import subprocess
    repo = GitRepo(temp_git_repo)
    # create a change and commit to have searchable history
    f = temp_git_repo / "hist.py"
    f.write_text("def magic_token():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "hist.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add magic_token"], cwd=temp_git_repo, check=True, capture_output=True, text=True)

    log_path = repo.log_for_path("hist.py", max_count=5)
    assert "add magic_token" in log_path

    log_s = repo.log_search("magic_token", max_count=5)
    assert "add magic_token" in log_s

    blame = repo.blame("hist.py")
    assert "magic_token" in blame


def test_rollback_paths_preserves_user_dirty_tracked_changes_and_removes_agent_untracked(temp_git_repo: Path):
    import subprocess

    repo = GitRepo(temp_git_repo)
    # User has pre-existing dirty tracked change (should be preserved)
    readme = temp_git_repo / "README.md"
    readme.write_text("user change\n", encoding="utf-8")

    # Agent will touch an existing tracked file and create a new untracked file
    tracked = temp_git_repo / "tracked.py"
    tracked.write_text("old\n", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add tracked"], cwd=temp_git_repo, check=True, capture_output=True, text=True)

    snap = repo.snapshot_paths(["tracked.py", "new_file.py"])
    tracked.write_text("agent change\n", encoding="utf-8")
    (temp_git_repo / "new_file.py").write_text("agent created\n", encoding="utf-8")

    rb = repo.rollback_paths(snap)
    assert rb.success is True, rb.error
    assert tracked.read_text(encoding="utf-8") == "old\n"
    assert not (temp_git_repo / "new_file.py").exists()
    # User's dirty tracked change must remain
    assert readme.read_text(encoding="utf-8") == "user change\n"


def test_snapshot_and_rollback_paths_restores_modified_file(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    readme = temp_git_repo / "README.md"
    original = readme.read_text(encoding="utf-8")
    snap = repo.snapshot_paths(["README.md"])
    readme.write_text("changed\n", encoding="utf-8")
    rb = repo.rollback_paths(snap)
    assert rb.success is True, rb.error
    assert readme.read_text(encoding="utf-8") == original


def test_rollback_paths_removes_file_that_did_not_exist(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    snap = repo.snapshot_paths(["ghost.txt"])
    (temp_git_repo / "ghost.txt").write_text("temp\n", encoding="utf-8")
    rb = repo.rollback_paths(snap)
    assert rb.success is True, rb.error
    assert not (temp_git_repo / "ghost.txt").exists()


def test_rollback_paths_preserves_symlinks_and_file_permissions(temp_git_repo):
    repo = GitRepo(temp_git_repo)
    original = temp_git_repo / "README.md"
    original.chmod(0o755)
    existing_link = temp_git_repo / "existing-link"
    existing_link.symlink_to("missing")
    new_link = temp_git_repo / "new-link"
    snap = repo.snapshot_paths(["README.md", "existing-link", "new-link"])

    new_link.symlink_to("README.md")
    existing_link.unlink()
    existing_link.write_text("replacement", encoding="utf-8")
    original.chmod(0o644)

    result = repo.rollback_paths(snap)
    assert result.success, result.error
    assert original.read_bytes() == b"hello\n"
    assert original.stat().st_mode & 0o777 == 0o755
    assert existing_link.readlink() == Path("missing")
    assert not new_link.is_symlink()


def test_get_diff_includes_untracked_new_files(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    new_file = temp_git_repo / "src" / "new_module.py"
    new_file.parent.mkdir()
    new_file.write_text("value = 1\n", encoding="utf-8")

    diff = repo.get_diff()

    assert "diff --git a/src/new_module.py b/src/new_module.py" in diff
    assert "new file mode 100644" in diff
    assert "+value = 1" in diff
    # Displaying the diff must not touch the index.
    assert repo.is_clean() is False


def test_get_diff_can_skip_untracked_files(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    (temp_git_repo / "notes.txt").write_text("draft\n", encoding="utf-8")

    assert repo.get_diff() != ""
    assert repo.get_diff(include_untracked=False) == ""


def test_scratch_notes_are_project_local_and_ignored(temp_git_repo: Path):
    repo = GitRepo(temp_git_repo)
    assert not (temp_git_repo / "scratch").exists()
    first = repo.create_scratch_notes()
    second = repo.create_scratch_notes()
    assert first != second
    assert first.parent == temp_git_repo / "scratch"
    first.write_text("- Tool failed\n", encoding="utf-8")
    assert "- Tool failed" in repo.read_scratch_notes()
    assert repo.is_clean()
