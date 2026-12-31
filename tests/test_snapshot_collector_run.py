"""A collector that can be run from outside, and a loop that keeps time by the wall clock.

On a hosted machine that is paused between visits the loop's timer does not
run, so an outside scheduler wakes the machine and asks for a run; and a loop
that slept through its due time runs soon after waking.
"""
from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from win_engine.api import routes
from win_engine.api.app import create_app, is_costly
from win_engine.core.config import Settings
from win_engine.feedback import snapshot_collector
from win_engine.feedback.snapshot_collector import SnapshotCollector

TOKEN = "scheduler-token"
RESULT = {"state": "healthy/idle", "planned": [{"link_id": 1, "video_id": "collectvid1", "windows": ["24h"], "age_hours": 30.0}],
          "counts": {"links": 1, "windows": 1, "captured": 1, "traffic_sources": 0, "failed": 0,
                     "traffic_backfill": 0, "traffic_failed": 0}}


class RunEndpointTests(unittest.TestCase):
    def client(self, **overrides) -> TestClient:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        values = {"database_path": str(Path(directory.name) / "run.db"), "allowed_hosts": "testserver",
                  "app_environment": "production", "admin_api_token": TOKEN, "backup_interval_hours": 0}
        settings = Settings(**{**values, **overrides})
        for target in (patch.object(routes, "get_settings", return_value=settings),
                       patch("win_engine.core.config.get_settings", return_value=settings)):
            target.start()
            self.addCleanup(target.stop)
        return TestClient(create_app(), raise_server_exceptions=False)

    def test_a_run_needs_the_admin_token(self):
        client = self.client()
        calls: list[int] = []
        client.app.state.snapshot_collector.run_once = lambda: calls.append(1) or RESULT
        for headers in ({}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": ""}):
            with self.subTest(headers=headers):
                self.assertEqual(client.post("/api/snapshot-collector/run", headers=headers).status_code, 403)
        self.assertEqual(calls, [])

    def test_no_token_configured_means_no_run(self):
        client = self.client(admin_api_token=None)
        calls: list[int] = []
        client.app.state.snapshot_collector.run_once = lambda: calls.append(1) or RESULT
        response = client.post("/api/snapshot-collector/run", headers={"X-Admin-Token": TOKEN})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(calls, [])

    def test_the_token_runs_the_collector_once_and_returns_what_it_did(self):
        client = self.client()
        calls: list[int] = []
        client.app.state.snapshot_collector.run_once = lambda: calls.append(1) or RESULT
        response = client.post("/api/snapshot-collector/run", headers={"X-Admin-Token": TOKEN})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), RESULT)
        self.assertEqual(calls, [1])

    def test_a_collector_that_is_off_says_so_and_asks_youtube_nothing(self):
        client = self.client()  # snapshot_collector_enabled is off by default
        response = client.post("/api/snapshot-collector/run", headers={"X-Admin-Token": TOKEN})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], "disabled")
        self.assertEqual(response.json()["planned"], [])

    def test_a_read_does_not_start_a_run(self):
        client = self.client()
        self.assertEqual(client.get("/api/snapshot-collector/run", headers={"X-Admin-Token": TOKEN}).status_code, 405)

    def test_the_run_is_on_the_stricter_budget_because_it_spends_quota(self):
        client = self.client(analyze_rate_limit_max_requests=2, rate_limit_max_requests=50)
        client.app.state.snapshot_collector.run_once = lambda: RESULT
        headers = {"X-Admin-Token": TOKEN}
        codes = [client.post("/api/snapshot-collector/run", headers=headers).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_the_path_is_listed_as_costly(self):
        class Request:
            method = "POST"

            class url:
                path = "/api/snapshot-collector/run"

        self.assertTrue(is_costly(Request))


class WallClockWaitTests(unittest.TestCase):
    """`_wait_until` is what the loop sleeps in between runs."""

    def test_a_due_time_already_past_does_not_wait(self):
        stop = threading.Event()
        waits: list[float] = []
        stop.wait = lambda seconds=None: waits.append(seconds) or False  # type: ignore[method-assign]
        with patch.object(snapshot_collector.time, "time", return_value=1_000.0):
            self.assertFalse(SnapshotCollector._wait_until(999.0, stop))
        self.assertEqual(waits, [])

    def test_a_long_wait_is_taken_in_short_looks_at_the_clock(self):
        stop = threading.Event()
        clock = {"now": 0.0}
        waits: list[float] = []

        def wait(seconds=None):
            waits.append(seconds)
            clock["now"] += seconds
            return False

        stop.wait = wait  # type: ignore[method-assign]
        with patch.object(snapshot_collector.time, "time", side_effect=lambda: clock["now"]):
            self.assertFalse(SnapshotCollector._wait_until(21_600.0, stop))
        self.assertTrue(waits)
        self.assertLessEqual(max(waits), snapshot_collector._MAX_WAIT_SECONDS)
        self.assertAlmostEqual(sum(waits), 21_600.0)

    def test_a_machine_that_slept_through_the_due_time_runs_at_its_next_look(self):
        stop = threading.Event()
        clock = {"now": 0.0}
        waits: list[float] = []

        def wait(seconds=None):
            waits.append(seconds)
            # The process was frozen for eight hours during this one wait.
            clock["now"] += 8 * 3600
            return False

        stop.wait = wait  # type: ignore[method-assign]
        with patch.object(snapshot_collector.time, "time", side_effect=lambda: clock["now"]):
            self.assertFalse(SnapshotCollector._wait_until(6 * 3600.0, stop))
        self.assertEqual(len(waits), 1)

    def test_a_stop_ends_the_wait_at_once(self):
        stop = threading.Event()
        stop.set()
        with patch.object(snapshot_collector.time, "time", return_value=0.0):
            self.assertTrue(SnapshotCollector._wait_until(21_600.0, stop))

    def test_the_loop_runs_again_after_its_wait_and_ends_on_stop(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        collector = SnapshotCollector(Settings(
            database_path=str(Path(directory.name) / "loop.db"), snapshot_collector_enabled=True,
            snapshot_collector_initial_delay_seconds=0,
        ))
        stop = threading.Event()
        runs: list[int] = []

        def run_once():
            runs.append(1)
            if len(runs) == 2:
                stop.set()
            return {}

        collector.run_once = run_once  # type: ignore[method-assign]
        with patch.object(SnapshotCollector, "_wait_until", side_effect=lambda due, signal: signal.is_set()) as waited:
            collector._loop(stop)
        self.assertEqual(runs, [1, 1])
        self.assertEqual(waited.call_count, 2)
        self.assertIsNotNone(collector.status()["next_run_at"])


if __name__ == "__main__":
    unittest.main()
