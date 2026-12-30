"""Scheduled, verified backups of the local database.

Until this ran, a backup was written only before a migration, so a database
that went weeks without a schema change had no copy newer than that.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from win_engine.core.config import Settings
from win_engine.feedback.history_store import HistoryStore, preparation_lock
from win_engine.feedback.migrations import MigrationError, latest_backup_time, online_backup

logger = logging.getLogger(__name__)

# A backup that is due at start-up waits this long, so it does not compete with
# the start-up migration check and the first requests.
_STARTUP_DELAY_SECONDS = 120.0
# The loop looks at the wall clock at least this often. A computer that slept
# through the due time then backs up soon after it wakes, instead of only when
# a monotonic wait that did not count the sleep runs out.
_MAX_WAIT_SECONDS = 900.0


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def _safe_reason(exc: BaseException) -> str:
    """A failure as it may be logged: these come from the file system and SQLite, which never see a credential."""
    if isinstance(exc, (MigrationError, OSError, sqlite3.Error)):
        return f"{type(exc).__name__}: {exc}"
    return type(exc).__name__


class BackupScheduler:
    """Single-process backup loop; off when backup_interval_hours is 0."""

    def __init__(self, settings: Settings, *, startup_delay_seconds: float = _STARTUP_DELAY_SECONDS) -> None:
        self.settings = settings
        self._interval = float(settings.backup_interval_hours) * 3600
        self._startup_delay = max(0.0, float(startup_delay_seconds))
        self._stop = threading.Event()
        self._run_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._consecutive_failures = 0
        self._status: dict[str, Any] = {
            "state": "waiting" if self.enabled() else "disabled",
            "enabled": self.enabled(),
            "interval_hours": float(settings.backup_interval_hours),
            "running": False,
            "last_started_at": None,
            "last_finished_at": None,
            "last_backup_at": None,
            "last_backup_file": None,
            "next_run_at": None,
            "last_error": None,
            "consecutive_failures": 0,
        }

    def enabled(self) -> bool:
        # An in-memory database has no file to copy.
        return self._interval > 0 and self.settings.database_path != ":memory:"

    def start(self) -> None:
        if not self.enabled():
            return
        if self._thread is not None and self._thread.is_alive() and not self._stop.is_set():
            return
        # Each loop has its own stop signal, as in the other background loops:
        # one told to stop may still be finishing a backup and ends by itself.
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(self._stop,), name="backup-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            # The wait between backups ends at once; a backup being written
            # (seconds, even for a large database) finishes first.
            thread.join(timeout=5)
            if thread.is_alive():
                logger.warning("The backup scheduler is still finishing a backup at shutdown.")
        if thread is not None and not thread.is_alive():
            self._thread = None

    def status(self) -> dict[str, Any]:
        return dict(self._status)

    def first_due(self, now: float | None = None) -> float:
        """When the first backup after start-up is due (a POSIX time).

        A backup of either kind counts, so a start-up that has just migrated
        (and backed up first) does not copy the database again straight away.
        """
        now = time.time() if now is None else now
        try:
            newest = latest_backup_time(self.settings.database_path)
        except OSError:
            newest = None
        if newest is None or newest + self._interval <= now + self._startup_delay:
            return now + self._startup_delay
        return newest + self._interval

    def run_once(self) -> dict[str, Any]:
        """Write and verify one scheduled backup now; a backup already running is not started again."""
        if not self.enabled():
            return {"state": "disabled"}
        if not self._run_lock.acquire(blocking=False):
            return {"state": "running"}
        self._status.update({"state": "running", "running": True, "last_started_at": _iso(time.time())})
        try:
            # The database is prepared (migrated) first, as every background
            # job does; until it can be, this backup fails and waits for the
            # next interval.
            HistoryStore(self.settings.database_path)
            # Held by every preparation and migration, which take their own
            # backup first: this one never copies a database a migration is
            # halfway through changing.
            with preparation_lock():
                path = online_backup(self.settings.database_path, scheduled=True)
        except Exception as exc:
            self._consecutive_failures += 1
            self._status.update({"state": "failed", "last_error": type(exc).__name__,
                                 "consecutive_failures": self._consecutive_failures})
            logger.warning("The scheduled database backup failed (%s); it is tried again in %g hours.",
                           _safe_reason(exc), self.settings.backup_interval_hours)
            return {"state": "failed", "error": type(exc).__name__}
        else:
            self._consecutive_failures = 0
            name = Path(path).name
            self._status.update({"state": "idle", "last_backup_at": _iso(time.time()), "last_backup_file": name,
                                 "last_error": None, "consecutive_failures": 0})
            logger.info("Scheduled database backup written: %s", name)
            return {"state": "idle", "file": name}
        finally:
            self._status.update({"running": False, "last_finished_at": _iso(time.time())})
            self._run_lock.release()

    def _loop(self, stop: threading.Event) -> None:
        due = self.first_due()
        self._status["next_run_at"] = _iso(due)
        while not stop.is_set():
            remaining = due - time.time()
            if remaining > 0:
                stop.wait(min(remaining, _MAX_WAIT_SECONDS))
                continue
            try:
                self.run_once()
            except Exception as exc:
                # run_once handles backup failures itself; this keeps an
                # unexpected error from ending scheduled backups until restart.
                logger.error("The backup scheduler failed unexpectedly: %s", type(exc).__name__)
            # A failed backup is tried again on the next interval, not at once:
            # a full disk or a locked file would otherwise be retried in a loop.
            due = time.time() + self._interval
            self._status["next_run_at"] = _iso(due)
