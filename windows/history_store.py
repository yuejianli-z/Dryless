"""Incremental, local minute history with opt-in expiry of saved records."""
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from contextlib import closing, contextmanager
import csv
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
from uuid import uuid4

import config
from live_metrics import MIN_VALID_SECONDS, normalized_exposure
from stats_data import normalize_history

_LOCK = threading.RLock()
_executor = None
_draining = None
_saving = config.SAVE_HISTORY
_not_before = 0.0
_export_lock = threading.Lock()
_exports_invalidated = threading.Event()
_maintenance = None
_SCHEMA = """
CREATE TABLE IF NOT EXISTS minutes (
    day TEXT NOT NULL,
    clock TEXT NOT NULL,
    bucket_start TEXT,
    session TEXT,
    minute,
    blinks INTEGER CHECK(blinks >= 0),
    valid_seconds REAL CHECK(valid_seconds BETWEEN 0 AND 60),
    legacy_index INTEGER,
    UNIQUE(session, minute)
);
CREATE INDEX IF NOT EXISTS by_day ON minutes(day, clock, blinks, valid_seconds);
CREATE TABLE IF NOT EXISTS migration (id INTEGER PRIMARY KEY CHECK(id=1), skipped INTEGER);
PRAGMA user_version=1;
"""
_INSERT = """INSERT INTO minutes(day, clock, bucket_start, session, minute, blinks, valid_seconds, legacy_index)
             VALUES(?, ?, ?, ?, ?, ?, ?, ?)"""


def _import_legacy(db, source):
    """Original file + immutable backup, then one verified import transaction."""
    if not source.exists() or db.execute("SELECT 1 FROM migration").fetchone():
        return
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    backup = source.with_name(f"blink_data.{digest[:16]}.json.bak")
    try:
        with backup.open("xb") as output:
            output.write(raw)
    except FileExistsError:
        pass
    if backup.read_bytes() != raw:
        raise OSError("History backup verification failed")
    days, skipped = normalize_history(json.loads(raw.decode("utf-8-sig")))
    del raw
    count = sum(map(len, days.values()))
    total = sum(row["blinks"] or 0 for rows in days.values() for row in rows)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM migration").fetchone():
            return
        db.executemany(_INSERT, (
            (day.isoformat(), row["time"], None, None, row["minute"], row["blinks"],
             row.get("valid_seconds"), row["record_index"])
            for day, rows in days.items() for row in rows))
        actual = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(blinks), 0) FROM minutes WHERE session IS NULL"
        ).fetchone()
        if actual != (count, total):
            raise ValueError("Legacy totals did not match")
        db.execute("INSERT INTO migration VALUES(1, ?)", (skipped,))


@contextmanager
def _connect(*, read_only=False, migrate=True):
    directory = Path(config.DATA_DIR)
    database = directory / "blink_data.sqlite3"
    if read_only:
        # The screen already loaded a summary. Never initialize or migrate
        # a database on the separate CSV reader.
        db = sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)
    else:
        directory.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(database, timeout=5)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0 and not read_only:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
        elif version != 1:
            raise ValueError("Unknown history schema")
        if read_only:
            yield db, False
            return
        db.execute("PRAGMA synchronous=FULL")
        import_error = False
        if migrate:
            try:
                _import_legacy(db, directory / "blink_data.json")
            except (OSError, ValueError, TypeError, OverflowError, sqlite3.Error):
                # Keep new observations usable even if the old JSON is corrupt.
                # No migration marker is written on failure, allowing a repair.
                import_error = True
        yield db, import_error
    finally:
        db.close()


def _cutoff(days):
    # Today counts as the first of N local calendar dates, even on a DST change.
    if days in (30, 90):
        return (date.today() - timedelta(days=days - 1)).isoformat()
    return None


def _remove_legacy(directory, *, clear=False):
    # Only touch this profile. config.py uses the marker to prevent re-seeding
    # from a separate, older installation after a restart.
    marker = directory / ".legacy-imported"
    if not marker.exists():
        marker.touch()
    source = directory / "blink_data.json"
    if not clear and source.exists():
        # The original may have been replaced since a previous migration.
        raw = source.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()[:16]
        backup = directory / f"blink_data.{digest}.json.bak"
        if not backup.exists() or backup.read_bytes() != raw:
            raise ValueError("Unverified legacy history; original files kept")
    source.unlink(missing_ok=True)
    (directory / "blink_data.json.importing").unlink(missing_ok=True)
    for path in directory.glob("blink_data.*.json.bak"):
        if re.fullmatch(r"blink_data\.[0-9a-f]{16}\.json\.bak", path.name):
            path.unlink()


def _prune(db, cutoff):
    if cutoff is None:
        return 0
    db.execute("PRAGMA secure_delete=ON")
    with db:
        return db.execute("DELETE FROM minutes WHERE day < ?", (cutoff,)).rowcount


def _maintain(days, clear):
    directory = Path(config.DATA_DIR)
    database = directory / "blink_data.sqlite3"
    if clear:
        # Do not import (or back up) data the user just asked to erase.
        removed = 0
        if database.exists():
            with _connect(migrate=False) as (db, _), db:
                db.execute("PRAGMA secure_delete=ON")
                removed = db.execute("DELETE FROM minutes").rowcount
                db.execute("INSERT OR REPLACE INTO migration VALUES (1, 0)")
        directory.mkdir(parents=True, exist_ok=True)
        _remove_legacy(directory, clear=True)
        return removed
    cutoff = _cutoff(days)
    if not cutoff or not directory.exists():
        return 0
    if not database.exists() and not (directory / "blink_data.json").exists():
        return 0
    with _connect() as (db, import_error):
        removed = _prune(db, cutoff)
        if import_error:
            raise ValueError("Could not import legacy history; original files kept")
        # Successful migration has a verified copy of all valid, unexpired
        # records. Keeping the old snapshots would defeat the retention limit.
        imported = db.execute("SELECT skipped FROM migration WHERE id=1").fetchone()
        if imported:
            if imported[0]:
                raise ValueError("Legacy records were skipped. Original files kept.")
            _remove_legacy(directory)
        return removed


def _apply_policy(clear):
    global _saving, _not_before, _exports_invalidated, _maintenance
    with _export_lock, _LOCK:
        _exports_invalidated.set()
        _exports_invalidated = threading.Event()
        if clear or _saving != config.SAVE_HISTORY:
            # Also drop the first in-progress minute after re-enabling saving.
            # Its live counters can include observations made while disabled.
            _not_before = time.monotonic()
        _saving = config.SAVE_HISTORY
        _maintenance = _submit(_maintain, config.HISTORY_RETENTION_DAYS, clear)
        return _maintenance


def apply_policy_async():
    """Call on startup and after a settings change. The future reports cleanup errors."""
    return _apply_policy(False)


def history_cutoff():
    """The same monotonic boundary that invalidates writes on an explicit clear."""
    with _LOCK:
        return _not_before


def clear_history_async():
    """Invalidate open exports and partial minutes, then drain and clear on the writer."""
    return _apply_policy(True)


def _write(blinks, minute, bucket_start, valid_seconds, session_id, boundary):
    if type(blinks) is not int or blinks < 0 or type(minute) is not int or minute < 0:
        raise ValueError("Invalid minute")
    if type(valid_seconds) not in (float, int) or not 0 <= valid_seconds <= 60:
        raise ValueError("Invalid tracking time")
    if not isinstance(bucket_start, datetime):
        raise ValueError("Expected local bucket start")
    valid_seconds = normalized_exposure(valid_seconds)
    cutoff = _cutoff(config.HISTORY_RETENTION_DAYS)
    if cutoff and bucket_start.date().isoformat() < cutoff:
        return False
    with _connect() as (db, _), db:
        _prune(db, cutoff)
        db.execute(_INSERT + " ON CONFLICT(session, minute) DO NOTHING", (
            bucket_start.date().isoformat(), bucket_start.strftime("%H:%M"),
            bucket_start.isoformat(), session_id or uuid4().hex, minute,
            blinks if valid_seconds >= MIN_VALID_SECONDS else None, valid_seconds, None))
        # A busy SQLite writer may have delayed the insert across a toggle.
        if boundary != _not_before or not config.SAVE_HISTORY:
            db.rollback()
            return False
    return True


def _save(args, on_commit, on_error, boundary):
    try:
        if boundary != _not_before or not config.SAVE_HISTORY or not _write(*args, boundary):
            return
    except (OSError, ValueError, TypeError, OverflowError, sqlite3.Error) as exc:
        if on_error:
            on_error(str(exc))
        else:
            raise
    else:
        if on_commit and boundary == _not_before:
            on_commit()


def _submit(fn, *args):
    global _executor
    with _LOCK:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="DrylessHistory")
            if _draining is not None and not _draining.done():
                # A settings change can arrive while a retiring capture worker
                # drains its queue. New work must still run after those jobs.
                _executor.submit(_draining.result)
        return _executor.submit(fn, *args)


def append_minute_async(blinks, minute, bucket_start, valid_seconds, on_commit=None,
                        on_error=None, *, session_id=None, bucket_monotonic=None):
    """Never access disk on the camera thread. Callbacks run on the single writer."""
    with _LOCK:
        if (not config.SAVE_HISTORY or
                (bucket_monotonic is not None and bucket_monotonic < _not_before)):
            skipped = Future()
            skipped.set_result(None)
            return skipped
        return _submit(_save, (blinks, minute, bucket_start, valid_seconds, session_id),
                       on_commit, on_error, _not_before)


def summary_async(start, end, all_days):
    """Queue reads with writes, keeping first-use migration off the GUI thread."""
    return _submit(read_summary, start, end, all_days)


def shutdown():
    """Called after capture stops. A subsequent camera session starts a fresh writer."""
    global _executor, _draining
    with _LOCK:
        executor, _executor = _executor, None
        if executor:
            _draining = executor.submit(lambda: None)
    if executor:
        executor.shutdown(wait=True)


def read_summary(start, end, all_days=False):
    """Compact summaries only. Single-day selection retains hour-level detail."""
    days = {}
    directory = Path(config.DATA_DIR)
    if (not config.SAVE_HISTORY and not (directory / "blink_data.sqlite3").exists()
            and not (directory / "blink_data.json").exists()):
        return {}, None, 0, False
    with _connect() as (db, import_error):
        _prune(db, _cutoff(config.HISTORY_RETENTION_DAYS))
        first = db.execute("SELECT MIN(day) FROM minutes").fetchone()[0]
        earliest = date.fromisoformat(first) if first else None
        migration = db.execute("SELECT skipped FROM migration").fetchone()
        if all_days and earliest and earliest <= end:
            start = earliest
        # Legacy rows have UNKNOWN valid_seconds and keep their old reporting unit
        # of one saved minute. No invented exposure is persisted or exported.
        hour = ("CASE WHEN clock GLOB '[01][0-9]:[0-5][0-9]' OR clock GLOB '2[0-3]:[0-5][0-9]'"
                " THEN substr(clock,1,2)||':00' ELSE '' END" if start == end else "''")
        # Distinguish both occurrences of a repeated local hour without changing
        # old rows, CSV columns or the covering-index query for longer ranges.
        offset = ("CASE WHEN substr(bucket_start,-6,1) IN ('+','-') THEN substr(bucket_start,-6) END"
                  if start == end else "NULL")
        sql = f"""
            SELECT day, {hour} AS hh, {offset} AS utc_offset, SUM(blinks),
                   SUM(CASE WHEN blinks IS NULL THEN 0 ELSE COALESCE(valid_seconds,60) END),
                   COUNT(*), COUNT(*)-COUNT(blinks), COUNT(*)-COUNT(valid_seconds)
            FROM minutes WHERE day BETWEEN ? AND ?
            GROUP BY {'day, hh, utc_offset' if start == end else 'day'} ORDER BY day
        """
        for day, clock, utc_offset, blinks, seconds, count, missing, legacy in db.execute(
                sql, (start.isoformat(), end.isoformat())):
            days.setdefault(date.fromisoformat(day), []).append({
                "time": clock, "utc_offset": utc_offset, "blinks": blinks, "minutes": seconds / 60,
                "records": count, "missing": missing, "legacy": legacy,
            })
        return days, earliest, migration[0] if migration else 0, import_error


CSV_FIELDS = ("date", "record_index", "minute", "time", "blinks",
              "valid_seconds", "missing_reason", "bucket_start")


def _csv_cell(value):
    # Metadata from an old JSON file must not be executed as spreadsheet formulas.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_rows(start, end, *, read_only=False):
    """Yield raw minutes for just the requested date range, including explicit gaps."""
    current = None
    cutoff = _cutoff(config.HISTORY_RETENTION_DAYS)
    first = max(start.isoformat(), cutoff) if cutoff else start.isoformat()
    with _connect(read_only=read_only) as (db, _):
        for day, legacy_index, minute, clock, blinks, seconds, stamp in db.execute(
            """SELECT day,legacy_index,minute,clock,blinks,valid_seconds,bucket_start
               FROM minutes WHERE day BETWEEN ? AND ? ORDER BY day,rowid""",
            (first, end.isoformat())):
            if day != current:
                current, index = day, 0
            index = legacy_index or index + 1
            reason = "insufficient_tracking" if blinks is None else ""
            yield (day, index, _csv_cell(minute), _csv_cell(clock), blinks, seconds, reason, stamp)


def _export_csv(start, end, target, cancelled, invalidated, maintenance):
    """Stream one WAL snapshot to a sibling file and publish only a complete CSV."""
    if maintenance is not None:
        maintenance.result()
    if invalidated.is_set() or cancelled.is_set():
        raise CancelledError()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8-sig", newline="", dir=Path(target).parent,
                prefix=".dryless-export-", suffix=".tmp", delete=False) as output:
            temporary = output.name
            writer = csv.writer(output)
            writer.writerow(CSV_FIELDS)
            count = 0
            with closing(export_rows(start, end, read_only=True)) as rows:
                for row in rows:
                    if cancelled.is_set() or invalidated.is_set():
                        raise CancelledError()
                    writer.writerow(row)
                    count += 1
        with _export_lock:
            if cancelled.is_set() or invalidated.is_set():
                raise CancelledError()
            os.replace(temporary, target)
        temporary = None
        return count
    finally:
        if temporary is not None:
            try:
                os.remove(temporary)
            except OSError:
                pass


def export_csv_async(start, end, target, cancelled):
    """Keep slow file I/O independent of camera writes and summary requests."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="DrylessExport")
    try:
        with _LOCK:
            pending = _maintenance if _maintenance and not _maintenance.done() else None
            return executor.submit(_export_csv, start, end, target, cancelled, _exports_invalidated, pending)
    finally:
        # One job per worker. It retires as soon as the file has been closed,
        # regardless of camera stops (shutdown) or the lifetime of the page.
        executor.shutdown(wait=False)
