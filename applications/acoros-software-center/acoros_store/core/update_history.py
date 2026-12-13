# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-user discovery history. Never use these records to authorize changes."""

import hashlib
import json
import logging
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from .updates import UpdateResult

DAY = 86400
RETRY = 3600
LIMIT = 30
INTERVALS = (30, 60, 180, 360, 720, 1440, 2880, 10080, 0)
DEFAULT_INTERVAL = 1440
INTERVAL_KEY = "update_check_interval_minutes"
APT_STAMP = Path("/var/lib/apt/periodic/update-success-stamp")
ACOROS_STAMP = Path("/var/lib/apt/acoros-update-success-stamp")


def settings_path():
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "acoros/software-center/settings.json"


def check_interval():
    """Read the store preference without importing the graphical toolkit."""
    try:
        settings = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT_INTERVAL
    if isinstance(settings, dict) and settings.get("version") == 1:
        values = settings.get("values")
        minutes = values.get(INTERVAL_KEY) if isinstance(values, dict) else None
        if type(minutes) is int and minutes in INTERVALS:
            return minutes
    return DEFAULT_INTERVAL


def apt_refresh_time():
    stamps = []
    for path in (APT_STAMP, ACOROS_STAMP):
        try:
            stamps.append(int(path.stat().st_mtime))
        except OSError:
            continue
    return max(stamps, default=None)


def history_path():
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return root / "acoros" / "updates.sqlite3"


@contextmanager
def database():
    path = history_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS checks (id INTEGER PRIMARY KEY, report TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS notifications (id INTEGER PRIMARY KEY, fingerprint TEXT)")
        yield db


def record(results: tuple[UpdateResult, ...], *, refresh_error=None):
    # Keep counts and an opaque change detector, never raw command output or repository URLs.
    sources = {r.source: len({p.name for p in r.packages}) if r.error is None else None
               for r in results}
    identities = sorted((r.source, p.name, p.version) for r in results for p in r.packages)
    report = {
        "checked_at": int(time.time()),
        "apt_refreshed_at": apt_refresh_time(),
        "sources": sources,
        "complete": None not in sources.values(),
        "available": len({(p.backend_id, p.name) for r in results for p in r.packages}),
        "fingerprint": hashlib.sha256(json.dumps(identities).encode()).hexdigest(),
    }
    if refresh_error:
        report["refresh_error"] = refresh_error
    with database() as db:
        db.execute("INSERT INTO checks(report) VALUES (?)", (json.dumps(report),))
        db.execute("DELETE FROM checks WHERE id <= (SELECT MAX(id) FROM checks) - ?", (LIMIT,))
    return report


def history():
    if not history_path().exists():
        return []
    with database() as db:
        rows = db.execute("SELECT report FROM checks ORDER BY id DESC LIMIT ?", (LIMIT,))
        return [json.loads(row[0]) for row in rows]


def due(report, minutes=None):
    if minutes is None:
        minutes = check_interval()
    if not minutes:
        return False
    if not report:
        return True
    now = time.time()
    age = now - report["checked_at"]
    if report["complete"]:
        stamp = report.get("apt_refreshed_at")
        if (apt_refresh_time() or 0) > (stamp or 0):
            return True
        # A local recount must not keep postponing repository downloads.
        if stamp and 0 <= stamp <= now and age >= 0:
            age = max(age, now - stamp)
    interval = minutes * 60
    return age < 0 or age >= (interval if report["complete"] else min(RETRY, interval))


def fresh_apt(report):
    stamp = report.get("apt_refreshed_at")
    return bool(stamp and 0 <= time.time() - stamp < DAY)


def claim_notification(report):
    if not report["complete"] or due(report, min(check_interval() or DEFAULT_INTERVAL, DEFAULT_INTERVAL)):
        return False
    if not report["available"] and not fresh_apt(report):
        return False
    with database() as db:
        cursor = db.execute(
            "INSERT INTO notifications VALUES (1, ?) ON CONFLICT(id) DO UPDATE "
            "SET fingerprint=excluded.fingerprint WHERE fingerprint != excluded.fingerprint",
            (report["fingerprint"],),
        )
        return cursor.rowcount == 1


def retry_notification(report):
    """Release only this claim if the desktop was not ready at login."""
    with database() as db:
        db.execute("DELETE FROM notifications WHERE fingerprint = ?", (report["fingerprint"],))


def remember(results):
    try:
        record(results)
    except (OSError, sqlite3.Error):
        logging.exception("Could not save update history")
