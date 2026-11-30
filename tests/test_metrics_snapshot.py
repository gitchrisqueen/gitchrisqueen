"""Offline tests for scripts/metrics_snapshot.py. No token, no network."""
from __future__ import annotations

import datetime as dt
import importlib.util
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("metrics_snapshot", ROOT / "scripts" / "metrics_snapshot.py")
ms = importlib.util.module_from_spec(spec)
sys.modules["metrics_snapshot"] = ms
spec.loader.exec_module(ms)

FAKE = "fake-" + "token-for-tests"
DAY = dt.date(2026, 11, 30)


def fake_fetch(calls):
    def fetch(url, token):
        calls.append((url, token))
        return {"url": url}
    return fetch


def test_fetches_four_endpoints_per_repo_with_token():
    calls = []
    snap = ms.build_snapshot(["a/b"], FAKE, DAY, fake_fetch(calls))
    urls = [u for u, _ in calls]
    assert urls == [
        "https://api.github.com/repos/a/b/traffic/views",
        "https://api.github.com/repos/a/b/traffic/clones",
        "https://api.github.com/repos/a/b/traffic/popular/referrers",
        "https://api.github.com/repos/a/b/traffic/popular/paths",
    ]
    assert {t for _, t in calls} == {FAKE}
    assert set(snap["repos"]["a/b"]) == {"views", "clones", "referrers", "paths"}
    assert snap["date"] == "2026-11-30"


def test_main_writes_dated_file_and_never_stores_token(tmp_path, capsys):
    rc = ms.main(["--out-dir", str(tmp_path)], env={"METRICS_PAT": FAKE}, fetch=fake_fetch([]), today=DAY)
    assert rc == 0
    out = tmp_path / "github-2026-11-30.json"
    data = json.loads(out.read_text(encoding="utf-8"))
    assert list(data["repos"]) == ["gitchrisqueen/gitchrisqueen"]
    assert FAKE not in out.read_text(encoding="utf-8")
    assert FAKE not in capsys.readouterr().out


def test_repeatable_repo_flag(tmp_path):
    rc = ms.main(["--repo", "a/b", "--repo", "c/d", "--out-dir", str(tmp_path)],
                 env={"METRICS_PAT": FAKE}, fetch=fake_fetch([]), today=DAY)
    assert rc == 0
    data = json.loads((tmp_path / "github-2026-11-30.json").read_text(encoding="utf-8"))
    assert list(data["repos"]) == ["a/b", "c/d"]


@pytest.mark.parametrize("env", [{}, {"METRICS_PAT": ""}, {"METRICS_PAT": "   "}])
def test_missing_token_exits_2_and_writes_nothing(tmp_path, env):
    def boom(url, token):
        raise AssertionError("must not fetch without a token")
    assert ms.main(["--out-dir", str(tmp_path)], env=env, fetch=boom, today=DAY) == 2
    assert list(tmp_path.iterdir()) == []


def test_api_failure_exits_1_without_leaking_token_or_writing(tmp_path, capsys):
    def fail(url, token):
        raise ms.SnapshotError("HTTP 403 for " + url)
    rc = ms.main(["--out-dir", str(tmp_path)], env={"METRICS_PAT": FAKE}, fetch=fail, today=DAY)
    assert rc == 1
    assert FAKE not in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("bad", ["nodash", "a/", "/b", "a/b/c"])
def test_bad_repo_name_rejected(bad):
    with pytest.raises(ms.SnapshotError):
        ms.snapshot_repo(bad, FAKE, fake_fetch([]))


def test_fetch_json_sends_bearer_header_and_parses(monkeypatch):
    seen = {}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"count": 3}'

    def fake_urlopen(req, timeout):
        seen["auth"] = req.get_header("Authorization")
        seen["timeout"] = timeout
        return Resp()

    monkeypatch.setattr(ms.urllib.request, "urlopen", fake_urlopen)
    assert ms.fetch_json("https://api.github.com/x", FAKE) == {"count": 3}
    assert seen["auth"] == f"Bearer {FAKE}"
    assert seen["timeout"] == ms.TIMEOUT


def test_fetch_json_http_error_hides_token(monkeypatch):
    def fake_urlopen(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b""))

    monkeypatch.setattr(ms.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ms.SnapshotError) as exc:
        ms.fetch_json("https://api.github.com/x", FAKE)
    assert "403" in str(exc.value) and FAKE not in str(exc.value)
