from __future__ import annotations

import functools
import hmac
import inspect
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, get_args
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Path as PathParam
from fastapi import Query
from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from win_engine.analysis.channel_package import channel_video_format, with_channel_package, with_channel_rules
from win_engine.analysis.creator_brief import build_creator_brief, channel_fields
from win_engine.analysis.generation_quality import is_short_content
from win_engine.analysis.idea_workspace import build_idea_evidence, evidence_to_research, idea_script
from win_engine.analysis.demand_explorer import analyze_demand, idea_fingerprint
from win_engine.core.config import get_settings
from win_engine.core.schemas import MAX_RECORD_ID, AnalyzeRequest, AnalyzeUploadResponse, DescriptionFooterRequest, DeleteHistoryRunsRequest, LinkVideoRequest, RefreshPublishedVideoRequest, UpdatePublishedVideoRequest, ComparableMetadataRequest, RecordExperimentRequest, SelectPackageRequest, CreateIdeaRequest, UpdateIdeaRequest, GenerateIdeaRequest, GenerateFromDemandRequest, CreateWatchChannelRequest, CreateWatchVideoRequest, UpdateWatchRequest, DemandResearchRequest, CreateStructuredExperimentRequest, UpdateStructuredExperimentRequest, AssignExperimentVideoRequest, ExperimentMode, ExperimentStatus, AiShortsGenerateRequest
from win_engine.feedback.ai_shorts_store import AiShortsStore
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.quota_ledger import quota_status
from win_engine.analysis.upload_checklist import with_upload_description_checked
from win_engine.feedback.settings_store import DESCRIPTION_FOOTER_MAX_LENGTH, SettingsStore, read_description_footer, with_upload_description
from win_engine.ingestion.cache import probe_cache_backend
from win_engine.feedback.intelligence_store import AlreadyWatched, IntelligenceStore
from win_engine.feedback.audit_experiment_store import AuditExperimentStore
from win_engine.feedback.retention_probe import curve_observations
from win_engine.feedback.studio_tests import CreateStudioTestRequest, StudioTestError, StudioTestStore, UpdateStudioTestRequest, run_is_short
from win_engine.core.iso_duration import duration_seconds
from win_engine.feedback.score_calibration import opportunity_score_calibration
from win_engine.generation.ai_shorts import QuoteRefused, generate_ai_short
from win_engine.generation.flow_prompts import MAX_PARTS, cautions, flow_steps
from win_engine.generation.seo_generator import generate_seo_suggestions, runs_scope_fields
from win_engine.ingestion.research_service import ResearchService, upload_timing_for_channel
from win_engine.ingestion.youtube_client import YouTubeClient
from win_engine.llm import gemini_client
from win_engine.integrations.youtube_channel import ChannelConnectError, YouTubeChannelService, YouTubeUnavailable

router = APIRouter()
logger = logging.getLogger(__name__)

_APP_START = time.time()
_STATIC_DIR = Path(__file__).resolve().parent / "static"
# The interface's pages. The browser resolves each one; the server returns the
# same document for every one, so a reload or a bookmark opens that page.
_APP_PAGES = ("dashboard", "creator", "ai-shorts", "history", "channel", "ideas", "demand", "watchlist", "audits", "experiments", "settings")
# Pages the YouTube OAuth callback may return the browser to. Anything else
# falls back to the root, so the value can never become an open redirect.
_OAUTH_RETURN_PATHS = frozenset({"/", "/settings", "/channel"})
_OAUTH_RETURN_COOKIE = "win_engine_oauth_return"
_OAUTH_REASON = re.compile(r"[a-z_]{1,40}")
# A record id in a path: a positive 64-bit integer, as SQLite numbers rows. A
# larger number used to reach the driver and raise OverflowError, a 500; zero
# and negatives name no record either. Query ids and offsets are bounded alike.
RecordId = Annotated[int, PathParam(ge=1, le=MAX_RECORD_ID)]


try:  # strategy_layer's reading of a saved timing answer; a build without it serves the answer as saved
    from win_engine.analysis.strategy_layer import stale_timing_view
except ImportError:  # pragma: no cover - only on a partial install
    def stale_timing_view(upload_timing):
        return upload_timing


def _with_current_timing(package: object) -> object:
    """A saved package whose posting-time note is labelled when an older method computed it.

    Twenty-six saved runs still held "Wednesday 10 PM - 12 AM, personalized,
    MEDIUM" from the method that could name a slot chance explains. Served
    raw they read as today's advice. ``stale_timing_view`` keeps the saved
    answer as a record under ``saved_result`` and marks it ``stale``.
    """

    if not isinstance(package, dict) or not isinstance(package.get("upload_timing"), dict):
        return package
    return {**package, "upload_timing": stale_timing_view(package["upload_timing"])}


def _gemini_budget(route):
    """One Gemini allowance per request, shared by every call the route makes.

    Without it one package could make dozens of provider requests, retries
    and backup-model attempts included, and run for more than ten minutes.

    The allowance is ``gemini_request_max_calls`` (12 by default). Research
    runs first and stops asking once ``gemini_writer_reserved_calls`` (4) are
    left, which is what the package stage needs: the writer, the writer's one
    repair, the one refinement and the one model review of the final copy.
    A second review (only when the first rejected every title and source-only
    titles took their place) is made when a call is still left; when none is,
    the package says its wording was not verified. AI Shorts does not use
    this wrapper: it holds its planner to 3 calls and its package to 4.
    """

    @functools.wraps(route)
    def budgeted(*args, **kwargs):
        with gemini_client.request_budget():
            return route(*args, **kwargs)

    return budgeted


@router.get("/", response_class=HTMLResponse)
def app_home():
    """The interface: the React build, which routes each page in the browser.

    Built with `npm run build` in `frontend/`. The production bundle is kept in
    the repository because the Python-only Docker image does not run Node; a
    missing bundle is still reported as a clear 404 rather than a 500.
    """
    index = _STATIC_DIR / "app" / "index.html"
    if not index.is_file():
        raise HTTPException(
            status_code=404,
            detail="The frontend has not been built. Run 'npm run build' in frontend/.",
        )
    return FileResponse(index, media_type="text/html")


# One route per page rather than a catch-all, which could answer for an API
# path and turn its 404 into a web page.
for _page in _APP_PAGES:
    router.add_api_route(f"/{_page}", app_home, methods=["GET"], response_class=HTMLResponse, include_in_schema=False)


@router.get("/next", include_in_schema=False)
@router.get("/next/{path:path}", include_in_schema=False)
@router.get("/app", include_in_schema=False)
@router.get("/dashboard_view", include_in_schema=False)
def moved_interface(request: Request, path: str = ""):
    """Old addresses: the interface lived under /next, and the classic dashboard at /app.

    Only a known page is kept, so a crafted path such as /next//evil.example
    cannot turn this into an open redirect. The query string travels along,
    so a sign-in that started before the move still reports its result.
    """
    page = path.split("/", 1)[0]
    target = f"/{page}" if page in _APP_PAGES else "/"
    if request.url.query:
        target += f"?{request.url.query}"
    return RedirectResponse(target, status_code=308)


def _latest_backup_time(database_path: Path) -> str | None:
    """When the newest backup of the database was written, or None.

    The backups folder is read as it is now: a backup the startup migration
    prunes between the listing and its stat is skipped, not a server error
    on the Settings page polling at that moment.
    """
    backup_dir = database_path.resolve().parent / "backups"
    if not backup_dir.is_dir():
        return None
    newest: float | None = None
    for item in backup_dir.glob(f"{database_path.stem}.backup-*.sqlite3"):
        try:
            modified = item.stat().st_mtime
        except OSError:
            continue
        if newest is None or modified > newest:
            newest = modified
    return datetime.fromtimestamp(newest, timezone.utc).isoformat() if newest is not None else None


def _database_status(database_path: str) -> dict[str, object]:
    """The database's state for status pages; a database that cannot open is reported, not raised."""
    try:
        return HistoryStore(database_path).system_status()
    except Exception as exc:
        logger.warning("Database is unavailable: %s", type(exc).__name__)
        return {"database_ok": False, "snapshot_count": None, "analysis_count": None, "error": type(exc).__name__}


@router.get("/health")
def health_check():
    settings = get_settings()
    history = _database_status(settings.database_path)
    # None means no Redis is configured, which is a supported setup rather than a fault.
    cache_ok = probe_cache_backend(settings.redis_url)
    # Research still runs without Redis, just uncached, so a cache outage is reported
    # as degraded and stays HTTP 200 -- the container health check must not restart a
    # process that is serving requests correctly.
    degraded = not history["database_ok"] or cache_ok is False
    return {
        "status": "degraded" if degraded else "ok",
        "app_name": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_environment,
        "uptime_seconds": int(time.time() - _APP_START),
        "database_ok": history["database_ok"],
        "cache_ok": cache_ok,
    }


@router.get("/api/snapshot-collector/status")
def snapshot_collector_status(request: Request):
    collector = getattr(request.app.state, "snapshot_collector", None)
    if collector is None:
        return {"state": "disabled", "enabled": False, "dry_run": False, "running": False}
    return collector.status()


@router.post("/api/snapshot-collector/run")
def run_snapshot_collector(request: Request):
    """Run the collector once, now: whatever is due is collected, as in a scheduled run.

    For an outside scheduler. A hosted machine that sleeps between visits is
    woken at set times and told to collect, instead of trusting a timer that
    does not run while the machine is paused. It spends YouTube quota, so it
    needs the admin token; a run already in progress is not started again.
    """
    _require_admin(request, get_settings())
    collector = getattr(request.app.state, "snapshot_collector", None)
    if collector is None:
        return {"state": "disabled", "planned": [], "counts": {}}
    result = collector.run_once()
    return {"state": result.get("state"), "planned": result.get("planned") or [], "counts": result.get("counts") or {}}


@router.get("/api/cloud-sync/status")
def cloud_sync_status(request: Request):
    service = getattr(request.app.state, "cloud_sync", None)
    if service is None:
        return {"state": "disabled", "enabled": False, "configured": False}
    return service.status()


@router.post("/api/cloud-sync/run")
def run_cloud_sync(request: Request):
    service = getattr(request.app.state, "cloud_sync", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Cloud synchronization is unavailable.")
    return service.run_once()


@router.get("/ready")
def readiness_check(request: Request):
    settings = get_settings()
    _require_admin(request, settings)
    history = _database_status(settings.database_path)
    youtube_keys_present = bool(settings.youtube_api_key_pool)
    ready = history["database_ok"] and youtube_keys_present

    return {
        "status": "ready" if ready else "not_ready",
        "checks": {
            "database": history,
            "youtube_api_keys_present": youtube_keys_present,
        },
    }


@router.get("/meta")
def metadata():
    settings = get_settings()
    return {
        "app_name": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_environment,
    }


# POST, so the cross-site guard and the costly-request budget apply: the check
# calls YouTube and Gemini with the configured keys.
@router.post("/diagnostics")
def diagnostics():
    settings = get_settings()
    research = ResearchService(settings)

    return {**research.diagnostics(), "gemini": gemini_client.diagnostics()}


@router.get("/api/settings/status")
def settings_status(request: Request):
    """Return configuration and local state without exposing any secret value."""
    settings = get_settings()
    database = _database_status(settings.database_path)
    stats = HistoryStore(settings.database_path).record_counts() if database["database_ok"] else {}
    database_path = Path(settings.database_path)
    try:
        database_bytes = database_path.stat().st_size
    except OSError:
        database_bytes = None
    # The channel connection is stored in the database: while that cannot be
    # read, the YouTube state is unknown (null) and the database block says why.
    youtube = YouTubeChannelService(settings).status() if database["database_ok"] else {}
    collector = getattr(request.app.state, "snapshot_collector", None)
    cloud = getattr(request.app.state, "cloud_sync", None)
    return {
        "app": {"name": settings.app_name, "version": settings.app_version, "environment": settings.app_environment},
        "database": {"healthy": bool(database["database_ok"]), "error": database.get("error"),
                     "name": database_path.name, "schema_version": stats.get("schema_version"),
                     "size_bytes": database_bytes, "counts": stats.get("counts"),
                     "last_backup_at": _latest_backup_time(database_path)},
        "providers": {"gemini": _gemini_status(),
                      "youtube_data_api": {"configured": bool(settings.youtube_api_key_pool), "key_count": len(settings.youtube_api_key_pool)},
                      "local_fallback": {"available": True}, "redis": {"configured": bool(settings.redis_url)}},
        # "connected" means a token is stored; Google may still refuse it (a
        # Testing-mode OAuth app's tokens expire after seven days), which
        # reconnect_required and auth_failed_at report.
        "youtube_oauth": {"configured": youtube.get("configured"), "connected": youtube.get("connected"),
                          "reconnect_required": youtube.get("reconnect_required"),
                          "auth_failed_at": youtube.get("auth_failed_at"),
                          "channel_title": (youtube.get("channel") or {}).get("title"),
                          "last_synced_at": (youtube.get("latest_sync") or {}).get("synced_at")},
        "collector": collector.status() if collector else {"state": "disabled", "enabled": False},
        "cloud_sync": cloud.status() if cloud else {"state": "disabled", "enabled": False},
        # Today's YouTube quota use per key slot and the channel; never a key.
        "youtube_quota": quota_status(settings, oauth_connected=youtube.get("connected")),
    }


def _gemini_status() -> dict[str, object]:
    """Gemini's configuration as Settings shows it: the models and the review's thinking level, never a key.

    ``model`` writes the package; ``review_model`` is the model that reviews
    the final copy (the writer's unless WIN_ENGINE_GEMINI_REVIEW_MODEL names
    another) and ``review_thinking_level`` the level it is asked to think at
    (WIN_ENGINE_GEMINI_REVIEW_THINKING_LEVEL; None when unset or when Gemini
    is not configured).
    """

    status = dict(gemini_client.diagnostics())
    level = getattr(gemini_client, "review_thinking_level", None)
    status.setdefault("review_model", status.get("model"))
    status["review_thinking_level"] = level() if callable(level) and status.get("configured") else None
    return status


def _footer_body(footer: dict[str, str | None]) -> dict[str, object]:
    return {"footer": footer["footer"], "updated_at": footer["updated_at"], "max_length": DESCRIPTION_FOOTER_MAX_LENGTH}


@router.get("/api/settings/description-footer")
def get_description_footer():
    """The channel-wide closing lines (music credit, subscribe line, links) added to every copied description."""
    return _footer_body(SettingsStore(HistoryStore(get_settings().database_path)).description_footer())


@router.put("/api/settings/description-footer")
def put_description_footer(payload: DescriptionFooterRequest):
    """Save the footer, already trimmed and made YouTube-safe by the request model; "" clears it."""
    store = SettingsStore(HistoryStore(get_settings().database_path))
    return _footer_body(store.set_description_footer(payload.footer))


def _upload_ready(package: object, database_path: str) -> object:
    """The package with its upload-ready description, from the footer as it is now.

    Joined at response time and never stored, so editing the footer changes
    every package; the quality gate has already checked the generated
    description alone.
    """
    try:
        footer = read_description_footer(HistoryStore(database_path))
    except Exception as exc:  # the store itself could not open; the package still goes out
        logger.warning("The description footer could not be read: %s", type(exc).__name__)
        footer = None
    # The checklist's description item is judged on the upload-ready text, footer included.
    return with_upload_description_checked(with_upload_description(package, footer))


@router.get("/youtube/channel/status")
def youtube_channel_status():
    return YouTubeChannelService(get_settings()).status()


def _host_and_port(netloc: str, default_port: int) -> tuple[str, int] | None:
    """("localhost", 8000) for "LocalHost:8000"; None for a malformed port or IPv6 address."""
    try:
        parts = urlsplit(f"//{netloc}")
        return parts.hostname or "", default_port if parts.port is None else parts.port
    except ValueError:
        return None


@router.get("/youtube/channel/connect")
def connect_youtube_channel(request: Request, return_to: str = "/"):
    settings = get_settings()
    # Google returns to the redirect URI's host. Starting from another name for
    # this machine (localhost vs 127.0.0.1) would put the return cookie on the
    # wrong origin, so the browser moves to the redirect host first.
    redirect = urlsplit(settings.youtube_oauth_redirect_uri)
    # Compared as browsers send Host: lower-cased, without a default port.
    # Comparing the raw text redirected LocalHost:8000 or 127.0.0.1:80 to itself forever.
    default_port = 443 if redirect.scheme == "https" else 80
    here = _host_and_port(request.headers.get("host", ""), default_port)
    if redirect.netloc and here != _host_and_port(redirect.netloc, default_port):
        return RedirectResponse(redirect._replace(path=request.url.path, query=request.url.query).geturl())
    service = YouTubeChannelService(settings)
    try:
        response = RedirectResponse(service.authorization_url())
    except ValueError:
        # A browser followed this link: send it back with a reason, not a JSON error page.
        base = return_to if return_to in _OAUTH_RETURN_PATHS else "/"
        return RedirectResponse(f"{base}?{urlencode({'youtube': 'error', 'reason': 'not_configured'})}")
    # Remember which page started the flow. A connect without a valid
    # return_to clears any earlier choice so the callback cannot reuse it.
    if return_to in _OAUTH_RETURN_PATHS and return_to != "/":
        response.set_cookie(_OAUTH_RETURN_COOKIE, return_to, max_age=600, httponly=True, samesite="lax", path="/")
    else:
        response.delete_cookie(_OAUTH_RETURN_COOKIE, path="/")
    return response


@router.get("/oauth/youtube/callback")
def youtube_oauth_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    return_to = request.cookies.get(_OAUTH_RETURN_COOKIE, "/")
    base = return_to if return_to in _OAUTH_RETURN_PATHS else "/"

    def finish(**params: str) -> RedirectResponse:
        response = RedirectResponse(url=f"{base}?{urlencode(params)}")
        response.delete_cookie(_OAUTH_RETURN_COOKIE, path="/")
        return response

    if error:
        # Google's error codes are short snake_case words; anything else is not echoed.
        return finish(youtube="error", reason=error if _OAUTH_REASON.fullmatch(error) else "unknown")
    try:
        YouTubeChannelService(get_settings()).complete_authorization(code=code, state=state)
    except ChannelConnectError as exc:
        return finish(youtube="error", reason=exc.reason)
    except Exception as exc:
        # Type only: the exception text can carry the token exchange response.
        logger.warning("YouTube authorization could not be completed: %s", type(exc).__name__)
        return finish(youtube="error", reason="connect_failed")
    return finish(youtube="connected")


@router.post("/youtube/channel/refresh")
def refresh_youtube_channel():
    try:
        return YouTubeChannelService(get_settings()).refresh()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/youtube/channel/disconnect")
def disconnect_youtube_channel():
    YouTubeChannelService(get_settings()).disconnect()
    return {"disconnected": True}


def _connected_channel(settings) -> dict[str, object] | None:
    """The connected channel's id and title from the local database, or None.

    Decides whether a package is for the connected channel. A database that
    cannot say reads as "none connected": the package is then written without
    any channel's history, never with the wrong channel's.
    """
    try:
        channel = YouTubeChannelService(settings).status().get("channel")
    except Exception as exc:
        logger.warning("The connected channel could not be read: %s", type(exc).__name__)
        return None
    if not isinstance(channel, dict) or not (channel.get("id") or channel.get("title")):
        return None
    return {"id": channel.get("id"), "title": channel.get("title")}


def _request_channel(settings, target_channel: str) -> dict[str, str]:
    """The brief's channel fields for a request: which channel, and whether it is the connected one."""
    return channel_fields(target_channel, _connected_channel(settings))


@router.post("/analyze", response_model=AnalyzeUploadResponse)
@_gemini_budget
def analyze_script(payload: AnalyzeRequest):
    settings = get_settings()
    # "auto" writes in the video's language. The brief and research need that
    # language itself: as "auto" the brief lost its search words ("tamil") and
    # research its language bias.
    language = payload.video_language if payload.language.strip().lower() == "auto" else payload.language
    channel = _request_channel(settings, payload.target_channel)
    creator_brief = build_creator_brief(
        script=payload.script,
        target_audience=payload.target_audience,
        viewer_promise=payload.viewer_promise,
        unique_angle=payload.unique_angle,
        proof=payload.proof,
        video_format=payload.video_format,
        title_style=payload.title_style,
        thumbnail_idea=payload.thumbnail_idea,
        language=language,
        region=payload.region,
        duration_seconds=payload.duration_seconds,
        exact_quote=payload.exact_quote,
        on_screen_text=payload.on_screen_text,
        voice_over=payload.voice_over,
        visual_requirements=payload.visual_requirements,
        factual_claims=payload.factual_claims,
        claim_restrictions=payload.claim_restrictions,
        creator_intent=payload.creator_intent,
        # The channel's own title rules (analysis.channel_profiles) go to the
        # writer with the creator's constraints, so the candidates suit the channel.
        content_constraints=with_channel_rules(payload.content_constraints, channel, keep_back=payload.keep_back),
        # Research reads the scope from the brief (upload timing), the writer
        # stage reads it for learning examples and titles, and History keeps it.
        channel=channel,
    )
    research = ResearchService(settings)
    research_data = research.gather(
        payload.script,
        region=payload.region,
        primary_language=language,
        creator_brief=creator_brief,
    )

    context = {
        "language": payload.language,
        "video_language": payload.video_language,
        "region": payload.region,
        "audience_type": payload.audience_type,
        "creator_brief": creator_brief,
    }
    package = _upload_ready(generate_seo_suggestions(payload.script, research_data, context=context), settings.database_path)
    # Last step: the same package shaped for the channel it is for. Never stored.
    # A long video gets no Shorts tags and no #shorts from its channel's rules. The stated length
    # decides before the format here, and a request that says neither is a Short.
    short, decided_by = channel_video_format(payload.script, creator_brief)
    return with_channel_package(
        package, payload=payload, channel=channel, settings=settings, short=short, format_decided_by=decided_by,
    )


def _require_admin(request: Request, settings) -> None:
    if settings.app_environment == "development":
        return

    expected = settings.admin_api_token
    if not expected:
        raise HTTPException(status_code=403, detail="This endpoint is disabled until an admin token is configured.")

    provided = request.headers.get("X-Admin-Token", "").strip()
    # Constant-time comparison, so response timing reveals nothing about the token.
    if not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status_code=403, detail="Admin token required for this endpoint.")


@router.get("/api/history")
def get_history_summary():
    settings = get_settings()
    store = HistoryStore(settings.database_path)
    # Both blocks average or list every package saved in this tool, whichever
    # channel it was for; each says so, as the same blocks on a package do.
    scope = runs_scope_fields()
    return {
        "learning": {**store.learning_summary(), **scope},
        "scorecard": {**store.internal_scorecard(), **scope},
        "owned_performance": store.owned_performance_summary(),
        "status": store.system_status(),
    }


@router.get("/api/history/runs")
def get_history_runs(
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=MAX_RECORD_ID),
):
    store = HistoryStore(get_settings().database_path)
    return {
        "runs": store.history_runs(limit=limit, offset=offset),
        "total": store.history_run_count(),
        "limit": limit,
        "offset": offset,
    }


@router.get("/api/history/runs/{run_id}")
def get_history_run(run_id: RecordId):
    store = HistoryStore(get_settings().database_path)
    run = store.history_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Saved package not found.")
    run["linked_video_report"] = store.linked_package_report(run_id, run=run)
    # After the report, which compares the saved package as it was generated.
    # A posting-time note saved under the older method is labelled, never served as current.
    run["package"] = _with_current_timing(_upload_ready(run.get("package"), store.database_path))
    selection = run.get("selected_package")
    if isinstance(selection, dict) and isinstance(selection.get("package"), dict):
        run["selected_package"] = {
            **selection,
            "package": _with_current_timing(_upload_ready(selection["package"], store.database_path)),
        }
    return run


@router.put("/api/history/runs/{run_id}/selection")
def select_history_package(run_id: RecordId, payload: SelectPackageRequest):
    """Persist only a package that exists in the saved generated response."""

    store = HistoryStore(get_settings().database_path)
    try:
        selection = store.select_generated_package(run_id, payload.package_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if selection is None:
        raise HTTPException(status_code=404, detail="Saved package not found.")
    return {"status": "selected", "selection": selection}


# --- Stage G1: Idea backlog and topic opportunity workspace ---

@router.post("/api/ideas", status_code=201)
def create_idea(payload: CreateIdeaRequest):
    store = HistoryStore(get_settings().database_path)
    try:
        idea = store.create_content_idea(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "created", "idea": idea}


@router.get("/api/ideas")
def list_ideas(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=MAX_RECORD_ID),
):
    store = HistoryStore(get_settings().database_path)
    try:
        return store.content_ideas(status=status, limit=limit, offset=offset)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/api/ideas/{idea_id}")
def get_idea(idea_id: RecordId):
    idea = HistoryStore(get_settings().database_path).content_idea(idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Idea not found.")
    return {"idea": _idea_with_current_timing(idea)}


@router.patch("/api/ideas/{idea_id}")
def update_idea(idea_id: RecordId, payload: UpdateIdeaRequest):
    store = HistoryStore(get_settings().database_path)
    try:
        idea = store.update_content_idea(idea_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not idea:
        raise HTTPException(status_code=404, detail="Idea not found.")
    return {"status": "updated", "idea": idea}


@router.post("/api/ideas/{idea_id}/research")
@_gemini_budget
def research_idea(idea_id: RecordId):
    settings = get_settings()
    store = HistoryStore(settings.database_path)
    idea = store.content_idea(idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Idea not found.")
    if idea.get("status") == "archived":
        raise HTTPException(status_code=409, detail="Restore this archived idea before researching it.")
    snapshot = _collect_idea_research(idea, store, settings)
    return {"status": "researched", "snapshot": snapshot, "idea": store.content_idea(idea_id)}


@router.post("/api/ideas/{idea_id}/generate")
@_gemini_budget
def generate_idea_package(idea_id: RecordId, payload: GenerateIdeaRequest):
    settings = get_settings()
    store = HistoryStore(settings.database_path)
    idea = store.content_idea(idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Idea not found.")
    if idea.get("status") in {"archived", "published"}:
        raise HTTPException(status_code=409, detail="Restore or duplicate this completed idea before generating another package.")
    script = idea_script(idea, payload.script)
    channel = _request_channel(settings, payload.target_channel)
    creator_brief = _idea_creator_brief(idea, script, channel=channel)
    latest = idea.get("latest_research") if isinstance(idea.get("latest_research"), dict) else None
    if latest and isinstance(latest.get("evidence"), dict):
        research_data = evidence_to_research(latest["evidence"])
    else:
        _collect_idea_research(idea, store, settings)
        refreshed = store.content_idea(idea_id) or {}
        latest = refreshed.get("latest_research") if isinstance(refreshed.get("latest_research"), dict) else None
        research_data = evidence_to_research((latest or {}).get("evidence") or {})
    research_data["history_store"] = store
    # The snapshot's own posting-time note is never reused. It was computed
    # when the idea was researched (possibly under an older method, on a
    # shorter history, and without knowing the channel), so it is worked out
    # again for this package: from the connected channel's history when the
    # package is for that channel, from none when it is for another.
    research_data["upload_timing"] = upload_timing_for_channel(
        research_data.get("youtube_results") or [],
        region=str(idea.get("region") or "global"),
        creator_brief=creator_brief,
        short_form=is_short_content(script, creator_brief),
        timezone_name=settings.creator_timezone,
        history=None if channel["channel_scope"] == "other" else store,
    )
    context = {
        "language": idea.get("language") or "english",
        "video_language": idea.get("language") or "english",
        "region": idea.get("region") or "global",
        "audience_type": "general",
        "creator_brief": creator_brief,
    }
    analysis = generate_seo_suggestions(script, research_data, context=context)
    run_id = analysis.get("history_run_id")
    if not isinstance(run_id, int):
        raise HTTPException(status_code=500, detail="The generated package was not saved to History.")
    linked = store.attach_content_idea_analysis(idea_id, run_id)
    return {"status": "package_generated", "idea": linked, "analysis": _upload_ready(analysis, settings.database_path)}


def _idea_with_current_timing(idea: dict[str, object]) -> dict[str, object]:
    """An idea whose saved research shows its posting-time note as it may be shown today (see _with_current_timing)."""

    latest = idea.get("latest_research")
    if not isinstance(latest, dict) or not isinstance(latest.get("evidence"), dict):
        return idea
    return {**idea, "latest_research": {**latest, "evidence": _with_current_timing(latest["evidence"])}}


def _idea_creator_brief(
    idea: dict[str, object], script: str, *, channel: dict[str, str] | None = None,
) -> dict[str, object]:
    return build_creator_brief(
        script=script,
        target_audience=str(idea.get("audience_angle") or ""),
        unique_angle=str(idea.get("browse_angle") or idea.get("search_angle") or ""),
        video_format=str(idea.get("format") or ""),
        thumbnail_idea=str(idea.get("visual_or_background") or ""),
        language=str(idea.get("language") or "english"),
        region=str(idea.get("region") or "global"),
        duration_seconds=idea.get("target_duration_seconds"),
        on_screen_text=str(idea.get("on_screen_text") or ""),
        visual_requirements=str(idea.get("visual_or_background") or ""),
        creator_intent=str(idea.get("emotion_or_intent") or ""),
        channel=channel,
    )


def _personal_evidence(store: HistoryStore, video_format: object, language: object) -> dict[str, object]:
    """The creator's own 24h cohort for this format and language.

    A blank or "unknown" value filters nothing (history_store.known_filter): as
    a filter it would match only videos whose format is unknown, which cohorts
    exclude, so the sample was always empty.
    """
    try:
        return store.cohort_analytics(format_filter=video_format, language_filter=language, snapshot_window="24h")
    except ValueError:
        return {"learning_allowed": False, "sample_size": 0, "confidence_label": "Collecting evidence",
                "snapshot_window": "24h", "recommendation": "Not enough personal evidence."}


def _collect_idea_research(idea: dict[str, object], store: HistoryStore, settings) -> dict[str, object]:
    script = idea_script(idea)
    creator_brief = _idea_creator_brief(idea, script)
    research = ResearchService(settings).gather(
        script,
        region=str(idea.get("region") or "global"),
        primary_language=str(idea.get("language") or "english"),
        creator_brief=creator_brief,
    )
    personal = _personal_evidence(store, idea.get("format"), idea.get("language"))
    evidence = build_idea_evidence(research, personal)
    snapshot = store.save_content_idea_research(int(idea["id"]), evidence)
    if not snapshot:
        raise HTTPException(status_code=404, detail="Idea not found.")
    return snapshot


# --- Phase 7 G2: public competitor/outlier watchlist ---

def _public_client(settings):
    return YouTubeClient(settings.youtube_api_key_pool, settings.request_timeout_seconds)

@router.post("/api/watchlist/channels", status_code=201)
def create_watch_channel(payload: CreateWatchChannelRequest):
    settings=get_settings(); metadata=_public_client(settings).get_channel(payload.channel_id, raise_on_error=False)
    if not metadata: raise HTTPException(status_code=400, detail="The public channel could not be resolved with the configured YouTube Data API.")
    try: item=IntelligenceStore(HistoryStore(settings.database_path)).create_channel(metadata,payload.notes)
    except AlreadyWatched as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc
    return {"status":"created","channel":item}

@router.get("/api/watchlist/channels")
def list_watch_channels(state:str|None=None):
    try: items=IntelligenceStore(HistoryStore(get_settings().database_path)).channels(state)
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc
    return {"channels":items,"total":len(items)}

@router.get("/api/watchlist/channels/{item_id}")
def get_watch_channel(item_id:RecordId):
    item=IntelligenceStore(HistoryStore(get_settings().database_path)).channel(item_id)
    if not item: raise HTTPException(status_code=404,detail="Watched channel not found.")
    return {"channel":item}

@router.patch("/api/watchlist/channels/{item_id}")
def update_watch_channel(item_id:RecordId,payload:UpdateWatchRequest):
    try:item=IntelligenceStore(HistoryStore(get_settings().database_path)).update_channel(item_id,payload.model_dump(exclude_unset=True))
    except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from exc
    if not item:raise HTTPException(status_code=404,detail="Watched channel not found.")
    return {"status":"updated","channel":item}

@router.post("/api/watchlist/channels/{item_id}/research")
def research_watch_channel(item_id:RecordId):
    settings=get_settings(); store=IntelligenceStore(HistoryStore(settings.database_path)); item=store.channel(item_id)
    if not item:raise HTTPException(status_code=404,detail="Watched channel not found.")
    client=_public_client(settings); metadata=client.get_channel(item['channel_id'])
    # Checked before listing uploads, so a failed lookup spends no more quota.
    if not metadata:raise HTTPException(status_code=400,detail="Public channel research is unavailable; no snapshot was created.")
    videos=client.list_channel_videos(item['channel_id'],20)
    return {"status":"researched","channel":store.snapshot_channel(item_id,metadata,videos),"observed_videos":len(videos)}

@router.post("/api/watchlist/videos", status_code=201)
def create_watch_video(payload:CreateWatchVideoRequest):
    video_id=_extract_youtube_video_id(payload.video_id)
    if not video_id:raise HTTPException(status_code=422,detail="Enter a valid public YouTube video ID or URL.")
    settings=get_settings(); metadata=_public_client(settings).get_video(video_id)
    if not metadata:raise HTTPException(status_code=400,detail="The public video could not be resolved with the configured YouTube Data API.")
    try:item=IntelligenceStore(HistoryStore(settings.database_path)).create_video(metadata,payload.notes)
    except AlreadyWatched as exc:raise HTTPException(status_code=409,detail=str(exc)) from exc
    except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from exc
    return {"status":"created","video":item}

@router.get("/api/watchlist/videos")
def list_watch_videos(state:str|None=None,q:str=""):
    try:items=IntelligenceStore(HistoryStore(get_settings().database_path)).videos(state,q[:200])
    except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from exc
    return {"videos":items,"total":len(items)}

@router.get("/api/watchlist/videos/{item_id}")
def get_watch_video(item_id:RecordId):
    item=IntelligenceStore(HistoryStore(get_settings().database_path)).video(item_id)
    if not item:raise HTTPException(status_code=404,detail="Watched video not found.")
    return {"video":item}

@router.patch("/api/watchlist/videos/{item_id}")
def update_watch_video(item_id:RecordId,payload:UpdateWatchRequest):
    try:item=IntelligenceStore(HistoryStore(get_settings().database_path)).update_video(item_id,payload.model_dump(exclude_unset=True))
    except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from exc
    if not item:raise HTTPException(status_code=404,detail="Watched video not found.")
    return {"status":"updated","video":item}

@router.post("/api/watchlist/videos/{item_id}/research")
def research_watch_video(item_id:RecordId):
    settings=get_settings(); store=IntelligenceStore(HistoryStore(settings.database_path)); item=store.video(item_id)
    if not item:raise HTTPException(status_code=404,detail="Watched video not found.")
    metadata=_public_client(settings).get_video(item['video_id'])
    if not metadata:raise HTTPException(status_code=400,detail="Public video research is unavailable; no snapshot was created.")
    return {"status":"researched","video":store.upsert_video(metadata,watchlist_channel_id=item.get('watchlist_channel_id'),snapshot=True)}

@router.post("/api/watchlist/videos/{item_id}/analyze-outlier")
def analyze_watch_video_outlier(item_id:RecordId):
    store=IntelligenceStore(HistoryStore(get_settings().database_path))
    try:analysis=store.analyze_outlier(item_id)
    except KeyError as exc:raise HTTPException(status_code=404,detail="Watched video not found.") from exc
    return {"status":"analyzed","analysis":analysis,"video":store.video(item_id)}


# --- Phase 7 G5: honest topic-demand explorer ---

def _topic_brief(topic:str,values:dict[str,object],*,channel:dict[str,str]|None=None)->dict[str,object]:
    """A creator brief for a bare demand topic: its format, language, region and audience, and the channel when one is stated."""
    return build_creator_brief(script=topic,video_format=str(values.get('format') or ''),language=str(values.get('language') or 'english'),region=str(values.get('region') or 'global'),target_audience=str(values.get('audience_context') or ''),channel=channel)

def _run_demand(values:dict[str,object],idea:dict[str,object]|None=None):
    settings=get_settings(); history=HistoryStore(settings.database_path); intelligence=IntelligenceStore(history)
    topic=str(values.get('topic') or '').strip(); brief=_topic_brief(topic,values)
    # Demand reads only the public results, so nothing else is fetched or generated.
    research=ResearchService(settings).gather(topic,region=str(values.get('region') or 'global'),primary_language=str(values.get('language') or 'english'),creator_brief=brief,results_only=True)
    personal=_personal_evidence(history,values.get('format'),values.get('language'))
    classification,evidence=analyze_demand(topic,research,intelligence.videos(state='active'),personal)
    fingerprint=idea_fingerprint(idea) if idea else None
    return intelligence.save_demand(values,classification,evidence,fingerprint)

@router.post("/api/demand/research",status_code=201)
def create_demand_research(payload:DemandResearchRequest):
    return {"status":"researched","research":_run_demand(payload.model_dump())}

@router.get("/api/demand/research")
def list_demand_research(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=MAX_RECORD_ID),
    idea_id: int | None = Query(default=None, ge=1, le=MAX_RECORD_ID),
):
    return IntelligenceStore(HistoryStore(get_settings().database_path)).demands(limit,offset,idea_id)

@router.get("/api/demand/research/{research_id}")
def get_demand_research(research_id:RecordId):
    item=IntelligenceStore(HistoryStore(get_settings().database_path)).demand(research_id)
    if not item:raise HTTPException(status_code=404,detail="Demand research snapshot not found.")
    return {"research":item}

@router.post("/api/ideas/{idea_id}/demand-research",status_code=201)
def create_idea_demand_research(idea_id:RecordId):
    idea=HistoryStore(get_settings().database_path).content_idea(idea_id)
    if not idea:raise HTTPException(status_code=404,detail="Idea not found.")
    if idea.get('status')=="archived":raise HTTPException(status_code=409,detail="Restore this archived idea before researching it.")
    values={"idea_id":idea_id,"topic":idea['topic'],"language":idea.get('language'),"format":idea.get('format'),"region":idea.get('region'),"audience_context":idea.get('audience_angle')}
    return {"status":"researched","research":_run_demand(values,idea)}

@router.post("/api/demand/research/{research_id}/generate")
@_gemini_budget
def generate_from_demand(research_id:RecordId,payload:GenerateFromDemandRequest|None=None):
    # The body is optional: without one the package is for the connected channel, as before.
    target_channel=payload.target_channel if payload else ""
    settings=get_settings(); history=HistoryStore(settings.database_path); intelligence=IntelligenceStore(history); item=intelligence.demand(research_id)
    if not item:raise HTTPException(status_code=404,detail="Demand research snapshot not found.")
    if item.get('idea_id'):
        idea=history.content_idea(int(item['idea_id']))
        if not idea:raise HTTPException(status_code=409,detail="The related idea is unavailable.")
        generated=generate_idea_package(int(item['idea_id']),GenerateIdeaRequest(target_channel=target_channel))
        return {"status":"package_generated","analysis":generated["analysis"],"idea":generated["idea"],"demand_research_id":research_id}
    evidence=item.get('evidence') or {}; research={"youtube_results":evidence.get('public_results') or [],"top_opportunities":[],"keyword_signals":[],"entity_signals":[],"upload_timing":{},"thumbnail_intelligence":{},"research_queries":[],"research_decision":{},"research_warnings":[],"cache_policy":"demand-research-snapshot","history_store":history}
    brief=_topic_brief(item['topic'],item,channel=_request_channel(settings,target_channel))
    analysis=generate_seo_suggestions(item['topic'],research,context={"language":item.get('language') or 'english',"video_language":item.get('language') or 'english',"region":item.get('region') or 'global',"audience_type":'general',"creator_brief":brief})
    return {"status":"package_generated","analysis":_upload_ready(analysis,get_settings().database_path),"demand_research_id":research_id}


@router.post("/api/reset-database")
def reset_database(request: Request):
    settings = get_settings()
    _require_admin(request, settings)
    cloud = getattr(request.app.state, "cloud_sync", None)
    if cloud and cloud.status().get("enabled"):
        # The next pull would bring every synced package back, while ideas,
        # audits and experiments stayed deleted: a reset that half happened.
        raise HTTPException(
            status_code=409,
            detail="Cloud sync is on, so the next sync would restore the packages. Turn cloud sync off first, "
                   "or delete packages in History to remove them on every device.",
        )
    HistoryStore(settings.database_path).reset_database()
    return {"status": "cleared", "message": "All local records were deleted. The YouTube channel connection was kept."}


# --- Stage A: Published Video Linking Endpoints ---

@router.post("/api/history/runs/{run_id}/link-video")
def link_published_video(run_id: RecordId, payload: LinkVideoRequest):
    settings = get_settings()
    store = HistoryStore(settings.database_path)
    run = store.history_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Saved SEO package not found.")

    clean_vid = _extract_youtube_video_id(payload.youtube_video_id)
    if not clean_vid:
        raise HTTPException(status_code=422, detail="Enter a valid 11-character YouTube video ID or video URL.")
    if not payload.replace_existing_evidence:
        # Ask first: the confirmed request would otherwise pay for the lookup again.
        store.check_relink(run_id, clean_vid)
    service = YouTubeChannelService(settings)
    try:
        channel_connected = bool(service.status().get("connected"))
        owned_video = service.verify_owned_video(clean_vid) if channel_connected else service.verify_public_video(clean_vid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    verified_now = bool(owned_video.get("ownership_verified") and owned_video.get("channel_id"))
    # The owner's own YouTube record is the authority on when it was published.
    youtube_published_at = owned_video.get("published_at")
    pub_at = youtube_published_at if verified_now and youtube_published_at else (payload.published_at or youtube_published_at)
    if not pub_at:
        raise HTTPException(status_code=400, detail="YouTube did not return a publication time. Enter it manually or connect the owning channel.")
    saved_package = run.get("package") if isinstance(run.get("package"), dict) else {}
    saved_selection = run.get("selected_package") if isinstance(run.get("selected_package"), dict) else {}
    selected_package = saved_selection.get("package") if isinstance(saved_selection.get("package"), dict) else {}
    saved_brief = saved_package.get("creator_brief") if isinstance(saved_package.get("creator_brief"), dict) else {}
    selected_title = payload.selected_title or selected_package.get("title") or saved_package.get("title") or run.get("title")
    selected_description = payload.selected_description or selected_package.get("description") or saved_package.get("description")
    selected_tags = payload.selected_tags or selected_package.get("tags") or saved_package.get("tags") or []
    selected_hashtags = payload.selected_hashtags or selected_package.get("hashtags") or saved_package.get("hashtags") or []
    format_value = payload.format or saved_brief.get("video_format") or run.get("content_angle")
    language_value = payload.language or saved_brief.get("language")
    region_value = payload.region or saved_brief.get("region")
    # A video linked to another package moves here, with its evidence.
    moved_from_run_id = store.linked_run_for_video(clean_vid)
    if moved_from_run_id == run_id:
        moved_from_run_id = None
    link_id = store.link_published_video(
        analysis_run_id=run_id,
        youtube_video_id=clean_vid,
        published_at=pub_at,
        selected_title=str(selected_title) if selected_title else None,
        selected_thumbnail_package=payload.selected_thumbnail_package or selected_package.get("package_id"),
        selected_description=str(selected_description) if selected_description else None,
        selected_tags_json=json.dumps(selected_tags),
        selected_hashtags_json=json.dumps(selected_hashtags),
        format_val=str(format_value) if format_value else None,
        language=str(language_value) if language_value else None,
        region=str(region_value) if region_value else None,
        notes=payload.notes,
        ownership_state="verified" if verified_now else "unverified",
        ownership_verified=verified_now,
        verified_channel_id=str(owned_video.get("channel_id") or "") if verified_now else None,
        ownership_verified_at=datetime.now(timezone.utc).isoformat() if verified_now else None,
        replace_existing_evidence=payload.replace_existing_evidence,
    )
    store.update_linked_video_metadata(link_id, owned_video)
    # A relink without a connected channel keeps an ownership check that
    # already succeeded, so report what is stored rather than this call alone.
    link = store.published_video_link(link_id) or {}
    ownership_verified = bool(link.get("ownership_verified"))
    refresh_warning = None
    if ownership_verified:
        try:
            service.refresh_linked_video_performance(link)
        except Exception as exc:
            logger.warning("Refresh after linking failed: %s", type(exc).__name__)
            reason = str(exc) if isinstance(exc, (ValueError, YouTubeUnavailable)) else "use Refresh data to try again."
            refresh_warning = "The package was linked, but live analytics could not be refreshed yet: " + reason

    return {
        "status": "linked",
        "link_id": link_id,
        "analysis_run_id": run_id,
        "youtube_video_id": clean_vid,
        "published_at": link.get("published_at") or pub_at,
        "ownership_verified": ownership_verified,
        "ownership_state": "verified" if ownership_verified else "unverified",
        "moved_from_run_id": moved_from_run_id,
        "ownership_message": (
            (
                f"This video was linked to saved package #{moved_from_run_id} and is now linked to this one, "
                "with the evidence collected for it. " if moved_from_run_id else ""
            ) + (
                "Ownership verified against the connected YouTube channel."
                if ownership_verified else
                "Video linked as unverified. Connect the owning YouTube channel before analytics or learning uses this video."
            )
        ),
        "refresh_warning": refresh_warning,
        "report": store.linked_package_report(run_id),
    }


def _delete_sync_result(request: Request) -> dict:
    """Queue the cloud deletion without making the request wait for a push and pull."""
    cloud = getattr(request.app.state, "cloud_sync", None)
    return cloud.request_run() if cloud else {"state": "disabled", "counts": {}, "run_requested": False}


@router.delete("/api/history/runs/{run_id}")
def delete_history_run(run_id: RecordId, request: Request):
    store = HistoryStore(get_settings().database_path)
    if not store.delete_analysis_run(run_id):
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    return {"status": "deleted", "run_id": run_id, "cloud_sync": _delete_sync_result(request)}


@router.delete("/api/history/runs")
def delete_history_runs(payload: DeleteHistoryRunsRequest, request: Request):
    store = HistoryStore(get_settings().database_path)
    deleted = store.delete_analysis_runs(payload.run_ids)
    if not deleted:
        raise HTTPException(status_code=404, detail="One or more saved packages were not found; nothing was deleted.")
    return {"status": "deleted", "deleted_run_ids": deleted, "deleted_count": len(deleted),
            "cloud_sync": _delete_sync_result(request)}


# --- AI Shorts: Google Flow prompts and a lean package from a quote ---

@router.post("/api/ai-shorts/generate")
def generate_ai_short_plan(payload: AiShortsGenerateRequest):
    """From a quote alone: Flow prompts per eight-second part and a lean Shorts package, saved to History.

    No YouTube Data API call is made; the package's tags are checked against free
    YouTube search suggestions. Gemini is held to seven calls, three for the planner
    and four for the package (the fourth is the model review of the final copy),
    by the service's own per-stage budgets;
    the shared `_gemini_budget` wrapper is deliberately not applied here, since
    a nested budget would replace those caps with the general allowance. The
    path ends in "/generate", so the stricter rate limit for quota-spending
    requests applies.
    """
    settings = get_settings()
    store = HistoryStore(settings.database_path)
    # Which channel the Short is for, handed over once the generator takes it
    # (``channel``: the brief's channel fields). Asked of the function itself,
    # so a build without the keyword is still called the way it expects.
    channel_options: dict[str, object] = {}
    if "channel" in inspect.signature(generate_ai_short).parameters:
        channel_options["channel"] = _request_channel(settings, payload.target_channel)
    try:
        plan = generate_ai_short(
            store,
            quote=payload.quote,
            language=payload.language,
            parts=payload.parts,
            mood_hint=payload.mood_hint,
            region=payload.region,
            deadline_seconds=settings.gemini_request_deadline_seconds,
            **channel_options,
        )
    except QuoteRefused as exc:
        # Only the planner's verdict on the quote; any other error is the server's.
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**plan, "package": _upload_ready(plan.get("package"), settings.database_path)}


@router.get("/api/ai-shorts/plans")
def list_ai_short_plans(limit: int = Query(default=20, ge=1, le=100)):
    return {"plans": AiShortsStore(HistoryStore(get_settings().database_path)).plans(limit)}


@router.get("/api/ai-shorts/plans/{plan_id}")
def get_ai_short_plan(plan_id: RecordId):
    store = HistoryStore(get_settings().database_path)
    plan = AiShortsStore(store).plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="AI Shorts plan not found.")
    # The Flow steps and cautions are help about Flow and YouTube, not part of
    # the plan, so a saved plan shows today's wording instead of the wording it
    # was saved with (Flow's plans, credits and labels change).
    parts = plan.get("parts")
    if isinstance(parts, int) and not isinstance(parts, bool) and 1 <= parts <= MAX_PARTS:
        plan["flow_steps"] = flow_steps(parts)
        plan["cautions"] = cautions(parts)
    plan["package"] = _with_current_timing(_upload_ready(plan.get("package"), store.database_path))
    return plan


@router.delete("/api/ai-shorts/plans/{plan_id}", status_code=204, response_class=Response)
def delete_ai_short_plan(plan_id: RecordId, request: Request):
    """Delete the plan and its History run; the run's cloud tombstone is queued as for any deletion."""
    store = HistoryStore(get_settings().database_path)
    if not AiShortsStore(store).delete_plan(plan_id):
        raise HTTPException(status_code=404, detail="AI Shorts plan not found.")
    _delete_sync_result(request)
    return Response(status_code=204)


@router.get("/api/published-videos")
def get_published_video_links():
    store = HistoryStore(get_settings().database_path)
    links = store.published_video_links_list()
    return {"links": links, "total": len(links)}


@router.get("/api/published-videos/{link_id}/snapshots")
def get_published_video_snapshots(link_id: RecordId):
    store = HistoryStore(get_settings().database_path)
    link = store.published_video_link(link_id)
    if not link:
        raise HTTPException(status_code=404, detail="Published video link not found.")
    return {"link": link, "snapshots": store.performance_snapshots(link["youtube_video_id"])}


@router.post("/api/published-videos/{link_id}/refresh")
def refresh_published_video(link_id: RecordId, payload: RefreshPublishedVideoRequest | None = None):
    # No body refreshes as before; {"retry_failed_windows": true} also tries
    # once more the windows whose attempts are used up. The public fallback
    # (not connected, or OAuth failed) collects no named windows, so the flag
    # has no effect there; its response says oauth_fallback.
    retry_failed_windows = bool(payload and payload.retry_failed_windows)
    settings = get_settings()
    store = HistoryStore(settings.database_path)
    link = store.published_video_link(link_id)
    if not link:
        raise HTTPException(status_code=404, detail="Published video link not found.")
    service = YouTubeChannelService(settings)
    try:
        if service.status().get("connected"):
            try:
                refreshed = service.refresh_linked_video_performance(link, force=retry_failed_windows)
            except ValueError:
                raise
            except Exception:
                refreshed = service.refresh_linked_video_public(link)
                refreshed["oauth_fallback"] = True
        else:
            refreshed = service.refresh_linked_video_public(link)
            refreshed["oauth_fallback"] = True
        refreshed["report"] = store.linked_package_report(int(link["analysis_run_id"]))
        return refreshed
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/api/published-videos/{link_id}")
def update_published_video_link(link_id: RecordId, payload: UpdatePublishedVideoRequest):
    store = HistoryStore(get_settings().database_path)
    success = store.update_published_video_link(
        link_id=link_id,
        selected_title=payload.selected_title,
        selected_thumbnail_package=payload.selected_thumbnail_package,
        selected_description=payload.selected_description,
        notes=payload.notes,
    )
    if not success:
        raise HTTPException(status_code=404, detail="Published video link not found.")
    return {"status": "updated", "link_id": link_id}


@router.patch("/api/published-videos/{link_id}/comparable-metadata")
def update_comparable_metadata(link_id: RecordId, payload: ComparableMetadataRequest):
    store = HistoryStore(get_settings().database_path)
    try:
        result = store.update_comparable_metadata(link_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Published video link not found.")
    return {"status": "updated", "link_id": link_id, "comparable_metadata": result}


@router.post("/api/published-videos/{link_id}/retention-probe")
def probe_published_video_retention(link_id: RecordId):
    """One YouTube Analytics request for the video's retention curve; nothing is stored."""
    settings = get_settings()
    store = HistoryStore(settings.database_path)
    link = store.published_video_link(link_id)
    if not link:
        raise HTTPException(status_code=404, detail="Published video link not found.")
    result = YouTubeChannelService(settings).probe_retention_curve(link)
    run = store.history_run(int(link.get("analysis_run_id") or 0)) or {}
    package = run.get("package") if isinstance(run.get("package"), dict) else {}
    seconds = duration_seconds((link.get("youtube_metadata") or {}).get("duration"))
    result["duration_seconds"] = seconds
    result["observations"] = curve_observations(
        result.get("points") or [], duration_seconds=seconds,
        chapters=package.get("chapters") if isinstance(package.get("chapters"), list) else [],
        short=run_is_short(run, link),
    ) if result.get("status") == "available" else None
    return result


# --- YouTube Studio title/thumbnail tests (record-only; YouTube runs them) ---

@router.get("/api/history/runs/{run_id}/studio-tests")
def get_studio_tests(run_id: RecordId):
    overview = StudioTestStore(HistoryStore(get_settings().database_path)).overview(run_id)
    if overview is None:
        raise HTTPException(status_code=404, detail="Saved SEO package not found.")
    return overview


@router.post("/api/history/runs/{run_id}/studio-tests", status_code=201)
def create_studio_test(run_id: RecordId, payload: CreateStudioTestRequest):
    try:
        test = StudioTestStore(HistoryStore(get_settings().database_path)).create(run_id, payload.package_ids, payload.notes)
    except StudioTestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if test is None:
        raise HTTPException(status_code=404, detail="Saved SEO package not found.")
    return test


@router.patch("/api/studio-tests/{test_id}")
def update_studio_test(test_id: RecordId, payload: UpdateStudioTestRequest):
    try:
        test = StudioTestStore(HistoryStore(get_settings().database_path)).update(test_id, payload.model_dump(exclude_unset=True))
    except StudioTestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if test is None:
        raise HTTPException(status_code=404, detail="Studio test not found.")
    return test


# --- Stage C: Cohort Evidence Endpoints ---

@router.get("/api/learning/cohorts")
def get_cohort_analytics(
    format: str | None = None,
    language: str | None = None,
    duration_bucket: str | None = None,
    topic_category: str | None = None,
    window: str = "24h",
    traffic_source: str | None = None,
):
    """A cohort of verified videos; without a format and a language, the pooled one and its parts.

    Generation compares a video only with one format and language, so a pooled
    cohort says whether it mixes them (cohort_scope) and lists each format and
    language's own cohort beside it rather than presenting the pool as one.
    """
    from win_engine.feedback.history_store import comparable_format, format_filter_values, known_filter

    store = HistoryStore(get_settings().database_path)
    filters = {
        "duration_bucket_filter": duration_bucket, "topic_category_filter": topic_category,
        "snapshot_window": window, "traffic_source_filter": traffic_source,
    }
    try:
        pooled = store.cohort_analytics(format_filter=format, language_filter=language, **filters)
        if known_filter(format) and known_filter(language):
            return {**pooled, "cohort_scope": "single"}
        # One cohort per stored format, because generation filters by the format
        # the brief names: a tutorial is compared only with tutorials. Only the
        # "long_form" format (the Other option) selects every long-form kind.
        pairs: set[tuple[str, str]] = set()
        for link in store.published_video_links_list():
            labels = link.get("comparable_metadata") or {}
            link_format = comparable_format(labels.get("format"))
            link_language = known_filter(labels.get("language"))
            if link_format and link_language:
                pairs.add((
                    format if known_filter(format) else link_format,
                    language if known_filter(language) else link_language,
                ))
        by_pair = {
            pair: store.cohort_analytics(format_filter=pair[0], language_filter=pair[1], **filters)
            for pair in sorted(pairs)
        }
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # A "long_form" cohort also holds the other long-form kinds' videos, so only
    # the videos stored as "long_form" are its own. A pair with none of its own
    # is left out: three tutorials beside one ineligible "long_form" link would
    # otherwise be listed twice and read as two formats.
    long_form_kinds = format_filter_values("long_form") or frozenset()
    own_sizes: dict[tuple[str, str], int] = {}
    for (pair_format, pair_language), cohort in by_pair.items():
        own = cohort["sample_size"]
        if pair_format == "long_form" and not known_filter(format):
            for (other_format, other_language), other in by_pair.items():
                if other_language == pair_language and other_format in long_form_kinds and other_format != "long_form":
                    own -= other["sample_size"]
        own_sizes[(pair_format, pair_language)] = own
    cohorts = sorted(
        ({**by_pair[pair], "cohort_scope": "single"} for pair, own in own_sizes.items() if own > 0),
        key=lambda cohort: -cohort["sample_size"],
    )
    scope = "mixed" if len(cohorts) > 1 else "single"
    return {**pooled, "cohort_scope": scope, "cohorts": cohorts}


@router.get("/api/opportunity-score/calibration")
def get_opportunity_score_calibration(window: str | None = None):
    """Whether past Opportunity Scores went with more views in comparable videos: an association only."""
    store = HistoryStore(get_settings().database_path)
    try:
        return opportunity_score_calibration(store, snapshot_window=window)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# --- Stage D: Package Experiments Endpoints ---

@router.post("/api/experiments")
def record_experiment(payload: RecordExperimentRequest):
    store = HistoryStore(get_settings().database_path)
    if not store.latest_performance_snapshot(payload.youtube_video_id):
        raise HTTPException(status_code=400, detail="Refresh this linked video before recording an experiment so its baseline is preserved.")
    exp_id = store.record_package_experiment(
        youtube_video_id=payload.youtube_video_id,
        old_title=payload.old_title,
        new_title=payload.new_title,
        old_thumbnail=payload.old_thumbnail,
        new_thumbnail=payload.new_thumbnail,
        reason=payload.reason,
        # What the video showed before the change: its current count, or its
        # best completed window when no current count was ever refreshed.
        performance_before_json=json.dumps(
            payload.performance_before
            or store.current_performance_snapshot(payload.youtube_video_id)
            or store.latest_performance_snapshot(payload.youtube_video_id)
        ),
    )
    return {"status": "recorded", "experiment_id": exp_id}


@router.get("/api/experiments/{youtube_video_id}")
def get_experiments(youtube_video_id: str):
    store = HistoryStore(get_settings().database_path)
    experiments = store.get_package_experiments(youtube_video_id)
    return {"experiments": experiments, "count": len(experiments)}


# --- Phase 8 / G3: Published Video Audit ---

@router.get("/api/audits")
def list_published_audits(evidence_state: str | None = None, audit_state: str | None = None):
    store = AuditExperimentStore(HistoryStore(get_settings().database_path))
    candidates = store.audit_candidates(evidence_state=evidence_state, audit_state=audit_state)
    return {"candidates": candidates, "total": len(candidates)}


@router.get("/api/audits/{link_id}")
def get_published_audit(link_id: RecordId, audit_id: int | None = Query(default=None, ge=1, le=MAX_RECORD_ID)):
    store = AuditExperimentStore(HistoryStore(get_settings().database_path))
    if not store.history.published_video_link(link_id):
        raise HTTPException(status_code=404, detail="Published video link not found.")
    audit = store.audit(link_id, audit_id)
    return {"audit": audit, "versions": store.audit_versions(link_id), "status": "available" if audit else "not_run"}


@router.post("/api/audits/{link_id}/refresh", status_code=201)
def refresh_published_audit(link_id: RecordId, payload: RefreshPublishedVideoRequest | None = None):
    # The same optional body as a linked video's refresh.
    retry_failed_windows = bool(payload and payload.retry_failed_windows)
    settings = get_settings()
    history = HistoryStore(settings.database_path)
    link = history.published_video_link(link_id)
    if not link:
        raise HTTPException(status_code=404, detail="Published video link not found.")
    try:
        video_refresh = YouTubeChannelService(settings).refresh_linked_video_performance(
            link, force=retry_failed_windows
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store = AuditExperimentStore(history)
    audit = store.refresh_audit(link_id)
    if not audit:
        raise HTTPException(status_code=404, detail="Published video link or saved analysis was not found.")
    return {
        "status": "audited", "audit": audit, "versions": store.audit_versions(link_id),
        "video_refresh": video_refresh,
    }


@router.get("/api/audits/{link_id}/findings")
def get_published_audit_findings(link_id: RecordId):
    audit = AuditExperimentStore(HistoryStore(get_settings().database_path)).audit(link_id)
    if not audit:
        raise HTTPException(status_code=404, detail="Run the published-video audit first.")
    return {"audit_id": audit["id"], "summary": audit["summary"], "findings": audit["findings"]}


@router.get("/api/audits/{link_id}/evidence")
def get_published_audit_evidence(link_id: RecordId):
    audit = AuditExperimentStore(HistoryStore(get_settings().database_path)).audit(link_id)
    if not audit:
        raise HTTPException(status_code=404, detail="Run the published-video audit first.")
    return {"audit_id": audit["id"], "evidence": audit["evidence"], "observed_performance": audit["observed_performance"], "limitations": audit["limitations"]}


# --- Phase 8 / G4: Structured Experiment Center ---

@router.post("/api/experiment-center/experiments", status_code=201)
def create_structured_experiment(payload: CreateStructuredExperimentRequest):
    item = AuditExperimentStore(HistoryStore(get_settings().database_path)).create_experiment(payload.model_dump())
    return {"status": "created", "experiment": item}


@router.get("/api/experiment-center/experiments")
def list_structured_experiments(status: str | None = None, mode: str | None = None):
    if status and status not in get_args(ExperimentStatus):
        raise HTTPException(status_code=422, detail="Invalid experiment status filter.")
    if mode and mode not in get_args(ExperimentMode):
        raise HTTPException(status_code=422, detail="Invalid experiment mode filter.")
    items = AuditExperimentStore(HistoryStore(get_settings().database_path)).experiments(status=status, mode=mode)
    return {"experiments": items, "total": len(items)}


@router.get("/api/experiment-center/experiments/{experiment_id}")
def get_structured_experiment(experiment_id: RecordId):
    store = AuditExperimentStore(HistoryStore(get_settings().database_path))
    item = store.experiment(experiment_id)
    if not item:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return {"experiment": item, "result_versions": store.result_versions(experiment_id)}


@router.patch("/api/experiment-center/experiments/{experiment_id}")
def update_structured_experiment(experiment_id: RecordId, payload: UpdateStructuredExperimentRequest):
    store = AuditExperimentStore(HistoryStore(get_settings().database_path))
    try:
        item = store.update_experiment(experiment_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not item:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return {"status": "updated", "experiment": item}


@router.post("/api/experiment-center/experiments/{experiment_id}/assignments", status_code=201)
def assign_structured_experiment_video(experiment_id: RecordId, payload: AssignExperimentVideoRequest):
    settings = get_settings()
    channel = YouTubeChannelService(settings).connected_channel_id()
    if not channel:
        raise HTTPException(status_code=409, detail="Connect the YouTube channel before assigning experiment videos.")
    store = AuditExperimentStore(HistoryStore(settings.database_path))
    try:
        item = store.assign_video(
            experiment_id,
            payload.published_video_link_id,
            payload.role,
            payload.notes,
            connected_channel_id=str(channel),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "assigned", "experiment": item}


@router.delete("/api/experiment-center/experiments/{experiment_id}/assignments/{assignment_id}")
def remove_structured_experiment_assignment(experiment_id: RecordId, assignment_id: RecordId):
    store = AuditExperimentStore(HistoryStore(get_settings().database_path))
    try:
        removed = store.remove_assignment(experiment_id, assignment_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Experiment assignment not found.")
    return {"status": "removed", "assignment_id": assignment_id}


@router.post("/api/experiment-center/experiments/{experiment_id}/compare", status_code=201)
def compare_structured_experiment(experiment_id: RecordId):
    settings = get_settings()
    channel = YouTubeChannelService(settings).connected_channel_id()
    if not channel:
        raise HTTPException(status_code=409, detail="Connect the YouTube channel before comparing experiment results.")
    store = AuditExperimentStore(HistoryStore(settings.database_path))
    try:
        result = store.refresh_experiment_result(experiment_id, connected_channel_id=str(channel))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return {"status": "compared", "result": result, "experiment": store.experiment(experiment_id)}


_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_YOUTUBE_HOSTS = frozenset({"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"})


def _extract_youtube_video_id(value: str) -> str | None:
    """An 11-character video ID, alone or in a YouTube URL; anything else is None.

    Only YouTube hosts count, and a longer ID is refused rather than cut to 11.
    """
    candidate = value.strip()
    if _VIDEO_ID.fullmatch(candidate):
        return candidate
    try:
        parts = urlsplit(candidate if "://" in candidate else f"https://{candidate}")
    except ValueError:  # a stray "[" or "]" reads as a malformed IPv6 host
        return None
    host = (parts.hostname or "").lower().removeprefix("www.")
    if host == "youtu.be":
        match = re.fullmatch(r"/([A-Za-z0-9_-]{11})/?", parts.path)
        return match.group(1) if match else None
    if host not in _YOUTUBE_HOSTS:
        return None
    video_id = parse_qs(parts.query).get("v", [""])[0]
    if _VIDEO_ID.fullmatch(video_id):
        return video_id
    match = re.fullmatch(r"/(?:shorts|embed|live|v)/([A-Za-z0-9_-]{11})/?", parts.path)
    return match.group(1) if match else None
