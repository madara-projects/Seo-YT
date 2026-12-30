from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest

from win_engine.core.config import Settings
from win_engine.feedback.cloud_sync import CloudSyncService, _hash
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.migrations import CURRENT_SCHEMA_VERSION, ClosingConnection
from win_engine.feedback.studio_tests import StudioTestStore


class _Remote:
    """A cloud database that answers every pull with the given rows (sync_uuid, origin, revision, hash, payload)."""

    def __init__(self, rows):
        self.rows = [(*row, "2026-08-20T10:00:00+00:00", None) for row in rows]

    def cursor(self):
        rows = self.rows

        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def execute(self, *_args): return None
            def fetchall(self): return rows

        return Cursor()


class CloudSyncTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.path = handle.name
        handle.close()
        self.store = HistoryStore(self.path)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(self.path + suffix)
            except FileNotFoundError:
                pass

    def settings(self, **overrides):
        values = {"database_path": self.path, "cloud_sync_enabled": True,
                  "cloud_sync_device_id": "test-device", "cloud_sync_host": "mysql.example",
                  "cloud_sync_database": "seo_yt_sync", "cloud_sync_user": "app",
                  "cloud_sync_password": "secret", "cloud_sync_ssl_ca_path": __file__}
        values.update(overrides)
        return Settings(**values)

    def test_schema_v8_contains_durable_sync_tables(self):
        with sqlite3.connect(self.path, factory=ClosingConnection) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], CURRENT_SCHEMA_VERSION)
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("cloud_sync_packages", tables)
        self.assertIn("cloud_sync_outbox", tables)
        self.assertIn("cloud_sync_tombstones", tables)

    def test_disabled_and_unconfigured_states_do_not_connect(self):
        disabled = CloudSyncService(self.settings(cloud_sync_enabled=False))
        self.assertEqual(disabled.run_once()["state"], "disabled")
        unconfigured = CloudSyncService(self.settings(cloud_sync_password=None))
        self.assertEqual(unconfigured.run_once()["state"], "unconfigured")

    def test_existing_package_and_selection_are_staged_once(self):
        run_id = self.store.record_analysis_run("quote", "browse", "emotion", "A title", 8.2,
            "LOW", "WORKABLE", 62, {"description": "Complete package", "tags": ["quote"]})
        with self.store._connect() as connection:
            connection.execute("""INSERT INTO analysis_package_selections
                (analysis_run_id,generated_package_id,package_json,quality_gate_json,selection_source,selected_at,updated_at)
                VALUES(?,?,?,?,?,?,?)""", (run_id,"package-a",json.dumps({"title":"A title"}),"{}","creator","now","now"))
        service = CloudSyncService(self.settings())
        self.assertEqual(service._stage_local_packages(), 1)
        self.assertEqual(service._stage_local_packages(), 0)
        status = service.status()
        self.assertEqual(status["local_packages"], 1)
        self.assertEqual(status["mapped_packages"], 1)
        self.assertEqual(status["pending_uploads"], 1)
        self.assertEqual(status["synced_packages"], 0)
        with sqlite3.connect(self.path, factory=ClosingConnection) as connection:
            payload = json.loads(connection.execute("SELECT payload_json FROM cloud_sync_outbox").fetchone()[0])
        self.assertEqual(payload["analysis"]["package"]["description"], "Complete package")
        self.assertEqual(payload["selection"]["generated_package_id"], "package-a")

    def test_linked_video_metadata_and_snapshots_round_trip_with_package(self):
        run_id = self.store.record_analysis_run(
            "rainy road", "browse", "emotion", "Rainy title", 8.2, "LOW", "WORKABLE", 62,
            {"description": "Complete package", "tags": ["rain"]},
        )
        link_id = self.store.link_published_video(
            run_id, "video-123", "2026-08-20T10:00:00+00:00", selected_title="Rainy title",
            selected_tags_json=json.dumps(["rain"]), format_val="short", language="english",
            ownership_state="verified", ownership_verified=True, verified_channel_id="channel-1",
        )
        self.store.update_linked_video_metadata(link_id, {"title": "Published rainy title", "tags": ["rain"]})
        self.store.update_comparable_metadata(link_id, {"duration_bucket": "under_60s", "topic_category": "quotes"})
        self.store.record_performance_snapshot("video-123", 1, views=125, likes=10, snapshot_window="current")
        self.store.record_performance_snapshot("video-123", 24, views=500, likes=30, avg_view_percentage=68, snapshot_window="24h")
        source_service = CloudSyncService(self.settings())
        self.assertEqual(source_service._stage_local_packages(), 1)
        with sqlite3.connect(self.path, factory=ClosingConnection) as connection:
            sync_uuid, revision, content_hash, payload_json = connection.execute(
                "SELECT sync_uuid,revision,content_hash,payload_json FROM cloud_sync_outbox"
            ).fetchone()
        payload = json.loads(payload_json)
        self.assertEqual(payload["schema"], 2)
        self.assertEqual(payload["linked_video"]["youtube_video_id"], "video-123")
        self.assertEqual(len(payload["linked_video"]["snapshots"]), 2)
        # Packages without the version 11 data keep the payload, and so the hash, they had before.
        self.assertNotIn("studio_tests", payload)
        self.assertTrue(all("traffic_sources" not in item for item in payload["linked_video"]["snapshots"]))

        target_handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        target_path = target_handle.name
        target_handle.close()
        self.addCleanup(lambda: os.path.exists(target_path) and os.unlink(target_path))
        target_service = CloudSyncService(self.settings(database_path=target_path, cloud_sync_device_id="laptop-b"))
        HistoryStore(target_path)

        class RemoteCursor:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def execute(self, _query): return None
            def fetchall(self):
                return [(sync_uuid, "laptop-a", revision, content_hash, payload_json, "2026-08-20T10:00:00+00:00", None)]

        class Remote:
            def cursor(self): return RemoteCursor()

        self.assertEqual(target_service._pull(Remote()), 1)
        target_store = HistoryStore(target_path)
        synced_run = target_store.history_runs()[0]
        report = target_store.linked_package_report(synced_run["id"])
        self.assertTrue(report["linked"])
        self.assertEqual(report["video_id"], "video-123")
        self.assertEqual(report["youtube"]["title"], "Published rainy title")
        self.assertEqual(len(report["snapshots"]), 2)
        self.assertEqual(report["comparable_metadata"]["duration_bucket"], "under_60s")

    def test_traffic_sources_and_studio_tests_travel_with_the_package(self):
        run_id = self.store.record_analysis_run(
            "obs setup", "search", "tutorial", "Set up OBS", 8.0, "LOW", "WORKABLE", 60,
            {"description": "Package", "creator_brief": {"video_format": "tutorial", "content": "OBS tutorial"},
             "title_thumbnail_packages": [
                 {"package_id": "package-a", "title": "Set up OBS for your first live stream", "thumbnail_text": "GO LIVE"},
                 {"package_id": "package-b", "title": "The OBS settings I use on a mid-range laptop", "thumbnail_text": "MY SETTINGS"},
             ]},
        )
        self.store.link_published_video(
            run_id, "video-obs", "2026-08-20T10:00:00+00:00", format_val="tutorial", language="english",
            ownership_state="verified", ownership_verified=True, verified_channel_id="channel-1",
        )
        self.store.record_performance_snapshot(
            "video-obs", 168, views=900, snapshot_window="7d",
            traffic_sources=[{"source": "YT_SEARCH", "views": 600}, {"source": "RELATED_VIDEO", "views": 300}],
        )
        studio = StudioTestStore(self.store)
        test_id = studio.create(run_id, ["package-a", "package-b"])["id"]
        studio.update(test_id, {"link_video": True})
        studio.update(test_id, {"outcome": "winner", "winner_variant": "B", "watch_time_share": {"A": 45, "B": 55}})

        self.assertEqual(CloudSyncService(self.settings())._stage_local_packages(), 1)
        with sqlite3.connect(self.path, factory=ClosingConnection) as connection:
            sync_uuid, revision, content_hash, payload_json = connection.execute(
                "SELECT sync_uuid,revision,content_hash,payload_json FROM cloud_sync_outbox"
            ).fetchone()
        target_path = self._temporary_database()
        target = CloudSyncService(self.settings(database_path=target_path, cloud_sync_device_id="laptop-b"))
        self.assertEqual(target._pull(_Remote([(sync_uuid, "laptop-a", revision, content_hash, payload_json)])), 1)

        target_store = HistoryStore(target_path)
        target_run = target_store.history_runs()[0]["id"]
        report = target_store.linked_package_report(target_run)
        seven_day = next(item for item in report["snapshots"] if item["snapshot_window"] == "7d")
        self.assertEqual(seven_day["traffic_sources"]["dominant_source"], "YT_SEARCH")
        [synced] = StudioTestStore(target_store).tests(target_run)
        self.assertEqual((synced["status"], synced["winner_variant"]), ("completed", "B"))
        self.assertEqual(synced["result"]["watch_time_share"], {"A": 45.0, "B": 55.0})
        self.assertEqual(synced["linked_video"]["youtube_video_id"], "video-obs")

        # A later revision from a version without studio tests adds or erases none.
        older = json.loads(payload_json)
        del older["studio_tests"]
        older["analysis"]["title"] = "Set up OBS Studio"
        self.assertEqual(target._pull(_Remote([(sync_uuid, "laptop-c", revision + 1, _hash(older), json.dumps(older))])), 1)
        self.assertEqual(len(StudioTestStore(target_store).tests(target_run)), 1)
        # This device holds what the cloud copy lost, so it sends it back once.
        self.assertEqual(target._stage_local_packages(), 1)
        with sqlite3.connect(target_path, factory=ClosingConnection) as connection:
            restored = json.loads(connection.execute("SELECT payload_json FROM cloud_sync_outbox").fetchone()[0])
        self.assertEqual(restored["analysis"]["title"], "Set up OBS Studio")
        self.assertEqual(restored["studio_tests"][0]["winner_variant"], "B")
        self.assertEqual(target._stage_local_packages(), 0)

    def test_a_synced_window_fills_missing_traffic_sources_and_bad_studio_tests_are_skipped(self):
        run_id = self.store.record_analysis_run("obs setup", "search", "tutorial", "Set up OBS", 8.0, "LOW", "WORKABLE", 60,
                                                {"description": "Package"})
        self.store.link_published_video(run_id, "video-obs", "2026-08-20T10:00:00+00:00", format_val="tutorial",
                                        ownership_state="verified", ownership_verified=True, verified_channel_id="channel-1")
        # Completed here before this device could read traffic sources.
        self.store.record_performance_snapshot("video-obs", 168, views=900, snapshot_window="7d")
        service = CloudSyncService(self.settings())
        self.assertEqual(service._stage_local_packages(), 1)
        with sqlite3.connect(self.path, factory=ClosingConnection) as connection:
            sync_uuid, revision, payload_json = connection.execute(
                "SELECT sync_uuid,revision,payload_json FROM cloud_sync_outbox").fetchone()
            connection.execute("DELETE FROM cloud_sync_outbox")
        remote = json.loads(payload_json)
        window = next(item for item in remote["linked_video"]["snapshots"] if item["snapshot_window"] == "7d")
        window["views"] = 950  # a completed window here is kept as it is
        window["traffic_sources"] = {"sources": [{"source": "YT_SEARCH", "views": 700}, {"source": "SHORTS", "views": 250}]}
        remote["studio_tests"] = [
            {"variants": [{"label": "A"}, "B"], "status": "prepared", "created_at": "2026-09-01T00:00:00+00:00"},
            {"variants": [{"label": "A", "title": "Only one"}], "status": "prepared", "created_at": "2026-09-02T00:00:00+00:00"},
            {"variants": [{"label": "A", "title": "One"}, {"label": "B", "title": "Two"}], "status": "completed",
             "winner_variant": "Z", "created_at": "2026-09-03T00:00:00+00:00"},
        ]
        self.assertEqual(service._pull(_Remote([(sync_uuid, "laptop-b", revision + 1, _hash(remote), json.dumps(remote))])), 1)

        report = self.store.linked_package_report(run_id)
        kept = next(item for item in report["snapshots"] if item["snapshot_window"] == "7d")
        self.assertEqual(kept["views"], 900)
        self.assertEqual(kept["traffic_sources"]["dominant_source"], "YT_SEARCH")
        self.assertEqual(StudioTestStore(self.store).tests(run_id), [])

    def _temporary_database(self) -> str:
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        for suffix in ("", "-wal", "-shm"):
            self.addCleanup(lambda path=handle.name + suffix: os.path.exists(path) and os.unlink(path))
        HistoryStore(handle.name)
        return handle.name

    def test_deleting_a_synced_package_queues_a_durable_tombstone(self):
        run_id = self.store.record_analysis_run(
            "temporary test", "browse", "emotion", "Delete me", 7.0,
            "LOW", "WORKABLE", 50, {"description": "Temporary package"},
        )
        service = CloudSyncService(self.settings())
        self.assertEqual(service._stage_local_packages(), 1)
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE cloud_sync_packages SET last_synced_hash = content_hash WHERE analysis_run_id = ?",
                (run_id,),
            )
            sync_uuid = connection.execute(
                "SELECT sync_uuid FROM cloud_sync_packages WHERE analysis_run_id = ?", (run_id,)
            ).fetchone()[0]

        self.assertTrue(self.store.delete_analysis_run(run_id))

        with self.store._connect() as connection:
            self.assertIsNone(connection.execute("SELECT 1 FROM analysis_runs WHERE id = ?", (run_id,)).fetchone())
            self.assertIsNone(connection.execute("SELECT 1 FROM cloud_sync_packages WHERE sync_uuid = ?", (sync_uuid,)).fetchone())
            tombstone = connection.execute(
                "SELECT revision, pending FROM cloud_sync_tombstones WHERE sync_uuid = ?", (sync_uuid,)
            ).fetchone()
        self.assertEqual(tombstone, (2, 1))

    def test_bulk_delete_is_atomic_and_queues_every_synced_tombstone(self):
        run_ids = [
            self.store.record_analysis_run(
                f"bulk {index}", "browse", "emotion", f"Package {index}", 7.0,
                "LOW", "WORKABLE", 50, {"description": f"Package {index}"},
            ) for index in range(2)
        ]
        service = CloudSyncService(self.settings())
        self.assertEqual(service._stage_local_packages(), 2)

        self.assertEqual(self.store.delete_analysis_runs(run_ids), run_ids)
        with self.store._connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM cloud_sync_tombstones WHERE pending=1").fetchone()[0], 2)

    def test_bulk_delete_with_unknown_id_deletes_nothing(self):
        run_id = self.store.record_analysis_run(
            "keep", "browse", "emotion", "Keep", 7.0, "LOW", "WORKABLE", 50, {"description": "Keep"},
        )
        self.assertEqual(self.store.delete_analysis_runs([run_id, 999999]), [])
        self.assertIsNotNone(self.store.history_run(run_id))

    def test_remote_tombstone_deletes_an_offline_devices_copy(self):
        run_id = self.store.record_analysis_run(
            "temporary test", "browse", "emotion", "Delete everywhere", 7.0,
            "LOW", "WORKABLE", 50, {"description": "Temporary package"},
        )
        service = CloudSyncService(self.settings())
        service._stage_local_packages()
        with self.store._connect() as connection:
            sync_uuid = connection.execute(
                "SELECT sync_uuid FROM cloud_sync_packages WHERE analysis_run_id = ?", (run_id,)
            ).fetchone()[0]

        class RemoteCursor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, _query):
                return None

            def fetchall(self):
                return [(sync_uuid, "laptop-a", 2, "deleted-hash", "{}",
                         "2026-08-26T10:00:00+00:00", "2026-08-26T10:00:00+00:00")]

        class Remote:
            def cursor(self):
                return RemoteCursor()

        self.assertEqual(service._pull(Remote()), 1)

        with self.store._connect() as connection:
            self.assertIsNone(connection.execute("SELECT 1 FROM analysis_runs WHERE id = ?", (run_id,)).fetchone())
            tombstone = connection.execute(
                "SELECT revision,pending FROM cloud_sync_tombstones WHERE sync_uuid = ?", (sync_uuid,)
            ).fetchone()
        self.assertEqual(tombstone, (2, 0))


if __name__ == "__main__":
    unittest.main()
