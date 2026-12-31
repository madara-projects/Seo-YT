"""Persistence and orchestration for Phase 8 audits and structured experiments."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from win_engine.analysis.audit_experiment import AUDIT_RULE_VERSION, EXPERIMENT_RULE_VERSION, build_published_audit, compare_experiment
from win_engine.feedback.evidence_policy import EARLY_SIGNAL_MIN_SAMPLES, mature_snapshot
from win_engine.feedback.history_store import HistoryStore
from win_engine.feedback.settings_store import read_description_footer


STATUS_TRANSITIONS = {
    "draft": {"planned", "cancelled"}, "planned": {"active", "paused", "cancelled"},
    "active": {"paused", "completed", "inconclusive", "cancelled"},
    "paused": {"active", "completed", "inconclusive", "cancelled"},
    "completed": set(), "cancelled": set(), "inconclusive": set(),
}
# Results collected under a hypothesis belong to it, so it can change only before the experiment runs.
HYPOTHESIS_EDITABLE_STATUSES = {"draft", "planned"}
# A closed experiment's videos and recorded results are final.
CLOSED_STATUSES = {status for status, allowed in STATUS_TRANSITIONS.items() if not allowed}


class AuditExperimentStore:
    def __init__(self, history: HistoryStore):
        self.history = history

    def audit_candidates(self, *, evidence_state: str | None = None, audit_state: str | None = None) -> list[dict[str, Any]]:
        with self.history._connect() as connection:
            audit_rows = connection.execute(
                """SELECT a.published_video_link_id, a.id, a.captured_at, a.summary_state
                   FROM published_video_audits a WHERE a.id = (
                       SELECT x.id FROM published_video_audits x
                       WHERE x.published_video_link_id=a.published_video_link_id
                       ORDER BY x.captured_at DESC,x.id DESC LIMIT 1)"""
            ).fetchall()
            idea_rows = connection.execute("SELECT published_video_link_id,id,topic FROM content_ideas WHERE published_video_link_id IS NOT NULL").fetchall()
            # Only whether a selection exists matters here. Reading them in one
            # query replaces a connection per linked video, which made the list slow.
            selected_runs = {int(row[0]) for row in connection.execute("SELECT DISTINCT analysis_run_id FROM analysis_package_selections").fetchall()}
            # The state comes from every snapshot, not the newest row: a failed
            # retry is not a completed window, and a later current-count refresh
            # does not undo one.
            observed_videos = {row[0] for row in connection.execute("SELECT DISTINCT youtube_video_id FROM video_performance_snapshots WHERE views IS NOT NULL").fetchall()}
            completed_rows = connection.execute(
                "SELECT youtube_video_id,snapshot_window,snapshot_status,completed_at,views FROM video_performance_snapshots WHERE snapshot_status='complete'"
            ).fetchall()
        mature_videos = {row[0] for row in completed_rows if mature_snapshot({"snapshot_window": row[1], "snapshot_status": row[2], "completed_at": row[3], "views": row[4]})}
        audits = {row[0]: {"audit_id": row[1], "audit_captured_at": row[2], "audit_state": row[3]} for row in audit_rows}
        ideas = {row[0]: {"id": row[1], "topic": row[2]} for row in idea_rows}
        result = []
        for link in self.history.published_video_links_list():
            video_id = link["youtube_video_id"]
            state = "mature" if video_id in mature_videos else "observed" if video_id in observed_videos else "unavailable"
            item = {**link, **audits.get(link["id"], {"audit_id": None, "audit_captured_at": None, "audit_state": "not_run"}), "idea": ideas.get(link["id"]), "evidence_state": state, "selection_state": "selected" if int(link["analysis_run_id"]) in selected_runs else "unknown"}
            if evidence_state and state != evidence_state:
                continue
            if audit_state and item["audit_state"] != audit_state:
                continue
            result.append(item)
        return result

    def refresh_audit(self, link_id: int) -> dict[str, Any] | None:
        context = self._audit_context(link_id)
        if not context:
            return None
        audit = build_published_audit(context)
        captured_at = datetime.now(timezone.utc).isoformat()
        with self.history._connect() as connection:
            cursor = connection.execute(
                """INSERT INTO published_video_audits
                   (published_video_link_id,analysis_run_id,captured_at,summary_state,audit_json,provenance_version)
                   VALUES (?,?,?,?,?,?)""",
                (link_id, context["run"]["id"], captured_at, audit["summary"]["state"], json.dumps(audit), AUDIT_RULE_VERSION),
            )
            audit_id = int(cursor.lastrowid)
        return {"id": audit_id, "captured_at": captured_at, **audit}

    def audit(self, link_id: int, audit_id: int | None = None) -> dict[str, Any] | None:
        with self.history._connect() as connection:
            if audit_id is None:
                row = connection.execute(
                    """SELECT id,captured_at,audit_json FROM published_video_audits
                       WHERE published_video_link_id=? ORDER BY captured_at DESC,id DESC LIMIT 1""", (link_id,)
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT id,captured_at,audit_json FROM published_video_audits WHERE id=? AND published_video_link_id=?", (audit_id, link_id)
                ).fetchone()
        if not row:
            return None
        return {"id": row[0], "captured_at": row[1], **_object(row[2])}

    def audit_versions(self, link_id: int) -> list[dict[str, Any]]:
        with self.history._connect() as connection:
            rows = connection.execute(
                "SELECT id,captured_at,summary_state,provenance_version FROM published_video_audits WHERE published_video_link_id=? ORDER BY captured_at DESC,id DESC", (link_id,)
            ).fetchall()
        return [{"id": r[0], "captured_at": r[1], "summary_state": r[2], "provenance_version": r[3]} for r in rows]

    def _audit_context(self, link_id: int) -> dict[str, Any] | None:
        link = self.history.published_video_link(link_id)
        if not link:
            return None
        run = self.history.history_run(int(link["analysis_run_id"]))
        if not run:
            return None
        # SQLite parses both timestamps, offsets included, so research saved at
        # 06:00Z is not "before" a manual 10:00+05:30 publish time. A publish
        # time it cannot read matches nothing: no research is claimed as pre-publish.
        published_at = str(link.get("published_at") or "")
        with self.history._connect() as connection:
            idea_row = connection.execute(
                """SELECT id,topic,notes,format,language,region,visual_or_background,on_screen_text,
                          target_duration_seconds,emotion_or_intent,search_angle,browse_angle,audience_angle,status
                   FROM content_ideas WHERE analysis_run_id=? ORDER BY id DESC LIMIT 1""", (run["id"],)
            ).fetchone()
            idea = None
            idea_research = None
            demand = None
            if idea_row:
                idea = {"id": idea_row[0], "topic": idea_row[1], "notes": idea_row[2], "format": idea_row[3], "language": idea_row[4], "region": idea_row[5], "visual_or_background": idea_row[6], "on_screen_text": idea_row[7], "target_duration_seconds": idea_row[8], "emotion_or_intent": idea_row[9], "search_angle": idea_row[10], "browse_angle": idea_row[11], "audience_angle": idea_row[12], "status": idea_row[13], "provenance": "saved_content_idea"}
                research_row = connection.execute("SELECT id,captured_at,evidence_json FROM content_idea_research_snapshots WHERE content_idea_id=? AND julianday(captured_at)<=julianday(?) ORDER BY julianday(captured_at) DESC,id DESC LIMIT 1", (idea_row[0], published_at)).fetchone()
                if research_row:
                    idea_research = {"id": research_row[0], "captured_at": research_row[1], "evidence": _object(research_row[2]), "provenance": "saved_pre_publish_idea_research"}
                demand_row = connection.execute("SELECT id,captured_at,classification,evidence_json FROM demand_research_snapshots WHERE idea_id=? AND julianday(captured_at)<=julianday(?) ORDER BY julianday(captured_at) DESC,id DESC LIMIT 1", (idea_row[0], published_at)).fetchone()
                if demand_row:
                    demand = {"id": demand_row[0], "captured_at": demand_row[1], "classification": demand_row[2], "evidence": _object(demand_row[3]), "provenance": "saved_pre_publish_demand_research"}
        snapshots = self.history.performance_snapshots(str(link["youtube_video_id"]))
        report = self.history.linked_package_report(run["id"], run=run)
        comparable = self.history.comparable_metadata(link_id) or {}
        # Snapshots come oldest first, so each window keeps its newest completed row.
        completed = {item["snapshot_window"]: item for item in snapshots if mature_snapshot(item)}
        mature_window = next((window for window in ("28d", "7d", "24h") if window in completed), "24h")
        try:
            # A video is judged by its peers: counted with itself, four peers
            # would meet a threshold of five, and its own views would sit in the
            # median. An unknown label filters nothing (known_filter).
            cohort = self.history.cohort_analytics(
                format_filter=comparable.get("format"),
                language_filter=comparable.get("language"),
                duration_bucket_filter=comparable.get("duration_bucket"),
                topic_category_filter=comparable.get("topic_category"),
                snapshot_window=mature_window,
                exclude_video_id=str(link["youtube_video_id"]),
            )
        except (ValueError, TypeError):
            cohort = {"sample_size": 0, "learning_allowed": False, "confidence_label": "Collecting evidence"}
        return {"run": run, "link": link, "snapshots": snapshots, "linked_report": report, "comparable": comparable, "cohort": cohort, "idea": idea, "idea_research": idea_research, "demand_research": demand,
                # The creator's channel footer, so an audit compares the uploaded
                # description without it (None when it cannot be read).
                "description_footer": read_description_footer(self.history)}

    def create_experiment(self, values: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self.history._connect() as connection:
            cursor = connection.execute(
                """INSERT INTO experiments
                   (name,description,hypothesis,mode,status,variable,variable_category,control_definition,
                    variant_definition,success_metric,secondary_metrics_json,target_sample_size,
                    minimum_sample_size,observation_window,start_date,end_date,notes,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (values["name"], values.get("description", ""), values["hypothesis"], values.get("mode", "controlled"), values.get("status", "draft"), values["variable"], values.get("variable_category") or values["variable"], values["control_definition"], values["variant_definition"], values.get("success_metric", "views"), json.dumps(values.get("secondary_metrics") or []), values.get("target_sample_size"), values.get("minimum_sample_size", 5), values.get("observation_window", "24h"), values.get("start_date"), values.get("end_date"), values.get("notes", ""), now, now),
            )
            experiment_id = int(cursor.lastrowid)
        return self.experiment(experiment_id) or {}

    def experiments(self, status: str | None = None, mode: str | None = None) -> list[dict[str, Any]]:
        query, params = "SELECT id FROM experiments WHERE 1=1", []
        if status:
            query += " AND status=?"; params.append(status)
        if mode:
            query += " AND mode=?"; params.append(mode)
        query += " ORDER BY updated_at DESC,id DESC"
        with self.history._connect() as connection:
            ids = [int(row[0]) for row in connection.execute(query, params).fetchall()]
        return [item for experiment_id in ids if (item := self.experiment(experiment_id))]

    def experiment(self, experiment_id: int) -> dict[str, Any] | None:
        with self.history._connect() as connection:
            row = connection.execute(
                """SELECT id,name,description,hypothesis,mode,status,variable,variable_category,
                          control_definition,variant_definition,success_metric,secondary_metrics_json,
                          target_sample_size,minimum_sample_size,observation_window,start_date,end_date,
                          notes,created_at,updated_at FROM experiments WHERE id=?""", (experiment_id,)
            ).fetchone()
            if not row:
                return None
            assignment_rows = connection.execute(
                """SELECT a.id,a.published_video_link_id,a.role,a.assigned_at,a.notes,
                          p.youtube_video_id,p.published_at,COALESCE(json_extract(p.youtube_metadata_json,'$.title'),p.selected_title)
                   FROM experiment_video_assignments a JOIN published_video_links p ON p.id=a.published_video_link_id
                   WHERE a.experiment_id=? ORDER BY a.role,a.assigned_at""", (experiment_id,)
            ).fetchall()
            result_row = connection.execute("SELECT id,captured_at,result_json FROM experiment_result_snapshots WHERE experiment_id=? ORDER BY captured_at DESC,id DESC LIMIT 1", (experiment_id,)).fetchone()
        item = {"id": row[0], "name": row[1], "description": row[2], "hypothesis": row[3], "mode": row[4], "status": row[5], "variable": row[6], "variable_category": row[7], "control_definition": row[8], "variant_definition": row[9], "success_metric": row[10], "secondary_metrics": _list(row[11]), "target_sample_size": row[12], "minimum_sample_size": row[13], "observation_window": row[14], "start_date": row[15], "end_date": row[16], "notes": row[17], "created_at": row[18], "updated_at": row[19]}
        item["assignments"] = [{"id": r[0], "published_video_link_id": r[1], "role": r[2], "assigned_at": r[3], "notes": r[4], "youtube_video_id": r[5], "published_at": r[6], "title": r[7]} for r in assignment_rows]
        item["latest_result"] = ({"id": result_row[0], "captured_at": result_row[1], **_object(result_row[2])} if result_row else None)
        item["assignment_counts"] = {role: sum(a["role"] == role for a in item["assignments"]) for role in ("control", "variant", "observational_reference")}
        return item

    def update_experiment(self, experiment_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
        current = self.experiment(experiment_id)
        if not current:
            return None
        if "status" in values and values["status"] != current["status"] and values["status"] not in STATUS_TRANSITIONS[current["status"]]:
            raise ValueError(f"Invalid experiment transition from {current['status']} to {values['status']}.")
        allowed = {"name", "description", "hypothesis", "status", "notes", "start_date", "end_date", "target_sample_size"}
        changes = {key: value for key, value in values.items() if key in allowed}
        if not changes:
            raise ValueError("Provide at least one supported experiment update.")
        _validate_experiment_update(current, changes)
        changes["updated_at"] = datetime.now(timezone.utc).isoformat()
        with self.history._connect() as connection:
            connection.execute("UPDATE experiments SET " + ",".join(f"{key}=?" for key in changes) + " WHERE id=?", (*changes.values(), experiment_id))
        return self.experiment(experiment_id)

    def assign_video(
        self,
        experiment_id: int,
        link_id: int,
        role: str,
        notes: str = "",
        *,
        connected_channel_id: str | None = None,
    ) -> dict[str, Any]:
        experiment = self.experiment(experiment_id)
        if not experiment:
            raise LookupError("Experiment not found.")
        if experiment["status"] in CLOSED_STATUSES:
            raise ValueError("Closed experiments cannot accept new video assignments.")
        link = self.history.published_video_link(link_id)
        if not link or not link.get("ownership_verified"):
            raise ValueError("Only a verified linked published video can be assigned.")
        if connected_channel_id and str(link.get("verified_channel_id") or "") != connected_channel_id:
            raise ValueError("This video is not verified for the currently connected YouTube channel.")
        if experiment["mode"] == "controlled" and role == "observational_reference":
            raise ValueError("A controlled experiment accepts only explicit control or variant assignments.")
        now = datetime.now(timezone.utc).isoformat()
        try:
            with self.history._connect() as connection:
                connection.execute("INSERT INTO experiment_video_assignments (experiment_id,published_video_link_id,role,assigned_at,notes) VALUES (?,?,?,?,?)", (experiment_id, link_id, role, now, notes))
                connection.execute("UPDATE experiments SET updated_at=? WHERE id=?", (now, experiment_id))
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorname == "SQLITE_CONSTRAINT_UNIQUE":
                raise ValueError("This video is already assigned to the experiment.") from exc
            raise
        return self.experiment(experiment_id) or {}

    def remove_assignment(self, experiment_id: int, assignment_id: int) -> bool:
        with self.history._connect() as connection:
            status = connection.execute("SELECT status FROM experiments WHERE id=?", (experiment_id,)).fetchone()
            if status and status[0] in CLOSED_STATUSES:
                raise ValueError("Closed experiments keep the videos they were compared on.")
            cursor = connection.execute("DELETE FROM experiment_video_assignments WHERE id=? AND experiment_id=?", (assignment_id, experiment_id))
        return cursor.rowcount > 0

    def refresh_experiment_result(self, experiment_id: int, *, connected_channel_id: str | None = None) -> dict[str, Any] | None:
        experiment = self.experiment(experiment_id)
        if not experiment:
            return None
        if experiment["status"] in CLOSED_STATUSES:
            # Each comparison is saved as a new result, and a closed one's are final.
            raise ValueError("Closed experiments keep their recorded results; no new comparison is saved.")
        assignments = []
        for assignment in experiment["assignments"]:
            link = self.history.published_video_link(int(assignment["published_video_link_id"]))
            if connected_channel_id and (
                not link
                or not link.get("ownership_verified")
                or str(link.get("verified_channel_id") or "") != connected_channel_id
            ):
                raise ValueError("An assigned video is not verified for the currently connected YouTube channel.")
            item = dict(assignment)
            item["evidence_snapshot"] = self.history.completed_evidence_snapshot(item["youtube_video_id"], experiment["observation_window"])
            assignments.append(item)
        result = compare_experiment(experiment, assignments)
        captured_at = datetime.now(timezone.utc).isoformat()
        with self.history._connect() as connection:
            cursor = connection.execute("INSERT INTO experiment_result_snapshots (experiment_id,captured_at,result_state,result_json,provenance_version) VALUES (?,?,?,?,?)", (experiment_id, captured_at, result["state"], json.dumps(result), EXPERIMENT_RULE_VERSION))
        return {"id": int(cursor.lastrowid), "captured_at": captured_at, **result}

    def result_versions(self, experiment_id: int) -> list[dict[str, Any]]:
        with self.history._connect() as connection:
            rows = connection.execute("SELECT id,captured_at,result_state,provenance_version FROM experiment_result_snapshots WHERE experiment_id=? ORDER BY captured_at DESC,id DESC", (experiment_id,)).fetchall()
        return [{"id": r[0], "captured_at": r[1], "result_state": r[2], "provenance_version": r[3]} for r in rows]


def _validate_experiment_update(current: dict[str, Any], changes: dict[str, Any]) -> None:
    if (
        "hypothesis" in changes
        and current["status"] not in HYPOTHESIS_EDITABLE_STATUSES
        and str(changes["hypothesis"] or "").strip() != str(current["hypothesis"] or "").strip()
    ):
        raise ValueError("The hypothesis cannot change once the experiment has started; create a new experiment to test a different one.")
    target = changes.get("target_sample_size")
    # Older experiments may store a minimum below the floor the analysis applies.
    minimum = max(EARLY_SIGNAL_MIN_SAMPLES, int(current["minimum_sample_size"] or 0))
    if target is not None and int(target) < minimum * 2:
        raise ValueError("Target sample size must cover the minimum control and variant samples.")
    for field in ("start_date", "end_date"):
        if changes.get(field) and _moment(changes[field]) is None:
            raise ValueError("Use an ISO date, for example 2026-09-01.")
    start = _moment(changes.get("start_date", current["start_date"]))
    end = _moment(changes.get("end_date", current["end_date"]))
    if start and end and end < start:
        raise ValueError("The end date cannot be before the start date.")


def _moment(value: Any) -> datetime | None:
    """An ISO 8601 date or date-time as an aware datetime; None when it is not one."""
    try:
        parsed = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _object(raw: Any) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _list(raw: Any) -> list[Any]:
    try:
        value = json.loads(raw or "[]")
        return value if isinstance(value, list) else []
    except (TypeError, json.JSONDecodeError):
        return []
