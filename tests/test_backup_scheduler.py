"""Scheduled backups: verified copies on an interval, kept apart from pre-migration backups."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from win_engine.api import routes
from win_engine.core.config import Settings
from win_engine.feedback import migrations
from win_engine.feedback.backup_scheduler import BackupScheduler
from win_engine.feedback.history_store import HistoryStore, preparation_lock


class BackupSchedulerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "data.db"
        self.backups = self.root / "backups"
        self.store = HistoryStore(str(self.path))
        with self.store._connect() as connection:
            connection.execute("INSERT INTO analysis_runs (query, created_at, title) VALUES ('q', 'now', 'kept')")

    def scheduler(self, hours=24.0, **kwargs):
        scheduler = BackupScheduler(Settings(database_path=str(self.path), backup_interval_hours=hours), **kwargs)
        self.addCleanup(scheduler.stop)
        return scheduler

    def scheduled_backups(self):
        return sorted(self.backups.glob("data.backup-scheduled-*.sqlite3"))

    def wait_for(self, condition, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if condition():
                return True
            time.sleep(0.02)
        return False

    def test_a_scheduled_backup_is_a_verified_self_contained_copy(self):
        scheduler = self.scheduler()

        result = scheduler.run_once()

        self.assertEqual(result["state"], "idle")
        [backup] = self.scheduled_backups()
        self.assertEqual(result["file"], backup.name)
        self.assertFalse(Path(str(backup) + "-wal").exists())
        connection = sqlite3.connect(f"file:{backup.as_posix()}?mode=ro", uri=True)
        try:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("SELECT title FROM analysis_runs").fetchall(), [("kept",)])
        finally:
            connection.close()
        status = scheduler.status()
        self.assertEqual((status["state"], status["last_backup_file"], status["last_error"]), ("idle", backup.name, None))
        self.assertIsNotNone(status["last_backup_at"])
        self.assertFalse(status["running"])

    def test_settings_last_backup_time_finds_a_scheduled_backup(self):
        # /api/settings/status reads the backups folder; a scheduled backup is
        # the only one here, and it must still count as the last backup.
        self.assertIsNone(routes._latest_backup_time(self.path))
        self.scheduler().run_once()
        self.assertIsNotNone(routes._latest_backup_time(self.path))

    def test_daily_backups_never_push_out_the_pre_migration_backups(self):
        self.backups.mkdir()
        before_migration = [self.backups / f"data.backup-202601{day:02d}T000000000000Z.sqlite3"
                            for day in range(1, migrations._BACKUPS_KEPT + 1)]
        scheduled = [self.backups / f"data.backup-scheduled-202602{day:02d}T000000000000Z.sqlite3"
                     for day in range(1, migrations._SCHEDULED_BACKUPS_KEPT + 1)]
        for item in before_migration + scheduled:
            item.write_bytes(b"old copy")

        # Weeks of daily backups: each keeps its own newest, never touching the others.
        for _ in range(3):
            migrations.online_backup(str(self.path), scheduled=True)

        self.assertTrue(all(item.exists() for item in before_migration))
        kept_scheduled = self.scheduled_backups()
        self.assertEqual(len(kept_scheduled), migrations._SCHEDULED_BACKUPS_KEPT)
        self.assertEqual([item for item in scheduled if item.exists()], scheduled[3:])

        # A migration's backup prunes only the oldest pre-migration copy.
        migrations.online_backup(str(self.path))
        self.assertEqual([item for item in before_migration if item.exists()], before_migration[1:])
        self.assertEqual(self.scheduled_backups(), kept_scheduled)
        self.assertEqual(len(list(self.backups.glob("data.backup-2*.sqlite3"))), migrations._BACKUPS_KEPT)

    def test_an_interval_of_zero_turns_scheduled_backups_off(self):
        scheduler = self.scheduler(hours=0)

        scheduler.start()

        self.assertIsNone(scheduler._thread)
        self.assertEqual(scheduler.run_once(), {"state": "disabled"})
        self.assertEqual(scheduler.status()["state"], "disabled")
        self.assertFalse(scheduler.status()["enabled"])
        self.assertFalse(self.backups.exists())

    def test_the_first_backup_is_due_soon_only_when_the_newest_is_older_than_the_interval(self):
        scheduler = self.scheduler(startup_delay_seconds=120)
        now = time.time()
        # No backup at all.
        self.assertEqual(scheduler.first_due(now), now + 120)

        self.backups.mkdir()
        backup = self.backups / "data.backup-20260101T000000000000Z.sqlite3"
        backup.write_bytes(b"copy")
        # A pre-migration backup counts too: one from an hour ago makes the
        # next one due a day after it, not at start-up.
        os.utime(backup, (now - 3600, now - 3600))
        self.assertAlmostEqual(scheduler.first_due(now), now - 3600 + 24 * 3600, places=3)
        # One older than the interval: due soon after start-up.
        os.utime(backup, (now - 25 * 3600, now - 25 * 3600))
        self.assertEqual(scheduler.first_due(now), now + 120)

    def test_the_loop_backs_up_soon_after_start_and_stops_promptly(self):
        scheduler = self.scheduler(startup_delay_seconds=0)

        scheduler.start()
        thread = scheduler._thread
        scheduler.start()  # already running: no second loop
        self.assertIs(scheduler._thread, thread)

        self.assertTrue(self.wait_for(lambda: scheduler.status()["state"] == "idle"))
        self.assertEqual(len(self.scheduled_backups()), 1)
        self.assertTrue(self.wait_for(lambda: scheduler.status()["next_run_at"] is not None))
        # The next one is a full interval away; stopping does not wait for it.
        next_run = datetime.fromisoformat(scheduler.status()["next_run_at"]).timestamp()
        self.assertGreater(next_run, time.time() + 23 * 3600)
        started = time.monotonic()
        scheduler.stop()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertFalse(thread.is_alive())
        self.assertIsNone(scheduler._thread)

    def test_a_failed_backup_is_logged_without_details_and_tried_again_next_interval(self):
        scheduler = self.scheduler(startup_delay_seconds=0)
        failure = RuntimeError("mysql://app:hunter2@cloud.example/seo")

        with patch("win_engine.feedback.backup_scheduler.online_backup", side_effect=failure) as backup:
            with self.assertLogs("win_engine.feedback.backup_scheduler", level="WARNING") as logs:
                scheduler.start()
                # `running` clears after the warning is logged.
                self.assertTrue(self.wait_for(
                    lambda: scheduler.status()["consecutive_failures"] == 1 and not scheduler.status()["running"]
                ))
            # Not retried in a loop: once, then a full interval later.
            time.sleep(0.2)
            self.assertEqual(backup.call_count, 1)

        status = scheduler.status()
        self.assertEqual((status["state"], status["last_error"]), ("failed", "RuntimeError"))
        self.assertTrue(self.wait_for(lambda: scheduler.status()["next_run_at"] is not None))
        next_run = datetime.fromisoformat(scheduler.status()["next_run_at"]).timestamp()
        self.assertGreater(next_run, time.time() + 23 * 3600)
        self.assertNotIn("hunter2", "\n".join(logs.output))
        self.assertIn("RuntimeError", logs.output[0])
        scheduler.stop()
        self.assertEqual(self.scheduled_backups(), [])

    def test_a_failure_from_the_file_system_names_its_cause(self):
        scheduler = self.scheduler()
        with patch("win_engine.feedback.backup_scheduler.online_backup", side_effect=OSError(28, "No space left on device")):
            with self.assertLogs("win_engine.feedback.backup_scheduler", level="WARNING") as logs:
                self.assertEqual(scheduler.run_once()["state"], "failed")
        self.assertIn("No space left on device", logs.output[0])

        # The next run that succeeds clears the failure.
        self.assertEqual(scheduler.run_once()["state"], "idle")
        self.assertEqual((scheduler.status()["last_error"], scheduler.status()["consecutive_failures"]), (None, 0))

    def test_a_backup_waits_for_a_migration_in_progress(self):
        scheduler = self.scheduler()
        results = []

        with preparation_lock():
            # A migration holds this lock from its own backup to its last step.
            worker = threading.Thread(target=lambda: results.append(scheduler.run_once()))
            worker.start()
            worker.join(timeout=0.3)
            self.assertTrue(worker.is_alive())
            self.assertEqual(self.scheduled_backups(), [])
        worker.join(timeout=5)

        self.assertEqual(results[0]["state"], "idle")
        self.assertEqual(len(self.scheduled_backups()), 1)

    def test_a_second_run_while_one_is_writing_is_not_started(self):
        scheduler = self.scheduler()
        with scheduler._run_lock:
            self.assertEqual(scheduler.run_once(), {"state": "running"})
        self.assertEqual(self.scheduled_backups(), [])


if __name__ == "__main__":
    unittest.main()
