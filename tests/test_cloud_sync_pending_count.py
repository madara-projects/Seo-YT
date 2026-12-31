"""Settings' "Pending changes" counts packages no sync run has staged yet, without building any payload."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from win_engine.core.config import Settings
from win_engine.feedback.cloud_sync import CloudSyncService
from win_engine.feedback.history_store import HistoryStore


class PendingCountTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "sync.db")
        self.store = HistoryStore(self.path)
        self.service = CloudSyncService(Settings(
            database_path=self.path, cloud_sync_enabled=True, cloud_sync_device_id="device-a",
            cloud_sync_host="mysql.example", cloud_sync_database="seo_yt_sync", cloud_sync_user="app",
            cloud_sync_password="not-used", cloud_sync_ssl_ca_path=__file__,
        ))

    def package(self, query):
        return self.store.record_analysis_run(query, "browse", "emotion", query.title(), 7.0, "LOW", "WORKABLE", 50,
                                              {"description": query})

    def mark_synced(self):
        """What a push that reached the cloud leaves behind."""
        with self.store._connect() as connection:
            connection.execute("UPDATE cloud_sync_packages SET last_synced_hash = content_hash")
            connection.execute("DELETE FROM cloud_sync_outbox")

    def counts(self):
        status = self.service.status()
        return {key: status[key] for key in ("local_packages", "synced_packages", "pending_uploads", "pending_deletions")}

    def test_a_package_saved_while_the_cloud_is_unreachable_is_pending_at_once(self):
        # Settings showed "76 local, 74 synced, Pending changes 0" while the
        # cloud was gone: the two new packages waited for the next run to stage them.
        self.package("first")
        self.package("second")
        self.service._stage_local_packages()
        self.mark_synced()
        self.assertEqual(self.counts(), {"local_packages": 2, "synced_packages": 2, "pending_uploads": 0,
                                         "pending_deletions": 0})

        self.package("saved offline")

        self.assertEqual(self.counts(), {"local_packages": 3, "synced_packages": 2, "pending_uploads": 1,
                                         "pending_deletions": 0})
        # Staging it moves it to the outbox; it is still counted once.
        self.assertEqual(self.service._stage_local_packages(), 1)
        self.assertEqual(self.counts()["pending_uploads"], 1)
        self.mark_synced()
        self.assertEqual(self.counts()["pending_uploads"], 0)

    def test_a_mapped_package_never_synced_and_not_queued_is_pending(self):
        run_id = self.package("mapped only")
        self.service._stage_local_packages()
        # The outbox row is gone but no push recorded a synced version.
        with self.store._connect() as connection:
            connection.execute("DELETE FROM cloud_sync_outbox")
            self.assertIsNone(connection.execute(
                "SELECT last_synced_hash FROM cloud_sync_packages WHERE analysis_run_id = ?", (run_id,)
            ).fetchone()[0])

        self.assertEqual(self.counts()["pending_uploads"], 1)

    def test_an_edit_waiting_in_the_outbox_and_a_pending_deletion_both_count(self):
        self.package("edited")
        self.package("deleted")
        self.service._stage_local_packages()
        self.mark_synced()
        with self.store._connect() as connection:
            sync_uuid = connection.execute("SELECT sync_uuid FROM cloud_sync_packages ORDER BY analysis_run_id").fetchone()[0]
            connection.execute(
                "INSERT INTO cloud_sync_outbox(sync_uuid,revision,payload_json,content_hash,queued_at) VALUES(?,2,'{}','h2','now')",
                (sync_uuid,),
            )
            connection.execute(
                "INSERT INTO cloud_sync_tombstones(sync_uuid,origin_device_id,revision,deleted_at,pending) VALUES('gone','device-a',1,'now',1)"
            )

        self.assertEqual(self.counts()["pending_uploads"], 2)
        self.assertEqual(self.counts()["pending_deletions"], 1)

    def test_the_count_builds_no_package_payload(self):
        # Settings polls this; reading every package to hash it would make each poll scale with History.
        for index in range(3):
            self.package(f"package {index}")
        with patch.object(CloudSyncService, "_package_payload", side_effect=AssertionError("payload built")):
            self.assertEqual(self.counts()["pending_uploads"], 3)


if __name__ == "__main__":
    unittest.main()
