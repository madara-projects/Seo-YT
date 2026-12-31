"""Every SQLite handle the app opens is closed, also when opening the database fails.

Windows refuses to delete or replace a file that any handle still holds open
([WinError 32]), and a sqlite3 connection that is not closed explicitly stays
open until the cycle collector happens to run. A database that is not a
database, for example, failed its first PRAGMA and kept the file locked, so it
could not be restored from a backup while the app ran.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from win_engine.feedback import migrations, quota_ledger


@contextmanager
def tracked_connections(fail_on_call: int | None = None):
    """Record every connection sqlite3.connect opens; optionally fail the given call (1-based)."""
    opened: list[sqlite3.Connection] = []
    real_connect = sqlite3.connect
    calls = 0

    def connect(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == fail_on_call:
            raise sqlite3.OperationalError("unable to open database file")
        connection = real_connect(*args, **kwargs)
        opened.append(connection)
        return connection

    with patch("sqlite3.connect", side_effect=connect):
        yield opened


def is_closed(connection: sqlite3.Connection) -> bool:
    try:
        connection.total_changes
    except sqlite3.ProgrammingError:
        return True
    return False


class SqliteHandleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.not_a_database = self.root / "broken.db"
        self.not_a_database.write_bytes(b"this is not an SQLite database " * 64)

    def assert_all_closed(self, opened):
        self.assertTrue(opened)
        self.assertEqual([connection for connection in opened if not is_closed(connection)], [])

    def test_preparing_a_file_that_is_not_a_database_leaves_no_handle_open(self):
        with tracked_connections() as opened:
            with self.assertRaises(sqlite3.DatabaseError):
                migrations.prepare_database(str(self.not_a_database))
        self.assert_all_closed(opened)
        # The broken file can be replaced while the app keeps running.
        os.remove(self.not_a_database)

    def test_a_managed_connection_that_cannot_be_configured_is_closed(self):
        with tracked_connections() as opened:
            with self.assertRaises(sqlite3.DatabaseError):
                migrations.connect_managed(str(self.not_a_database))
        self.assert_all_closed(opened)

    def test_the_quota_ledger_closes_a_connection_that_cannot_be_configured(self):
        with tracked_connections() as opened:
            with self.assertRaises(sqlite3.DatabaseError):
                quota_ledger._connect(str(self.not_a_database))
        self.assert_all_closed(opened)

    def test_a_backup_whose_copy_cannot_be_opened_closes_the_source(self):
        source = self.root / "source.db"
        migrations.prepare_database(str(source))
        # The second connection online_backup opens is the copy.
        with tracked_connections(fail_on_call=2) as opened:
            with self.assertRaises(sqlite3.OperationalError):
                migrations.online_backup(str(source))
        self.assert_all_closed(opened)
        os.remove(source)

    def test_a_backup_closes_every_handle_it_opens(self):
        source = self.root / "source.db"
        migrations.prepare_database(str(source))
        with tracked_connections() as opened:
            backup = migrations.online_backup(str(source), scheduled=True)
        self.assertEqual(len(opened), 3)  # the source, the copy, and the copy reopened to verify it
        self.assert_all_closed(opened)
        os.remove(backup)
        for suffix in ("", "-wal", "-shm"):
            Path(str(source) + suffix).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
