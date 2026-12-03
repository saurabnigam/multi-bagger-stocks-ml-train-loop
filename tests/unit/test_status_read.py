"""`quant status` must not raise false alarms (full check of 2026-11-24).

1. ``blocked_reason`` showed the newest blocked/refused/failed run even after a later run of the same kind and
   date had finished ok (real data: run 21 blocked on 11 Nov, run 26 ok on 14 Nov, list published).
2. ``source_archive_availability`` resolved a relative ``captures.archive_path`` against the current directory,
   so one archive was reported missing when the CLI started from the runtime checkout with the data elsewhere.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import quant.status
from quant.config import load as load_config
from quant.db.core import apply_schema, connect

REPO = Path(__file__).resolve().parents[2]
GATES = "GATE_FAILURE: Phase 'pre' blocking gates failed: ['G3', 'G4']"
REL_ARCHIVE = "data/archive/captures/yahoo/cap_yah_relative.json"


def _world(root: Path):
    """A data root laid out like the real one: quant.db, data/, data/archive/, knowledge/, ui/."""
    (root / "data" / "archive").mkdir(parents=True)
    db = root / "quant.db"
    conn = connect(db)
    apply_schema(conn, kind="state")
    conn.close()
    cfg = load_config().with_paths(db=db, prices_db=root / "data" / "prices_daily.sqlite", data_dir=root / "data",
                                   archive_dir=root / "data" / "archive", knowledge_dir=root / "knowledge",
                                   ui_dir=root / "ui")
    return cfg, db


def _run(conn, run_id, as_of, kind, attempt, status, *, track="live", notes=None):
    conn.execute(
        "INSERT INTO runs (run_id, as_of, kind, track, attempt, started_at, finished_at, status, git_sha, "
        "code_sha256, config_sha256, registry_sha256, notes_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'g', 'c', 'cfg', 'r', ?)",
        (run_id, as_of, kind, track, attempt, f"2026-11-{run_id:02d}T10:00:00.000000Z",
         None if status == "running" else f"2026-11-{run_id:02d}T10:05:00.000000Z", status,
         json.dumps(notes) if notes is not None else None))


def _status(cfg, db, runs=()):
    conn = connect(db)
    with conn:
        for r in runs:
            _run(conn, *r[:5], **(r[5] if len(r) > 5 else {}))
    conn.close()
    conn = connect(db, readonly=True)
    try:
        return quant.status.read(conn, cfg)
    finally:
        conn.close()


# ----------------------------------------------------------------------------- 1. blocked reason

def test_blocked_reason_is_null_when_a_later_run_of_the_same_kind_and_date_finished_ok(tmp_path):
    cfg, db = _world(tmp_path / "w")
    st = _status(cfg, db, [
        (1, "2026-10-30", "monthly", 1, "blocked", {"notes": {"blocked": GATES}}),
        (2, "2026-10-30", "monthly", 2, "ok"),
    ])
    assert st["blocked_reason"] is None


def test_blocked_reason_is_null_for_the_run_history_of_the_real_data_on_2026_11_24(tmp_path):
    """Runs 19 to 28 of the real database: two blocked monthly attempts, then the third one publishes."""
    cfg, db = _world(tmp_path / "w")
    st = _status(cfg, db, [
        (19, "2026-10-30", "monthly", 1, "blocked", {"notes": {"blocked": GATES, "suspected_actions_new": 1}}),
        (20, "2026-10-30", "maintenance", 1, "ok"),
        (21, "2026-10-30", "monthly", 2, "blocked", {"notes": {"blocked": GATES, "suspected_actions_new": 0}}),
        (22, "2026-10-30", "maintenance", 2, "ok"),
        (23, "2026-11-11", "capture", 1, "ok"),
        (24, "2026-11-11", "capture", 2, "ok"),
        (25, "2026-11-14", "decide", 1, "ok"),
        (26, "2026-10-30", "monthly", 3, "ok", {"notes": {"late_price_admission": "scored late"}}),
        (27, "2026-10-30", "maintenance", 3, "ok"),
        (28, "2026-11-14", "decide", 2, "ok"),
    ])
    assert st["blocked_reason"] is None


def test_blocked_reason_is_kept_when_the_failed_run_is_the_latest_for_its_kind_and_date(tmp_path):
    cfg, db = _world(tmp_path / "w")
    st = _status(cfg, db, [
        (1, "2026-09-30", "monthly", 1, "ok"),
        (2, "2026-10-30", "monthly", 1, "ok", {"track": "shadow"}),
        (3, "2026-10-30", "monthly", 1, "blocked", {"notes": {"blocked": GATES}}),
    ])
    assert st["blocked_reason"] == f"BLOCKED: {GATES}"


@pytest.mark.parametrize("later", [
    (2, "2026-10-30", "maintenance", 1, "ok"),                        # another kind of run
    (2, "2026-11-30", "monthly", 1, "ok"),                            # the same kind, another date
    (2, "2026-10-30", "monthly", 1, "ok", {"track": "shadow"}),       # the same kind and date, another track
    (2, "2026-10-30", "monthly", 2, "running"),                       # a retry that has not finished
    (2, "2026-10-30", "monthly", 2, "partial"),                       # a retry that did not finish ok
], ids=["other-kind", "other-date", "other-track", "retry-running", "retry-partial"])
def test_blocked_reason_is_kept_until_the_same_kind_date_and_track_finishes_ok(tmp_path, later):
    cfg, db = _world(tmp_path / "w")
    st = _status(cfg, db, [(1, "2026-10-30", "monthly", 1, "failed", {"notes": {"error": "boom"}}), later])
    assert st["blocked_reason"] == "FAILED: boom"


def test_blocked_reason_is_kept_when_the_ok_run_came_before_the_failure(tmp_path):
    cfg, db = _world(tmp_path / "w")
    st = _status(cfg, db, [
        (1, "2026-10-30", "maintenance", 1, "ok"),
        (2, "2026-10-30", "maintenance", 2, "failed", {"notes": {"error": "immutable cohorts"}}),
    ])
    assert st["blocked_reason"] == "FAILED: immutable cohorts"


# ----------------------------------------------------------------------------- 2. archive availability

def _capture(db: Path, capture_id: str, archive_path: str) -> None:
    conn = connect(db)
    with conn:
        _run(conn, 1, "2026-09-11", "capture", 1, "ok")
        conn.execute("INSERT INTO captures (capture_id, captured_at, kind, archive_path, sha256, source_version, run_id) "
                     "VALUES (?, '2026-09-11T10:00:00.000000Z', 'yahoo_bundle', ?, ?, 'test', 1)",
                     (capture_id, archive_path, "0" * 64))
    conn.close()


def _stored_path(db: Path, capture_id: str) -> str:
    conn = connect(db, readonly=True)
    try:
        return conn.execute("SELECT archive_path FROM captures WHERE capture_id = ?", (capture_id,)).fetchone()[0]
    finally:
        conn.close()


def test_a_relative_archive_path_is_resolved_against_the_data_root_not_the_current_directory(tmp_path, monkeypatch):
    cfg, db = _world(tmp_path / "w")
    archive = tmp_path / "w" / REL_ARCHIVE
    archive.parent.mkdir(parents=True)
    archive.write_text("[]")
    _capture(db, "cap_yah_relative", REL_ARCHIVE)
    elsewhere = tmp_path / "runtime_checkout"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)                    # the CLI starts from the code checkout, the data is elsewhere

    st = _status(cfg, db)

    assert st["source_archive_availability"] == {"total": 1, "available": 1, "missing": []}
    assert _stored_path(db, "cap_yah_relative") == REL_ARCHIVE                       # the stored row is not rewritten
    assert st["last_capture"]["yahoo_bundle"]["archive_path"] == REL_ARCHIVE


def test_a_relative_archive_path_that_is_absent_under_the_data_root_is_missing_whatever_the_current_directory(
        tmp_path, monkeypatch):
    cfg, db = _world(tmp_path / "w")
    _capture(db, "cap_yah_relative", REL_ARCHIVE)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / REL_ARCHIVE).parent.mkdir(parents=True)
    (elsewhere / REL_ARCHIVE).write_text("[]")      # a file of the same name under the current directory does not count
    monkeypatch.chdir(elsewhere)

    st = _status(cfg, db)

    assert st["source_archive_availability"] == {"total": 1, "available": 0, "missing": [REL_ARCHIVE]}


def test_an_absolute_archive_path_is_used_as_it_is(tmp_path):
    cfg, db = _world(tmp_path / "w")
    outside = tmp_path / "other_disk" / "cap.json"
    outside.parent.mkdir()
    outside.write_text("[]")
    _capture(db, "cap_abs", str(outside))
    assert _status(cfg, db)["source_archive_availability"] == {"total": 1, "available": 1, "missing": []}


def test_q_sh_status_started_from_the_code_checkout_finds_a_relative_archive_under_the_data_root(tmp_path):
    """The real case: scripts/q.sh changes into the code checkout; MBQ_DATA_ROOT names the data."""
    root = tmp_path / "data root"
    _, db = _world(root)
    archive = root / REL_ARCHIVE
    archive.parent.mkdir(parents=True)
    archive.write_text("[]")
    _capture(db, "cap_yah_relative", REL_ARCHIVE)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MBQ_", "QUANT_"))}
    env.update(MBQ_DATA_ROOT=str(root), QUANT_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1")

    r = subprocess.run(["bash", str(REPO / "scripts" / "q.sh"), "status"], env=env, capture_output=True, text=True,
                       timeout=120, cwd=str(tmp_path))

    assert r.returncode == 0, r.stdout + r.stderr
    st = json.loads(r.stdout)
    assert st["source_archive_availability"] == {"total": 1, "available": 1, "missing": []}
