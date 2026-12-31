"""A sign-in Google refuses is remembered, reported, and stops the collector until the channel is reconnected.

The live bug: the Google Cloud app was in "Testing" mode, so the refresh token
expired 7 days after connecting. Every sync after that failed with
RefreshError, yet the channel status still said "connected" and the collector
asked Google again on every run.
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from google.auth.exceptions import RefreshError

from win_engine.core.config import Settings
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.snapshot_collector import SnapshotCollector
from win_engine.integrations import youtube_channel
from win_engine.integrations.youtube_channel import YouTubeChannelService, YouTubeUnavailable, _refusal_reason

TOKEN_REFRESH = "google.oauth2.credentials.Credentials.refresh"
BUILD = "win_engine.integrations.youtube_channel.build"


def _refused(code: str = "invalid_grant") -> RefreshError:
    """What google-auth raises when Google's token endpoint refuses a refresh token."""
    return RefreshError(
        f"{code}: Token has been expired or revoked.",
        {"error": code, "error_description": "Token has been expired or revoked."},
    )


class Base(unittest.TestCase):
    def setUp(self) -> None:
        # Windows keeps SQLite files locked a moment after a test; a failed
        # cleanup of the temporary folder is not a failed test.
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "reconnect.db")
        self.settings = Settings(
            database_path=self.path, youtube_api_key="", youtube_api_keys="",
            youtube_oauth_client_id="client-id", youtube_oauth_client_secret="client-secret",
            oauth_token_encryption_key=Fernet.generate_key().decode(),
            snapshot_collector_enabled=True, snapshot_collector_dry_run=False,
            snapshot_collector_max_links_per_run=3,
        )
        self.store = HistoryStore(self.path)
        self.service = YouTubeChannelService(self.settings)
        youtube_channel._PENDING_STATES.clear()
        self.addCleanup(youtube_channel._PENDING_STATES.clear)

    def connect(self, refresh_token: str = "refresh-token-1") -> None:
        self.service._save_connection(refresh_token, "UC-owner", "Owner")

    def failure_columns(self) -> tuple | None:
        with self.store._connect() as connection:
            return connection.execute(
                "SELECT auth_failed_at, auth_failure_reason FROM youtube_channel_connection WHERE id = 1"
            ).fetchone()

    def refuse_once(self, error: Exception | None = None) -> None:
        """One use of the saved token, refused by Google."""
        with patch(TOKEN_REFRESH, side_effect=error or _refused()), self.assertRaises(RefreshError):
            self.service.refresh()


class RecordTests(Base):
    def test_a_refused_token_is_remembered_and_reported(self):
        self.connect()
        before = self.service.status()
        self.assertEqual((before["connected"], before["reconnect_required"], before["auth_failed_at"]), (True, False, None))

        self.refuse_once()

        status = self.service.status()
        # A token is still stored: `connected` keeps its meaning.
        self.assertTrue(status["connected"])
        self.assertTrue(status["reconnect_required"])
        failed_at = datetime.fromisoformat(status["auth_failed_at"])
        self.assertEqual(failed_at.utcoffset(), timedelta(0))
        self.assertLess(abs(datetime.now(timezone.utc) - failed_at), timedelta(minutes=1))
        self.assertEqual(self.failure_columns()[1], "invalid_grant")

    def test_the_first_refusal_time_is_kept(self):
        self.connect()
        self.refuse_once()
        first = self.service.status()["auth_failed_at"]
        self.refuse_once(_refused("invalid_scope"))
        self.assertEqual(self.service.status()["auth_failed_at"], first)
        self.assertEqual(self.failure_columns()[1], "invalid_scope")

    def test_a_retryable_failure_is_an_outage_not_a_refusal(self):
        self.connect()
        with patch(TOKEN_REFRESH, side_effect=RefreshError("server_error", retryable=True)):
            with self.assertRaises(YouTubeUnavailable):
                self.service.refresh()
        self.assertFalse(self.service.status()["reconnect_required"])
        self.assertEqual(self.failure_columns(), (None, None))

    def test_the_reason_never_carries_token_text(self):
        self.assertEqual(_refusal_reason(_refused()), "invalid_grant")
        self.assertEqual(_refusal_reason(RefreshError("invalid_grant")), "invalid_grant")
        self.assertEqual(_refusal_reason(RefreshError("invalid_scope: Bad Request")), "invalid_scope")
        self.assertEqual(_refusal_reason(RefreshError("No access token in response.", {"id_token": "x"})), "refresh_refused")
        self.assertEqual(_refusal_reason(RefreshError("1//0gTokenText-abc: leaked")), "refresh_refused")
        self.assertEqual(_refusal_reason(RefreshError({"error": {"code": 400}})), "refresh_refused")
        self.assertEqual(_refusal_reason(RefreshError()), "refresh_refused")

        self.connect("1//0gSecretRefreshToken")
        self.refuse_once(RefreshError("ya29.access-token-text: refused", {"error": "ya29.secret"}))
        self.assertEqual(self.failure_columns()[1], "refresh_refused")

    def test_a_refusal_after_a_disconnect_writes_nothing_and_still_raises(self):
        self.connect()

        def disconnected_meanwhile(_request):
            self.service.disconnect()
            raise _refused()

        self.refuse_once(disconnected_meanwhile)
        status = self.service.status()
        self.assertEqual((status["connected"], status["reconnect_required"], status["auth_failed_at"]), (False, False, None))
        self.assertIsNone(self.failure_columns())

    def test_the_old_grant_refused_after_a_reconnect_does_not_mark_the_new_one(self):
        self.connect("old-grant")

        def reconnected_meanwhile(_request):
            # A collector run renewing the old grant while the creator reconnects.
            self.service._save_connection("new-grant", "UC-owner", "Owner")
            raise _refused()

        self.refuse_once(reconnected_meanwhile)
        self.assertFalse(self.service.status()["reconnect_required"])

    def test_a_refusal_met_inside_a_traffic_request_is_remembered(self):
        self.connect()
        with patch(TOKEN_REFRESH):
            self.service._fresh_credentials()
        with patch.object(self.service, "_query_rows", side_effect=_refused()):
            outcome = self.service._traffic_sources(MagicMock(), "trafficvid1", "24h", datetime(2026, 8, 1).date(),
                                                    datetime(2026, 8, 2).date())
        self.assertEqual(outcome, ("failed", None, "channel_authorization_failed"))
        self.assertTrue(self.service.status()["reconnect_required"])

    def test_no_connection_reports_no_refusal(self):
        status = self.service.status()
        self.assertEqual((status["connected"], status["reconnect_required"], status["auth_failed_at"]), (False, False, None))


class ClearTests(Base):
    def test_a_renewal_that_works_clears_the_refusal(self):
        self.connect()
        self.refuse_once()
        self.assertTrue(self.service.status()["reconnect_required"])

        with patch(TOKEN_REFRESH):
            self.service._fresh_credentials()

        self.assertFalse(self.service.status()["reconnect_required"])
        self.assertEqual(self.failure_columns(), (None, None))

    def test_reconnecting_through_the_oauth_callback_clears_the_refusal(self):
        self.connect()
        self.refuse_once()

        url = self.service.authorization_url()
        state = parse_qs(urlsplit(url).query)["state"][0]
        flow = SimpleNamespace(
            fetch_token=MagicMock(),
            credentials=SimpleNamespace(refresh_token="refresh-token-2", granted_scopes=youtube_channel._SCOPES),
            oauth2session=SimpleNamespace(token={}),
        )
        channel = MagicMock()
        channel.channels.return_value.list.return_value.execute.return_value = {
            "items": [{"id": "UC-owner", "snippet": {"title": "Owner"}}]
        }
        with (
            patch.object(self.service, "_flow", return_value=flow),
            patch(BUILD, return_value=channel),
            patch.object(self.service, "refresh", return_value={"refreshed": True}),
        ):
            self.service.complete_authorization(code="code", state=state)

        status = self.service.status()
        self.assertEqual((status["connected"], status["reconnect_required"], status["auth_failed_at"]), (True, False, None))
        self.assertEqual(self.failure_columns(), (None, None))

    def test_a_reconnect_whose_channel_lookup_failed_also_starts_clean(self):
        self.connect()
        self.refuse_once()
        self.service._save_connection("refresh-token-3", "", "")
        self.assertFalse(self.service.status()["reconnect_required"])


class CollectorTests(Base):
    def setUp(self) -> None:
        super().setUp()
        published = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        for video_id in ("reconnvid01", "reconnvid02"):
            with self.store._connect() as connection:
                run_id = int(connection.execute(
                    "INSERT INTO analysis_runs (query, created_at, title) VALUES (?, ?, ?)",
                    (video_id, published, video_id),
                ).lastrowid)
            self.store.link_published_video(
                run_id, video_id, published, ownership_state="verified", ownership_verified=True,
                verified_channel_id="UC-owner", ownership_verified_at=published,
            )
        self.collector = SnapshotCollector(self.settings)
        self.connect()

    def run_collector(self, outcome: Exception | None = None) -> tuple[dict, MagicMock, MagicMock]:
        with (
            patch.object(
                YouTubeChannelService, "refresh_linked_video_performance", side_effect=outcome,
                return_value={"captured": []},
            ) as refresh,
            patch.object(YouTubeChannelService, "backfill_traffic_sources", return_value={}) as backfill,
            patch(TOKEN_REFRESH) as token,
        ):
            result = self.collector.run_once()
        refresh.token = token
        return result, refresh, backfill

    def test_a_remembered_refusal_skips_the_run_without_asking_google(self):
        self.refuse_once()

        result, refresh, backfill = self.run_collector()

        self.assertEqual(result["state"], "reconnect_required")
        self.assertEqual(self.collector.status()["state"], "reconnect_required")
        refresh.assert_not_called()
        backfill.assert_not_called()
        refresh.token.assert_not_called()
        # The plan still says what is waiting.
        self.assertEqual(sorted(item["video_id"] for item in result["planned"]), ["reconnvid01", "reconnvid02"])

    def test_after_a_reconnect_the_next_run_collects_again(self):
        self.refuse_once()
        self.assertEqual(self.run_collector()[0]["state"], "reconnect_required")

        self.service._save_connection("refresh-token-2", "UC-owner", "Owner")
        result, refresh, backfill = self.run_collector()

        self.assertEqual(result["state"], "healthy/idle")
        self.assertEqual(refresh.call_count, 2)
        backfill.assert_called_once()

    def test_a_refusal_during_a_run_ends_in_the_reconnect_state(self):
        with patch(TOKEN_REFRESH, side_effect=_refused()) as token:
            result = self.collector.run_once()

        self.assertEqual(result["state"], "reconnect_required")
        self.assertEqual(self.collector.status()["last_error"], "RefreshError")
        # The first link's renewal was refused; no other link asked again.
        self.assertEqual(token.call_count, 1)
        self.assertTrue(self.service.status()["reconnect_required"])
        # No attempt was spent on the link's windows.
        for video_id in ("reconnvid01", "reconnvid02"):
            self.assertEqual(self.store.snapshot_window_state(video_id, "24h")["attempt_count"], 0)

    def test_a_refusal_raised_from_inside_a_call_is_remembered_by_the_collector(self):
        result, refresh, _backfill = self.run_collector(_refused())
        self.assertEqual((result["state"], refresh.call_count), ("reconnect_required", 1))
        self.assertTrue(self.service.status()["reconnect_required"])

    def test_a_refusal_in_the_traffic_pass_ends_in_the_reconnect_state(self):
        with (
            patch.object(YouTubeChannelService, "refresh_linked_video_performance", return_value={"captured": []}),
            patch.object(YouTubeChannelService, "backfill_traffic_sources", side_effect=_refused()),
        ):
            result = self.collector.run_once()
        self.assertEqual(result["state"], "reconnect_required")
        self.assertTrue(self.service.status()["reconnect_required"])

    def test_a_retryable_refresh_failure_is_not_recorded(self):
        result, _refresh, _backfill = self.run_collector(RefreshError("server_error", retryable=True))
        self.assertEqual(result["state"], "cooldown")
        self.assertFalse(self.service.status()["reconnect_required"])

    def test_dry_run_and_disabled_keep_their_states(self):
        self.refuse_once()
        dry = SnapshotCollector(Settings(
            database_path=self.path, youtube_oauth_client_id="client-id", youtube_oauth_client_secret="client-secret",
            oauth_token_encryption_key=self.settings.oauth_token_encryption_key,
            snapshot_collector_enabled=True, snapshot_collector_dry_run=True,
        ))
        self.assertEqual(dry.run_once()["state"], "dry-run")
        disabled = SnapshotCollector(Settings(database_path=self.path, snapshot_collector_enabled=False))
        self.assertEqual(disabled.run_once()["state"], "disabled")


if __name__ == "__main__":
    unittest.main()
