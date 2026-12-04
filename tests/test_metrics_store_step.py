"""Run the metrics workflow's "store the snapshot" step against a local bare repository.

The step's shell text is read out of .github/workflows/metrics.yml and run with
bash, so this tests the code that ships, not a copy. The bare repository stands
in for origin. Nothing touches the network.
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
    for step in wf["jobs"]["snapshot"]["steps"]:
        if step.get("name") == STEP_NAME:
            return step["run"]
    raise AssertionError(f"step not found: {STEP_NAME}")


def git(*args, cwd=None, check=True):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=check, capture_output=True, text=True)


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
    return bare


def run_step(tmp_path, origin, name, date, body):
    """One fresh runner: a new clone of main, a new snapshot file, a new temp dir."""
    clone = tmp_path / f"runner-{name}"
    runner_temp = tmp_path / f"temp-{name}"
    runner_temp.mkdir()
    git("clone", "--quiet", str(origin), str(clone))
    snap_dir = clone / "data" / "metrics"
    snap_dir.mkdir(parents=True)
    (snap_dir / f"github-{date}.json").write_text(body, encoding="utf-8")
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "RUNNER_TEMP": str(runner_temp),
    }
    return subprocess.run(["bash", "-c", step_script()], cwd=clone, env=env, capture_output=True, text=True)


def branch_files(origin):
    out = git("--git-dir", str(origin), "ls-tree", "-r", "--name-only", "metrics-data").stdout
    return sorted(out.split())


def head(origin, ref):
    return git("--git-dir", str(origin), "rev-parse", ref).stdout.strip()


def test_orphan_create_append_unchanged_and_race(tmp_path, origin):
    main_before = head(origin, "refs/heads/main")

    # 1. No metrics-data branch yet: it is created as an orphan with the README and one file.
    r = run_step(tmp_path, origin, "one", "2026-12-07", '{"n": 1}\n')
    assert r.returncode == 0, r.stdout + r.stderr
    assert "creating it as an orphan branch" in r.stdout
    assert branch_files(origin) == ["README.md", "data/metrics/github-2026-12-07.json"]
    root = head(origin, "refs/heads/metrics-data")
    assert git("--git-dir", str(origin), "rev-list", "--max-parents=0", "metrics-data").stdout.strip() == root

    # 2. A later run with a new file appends one commit and keeps the old file.
    r = run_step(tmp_path, origin, "two", "2026-12-14", '{"n": 2}\n')
    assert r.returncode == 0, r.stdout + r.stderr
    assert branch_files(origin) == [
        "README.md",
        "data/metrics/github-2026-12-07.json",
        "data/metrics/github-2026-12-14.json",
    ]
    second = head(origin, "refs/heads/metrics-data")
    assert second != root

    # 3. The same file with the same content pushes nothing.
    r = run_step(tmp_path, origin, "three", "2026-12-14", '{"n": 2}\n')
    assert r.returncode == 0, r.stdout + r.stderr
    assert "nothing to commit" in r.stdout
    assert head(origin, "refs/heads/metrics-data") == second

    # 4. A push race: the first push is rejected after another commit lands. The step
    # fetches, rebases and pushes again, and the other commit is kept.
    hook = origin / "hooks" / "pre-receive"
    hook.write_text(
        "#!/bin/sh\n"
        "[ -e raced ] && exit 0\n"
        "touch raced\n"
        "unset GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_QUARANTINE_PATH\n"
        "old=$(git rev-parse refs/heads/metrics-data)\n"
        "tree=$(git rev-parse refs/heads/metrics-data^{tree})\n"
        "new=$(GIT_AUTHOR_NAME=x GIT_AUTHOR_EMAIL=x@example.com GIT_COMMITTER_NAME=x "
        "GIT_COMMITTER_EMAIL=x@example.com git commit-tree \"$tree\" -p \"$old\" -m raced)\n"
        "git update-ref refs/heads/metrics-data \"$new\"\n"
        "exit 1\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    r = run_step(tmp_path, origin, "four", "2026-12-21", '{"n": 3}\n')
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Push failed on attempt 1" in r.stdout and "Pushed on attempt 2" in r.stdout
    assert "data/metrics/github-2026-12-21.json" in branch_files(origin)
    subjects = git("--git-dir", str(origin), "log", "--format=%s", "metrics-data").stdout.split("\n")
    assert "raced" in subjects

    # Nothing above touched main.
    assert head(origin, "refs/heads/main") == main_before


def test_step_refuses_a_stray_file(tmp_path, origin):
    """The snapshot step must leave exactly one dated file; anything else stops the job."""
    clone = tmp_path / "runner"
    git("clone", "--quiet", str(origin), str(clone))
    snap_dir = clone / "data" / "metrics"
    snap_dir.mkdir(parents=True)
    (snap_dir / "github-2026-12-07.json").write_text("{}\n", encoding="utf-8")
    (snap_dir / "github-2026-12-08.json").write_text("{}\n", encoding="utf-8")
    runner_temp = tmp_path / "temp"
    runner_temp.mkdir()
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "RUNNER_TEMP": str(runner_temp),
    }
    r = subprocess.run(["bash", "-c", step_script()], cwd=clone, env=env, capture_output=True, text=True)
    assert r.returncode == 1
    assert "exactly one" in r.stdout
    heads = git("--git-dir", str(origin), "for-each-ref", "refs/heads", "--format=%(refname)").stdout.split()
    assert heads == ["refs/heads/main"]
