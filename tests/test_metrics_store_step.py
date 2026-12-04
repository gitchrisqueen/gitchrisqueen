"""Run the metrics workflow's "store" job step against a local bare repository.

The step's shell text is read out of the `store` job in
.github/workflows/metrics.yml and run with bash, so this tests the code that
ships, not a copy. The bare repository stands in for origin. Nothing touches
the network. Every test also proves that main on the stand-in origin is never
touched (the `origin` fixture asserts it on teardown).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
STEP_NAME = "Store the snapshot on the metrics-data branch"

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("bash") is None, reason="needs git and bash"
)


def step_script() -> str:
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "metrics.yml").read_text(encoding="utf-8"))
    for step in wf["jobs"]["store"]["steps"]:
        if step.get("name") == STEP_NAME:
            return step["run"]
    raise AssertionError(f"step not found: {STEP_NAME}")


def git(*args, cwd=None, check=True):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=check, capture_output=True, text=True)


def head(origin, ref):
    return git("--git-dir", str(origin), "rev-parse", ref).stdout.strip()


@pytest.fixture()
def origin(tmp_path):
    bare = tmp_path / "origin.git"
    git("init", "--bare", "--initial-branch=main", str(bare))
    seed = tmp_path / "seed"
    git("init", "--initial-branch=main", str(seed))
    (seed / "README.md").write_text("main\n", encoding="utf-8")
    git("add", "README.md", cwd=seed)
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-m", "seed", cwd=seed)
    git("push", str(bare), "main", cwd=seed)
    main_before = head(bare, "refs/heads/main")
    yield bare
    # Every test: the store job never moves main on origin, and never makes other branches.
    assert head(bare, "refs/heads/main") == main_before
    heads = git("--git-dir", str(bare), "for-each-ref", "refs/heads", "--format=%(refname)").stdout.split()
    assert set(heads) <= {"refs/heads/main", "refs/heads/metrics-data"}


def run_step(tmp_path, origin, name, files, hooks=None):
    """One fresh runner: a clone of main, the downloaded artifact in incoming/, a clean temp dir.

    files maps a path under incoming/ to its text. hooks maps a git hook name to
    a script installed in the runner's clone (to simulate a race or a bad branch).
    """
    clone = tmp_path / f"runner-{name}"
    git("clone", "--quiet", str(origin), str(clone))
    for rel, body in files.items():
        target = clone / "incoming" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    for hook, script in (hooks or {}).items():
        path = clone / ".git" / "hooks" / hook
        path.write_text(script, encoding="utf-8")
        path.chmod(0o755)
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "RETRY_SLEEP_UNIT": "0",
    }
    return subprocess.run(["bash", "-c", step_script()], cwd=clone, env=env, capture_output=True, text=True)


def one(date, body='{"n": 1}\n'):
    return {f"data/metrics/github-{date}.json": body}


def branch_files(origin):
    out = git("--git-dir", str(origin), "ls-tree", "-r", "--name-only", "metrics-data").stdout
    return sorted(out.split())


def metrics_ref(origin):
    return head(origin, "refs/heads/metrics-data")


def has_branch(origin):
    return "refs/heads/metrics-data" in git(
        "--git-dir", str(origin), "for-each-ref", "refs/heads", "--format=%(refname)"
    ).stdout.split()


def test_first_run_creates_the_orphan_branch(tmp_path, origin):
    r = run_step(tmp_path, origin, "one", one("2026-12-07"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "creating it as an orphan branch" in r.stdout
    assert branch_files(origin) == ["README.md", "data/metrics/github-2026-12-07.json"]
    root = metrics_ref(origin)
    assert git("--git-dir", str(origin), "rev-list", "--max-parents=0", "metrics-data").stdout.strip() == root
    msg = git("--git-dir", str(origin), "log", "-1", "--format=%an|%s", "metrics-data").stdout.strip()
    assert msg == "github-actions[bot]|chore: weekly traffic snapshot [skip ci]"
    readme = git("--git-dir", str(origin), "show", "metrics-data:README.md").stdout
    assert readme.startswith("# metrics-data\n")


def test_second_run_appends_and_third_unchanged_run_pushes_nothing(tmp_path, origin):
    assert run_step(tmp_path, origin, "one", one("2026-12-07")).returncode == 0
    root = metrics_ref(origin)

    r = run_step(tmp_path, origin, "two", one("2026-12-14", '{"n": 2}\n'))
    assert r.returncode == 0, r.stdout + r.stderr
    assert branch_files(origin) == [
        "README.md",
        "data/metrics/github-2026-12-07.json",
        "data/metrics/github-2026-12-14.json",
    ]
    second = metrics_ref(origin)
    assert second != root
    assert git("--git-dir", str(origin), "rev-parse", f"{second}^").stdout.strip() == root

    r = run_step(tmp_path, origin, "three", one("2026-12-14", '{"n": 2}\n'))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "nothing to commit" in r.stdout
    assert metrics_ref(origin) == second


def test_a_push_race_retries_and_succeeds(tmp_path, origin):
    assert run_step(tmp_path, origin, "one", one("2026-12-07")).returncode == 0
    mark = tmp_path / "raced"
    # Before the first push, another run lands a commit on metrics-data. The push is then
    # refused as a race (fetch first / non-fast-forward) and the step must fetch, rebase, retry.
    hook = (
        "#!/bin/sh\n"
        f'[ -e "{mark}" ] && exit 0\n'
        f'touch "{mark}"\n'
        "unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_QUARANTINE_PATH\n"
        f'O="{origin}"\n'
        'old=$(git --git-dir="$O" rev-parse refs/heads/metrics-data)\n'
        'tree=$(git --git-dir="$O" rev-parse "refs/heads/metrics-data^{tree}")\n'
        "new=$(GIT_AUTHOR_NAME=x GIT_AUTHOR_EMAIL=x@example.com GIT_COMMITTER_NAME=x "
        'GIT_COMMITTER_EMAIL=x@example.com git --git-dir="$O" commit-tree "$tree" -p "$old" -m raced)\n'
        'git --git-dir="$O" update-ref refs/heads/metrics-data "$new"\n'
    )
    r = run_step(tmp_path, origin, "race", one("2026-12-14", '{"n": 2}\n'), hooks={"pre-push": hook})
    assert r.returncode == 0, r.stdout + r.stderr
    assert mark.exists()
    assert "Push lost a race on attempt 1" in r.stdout and "Pushed on attempt 2" in r.stdout
    assert "data/metrics/github-2026-12-14.json" in branch_files(origin)
    subjects = git("--git-dir", str(origin), "log", "--format=%s", "metrics-data").stdout.split("\n")
    assert "raced" in subjects and "chore: weekly traffic snapshot [skip ci]" in subjects


def test_a_non_race_push_failure_stops_at_once_without_retrying(tmp_path, origin):
    assert run_step(tmp_path, origin, "one", one("2026-12-07")).returncode == 0
    before = metrics_ref(origin)
    count = tmp_path / "pushes"
    hook = origin / "hooks" / "pre-receive"
    hook.write_text(
        "#!/bin/sh\n"
        f'echo x >> "{count}"\n'
        "echo 'GH013: Repository rule violations found' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    r = run_step(tmp_path, origin, "denied", one("2026-12-14", '{"n": 2}\n'))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "::error::push to metrics-data failed (not a race):" in r.stdout
    assert "see docs/MAINTENANCE.md" in r.stdout
    assert "lost a race" not in r.stdout
    assert count.read_text().count("x") == 1
    assert metrics_ref(origin) == before


def test_two_files_in_the_artifact_exit_1(tmp_path, origin):
    files = {**one("2026-12-07"), **one("2026-12-08")}
    r = run_step(tmp_path, origin, "two-files", files)
    assert r.returncode == 1
    assert "exactly one" in r.stdout
    assert not has_branch(origin)


def test_a_badly_named_file_exits_1(tmp_path, origin):
    r = run_step(tmp_path, origin, "badname", {"data/metrics/../../evil.json": "{}\n"})
    assert r.returncode == 1
    assert not has_branch(origin)
    r = run_step(tmp_path, origin, "badname2", {"data/metrics/github-2026-12-07.txt": "{}\n"})
    assert r.returncode == 1
    assert "not data/metrics/github-YYYY-MM-DD.json" in r.stdout
    assert not has_branch(origin)


def test_a_deletion_is_rejected(tmp_path, origin):
    assert run_step(tmp_path, origin, "one", one("2026-12-07")).returncode == 0
    before = metrics_ref(origin)
    # After the runner checks out metrics-data, an old snapshot disappears from the tree.
    hook = "#!/bin/sh\nrm -f data/metrics/github-2026-12-07.json\n"
    r = run_step(tmp_path, origin, "delete", one("2026-12-14", '{"n": 2}\n'), hooks={"post-checkout": hook})
    assert r.returncode == 1, r.stdout + r.stderr
    assert "would delete data/metrics/github-2026-12-07.json" in r.stdout
    assert metrics_ref(origin) == before


def test_changing_an_older_snapshot_is_rejected(tmp_path, origin):
    assert run_step(tmp_path, origin, "one", one("2026-12-07")).returncode == 0
    before = metrics_ref(origin)
    hook = "#!/bin/sh\nprintf '{\"n\": 99}\\n' > data/metrics/github-2026-12-07.json\n"
    r = run_step(tmp_path, origin, "modify", one("2026-12-14", '{"n": 2}\n'), hooks={"post-checkout": hook})
    assert r.returncode == 1, r.stdout + r.stderr
    assert "would touch data/metrics/github-2026-12-07.json" in r.stdout
    assert metrics_ref(origin) == before
