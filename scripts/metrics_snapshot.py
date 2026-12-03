#!/usr/bin/env python3
"""Snapshot GitHub repository traffic into data/metrics/github-YYYY-MM-DD.json.

The traffic API only keeps the last 14 days, so a weekly run stores each
window before it ages out. For each repository the snapshot holds views,
clones, popular referrers and popular paths, exactly as the API reports them.

The token comes from the METRICS_PAT environment variable (a token that can
read traffic on the listed repositories). It is never printed, written to the
snapshot, or accepted on the command line. Standard library only.

Exit codes: 0 written, 1 a request or write failed, 2 usage error or no token.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
TOKEN_ENV = "METRICS_PAT"
DEFAULT_REPOS = ("gitchrisqueen/gitchrisqueen",)
ENDPOINTS = {
    "views": "traffic/views",
    "clones": "traffic/clones",
    "referrers": "traffic/popular/referrers",
    "paths": "traffic/popular/paths",
}
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "metrics"
TIMEOUT = 20


class SnapshotError(Exception):
    """A request or validation failure. The message never contains the token."""


def fetch_json(url: str, token: str):
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "metrics-snapshot",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SnapshotError(f"HTTP {exc.code} for {url}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise SnapshotError(f"{type(exc).__name__} for {url}") from None


def snapshot_repo(repo: str, token: str, fetch=fetch_json) -> dict:
    owner, _, name = repo.partition("/")
    if not owner or not name or "/" in name:
        raise SnapshotError(f"bad repo name: {repo!r}")
    return {key: fetch(f"{API}/repos/{repo}/{path}", token) for key, path in ENDPOINTS.items()}


def build_snapshot(repos, token: str, today: dt.date, fetch=fetch_json) -> dict:
    return {
        "date": today.isoformat(),
        "window_days": 14,
        "repos": {repo: snapshot_repo(repo, token, fetch) for repo in repos},
    }


def write_snapshot(snapshot: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"github-{snapshot['date']}.json"
    path.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def main(argv=None, env=None, fetch=fetch_json, today=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", action="append", help="owner/name; repeatable (default: the profile repo)")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    env = os.environ if env is None else env
    token = env.get(TOKEN_ENV, "").strip()
    if not token:
        print(f"{TOKEN_ENV} is not set", file=sys.stderr)
        return 2
    today = today or dt.datetime.now(dt.timezone.utc).date()
    try:
        snap = build_snapshot(args.repo or DEFAULT_REPOS, token, today, fetch)
        path = write_snapshot(snap, args.out_dir)
    except (SnapshotError, OSError) as exc:
        print(f"snapshot failed: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
