"""Parse Spark event logs (`./spark-events`) and probe Spark History Server (`:18080`)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import anyio
import httpx

_CACHE_LOCK = threading.Lock()
_EVENTLOG_CACHE: dict[str, tuple[tuple[int, int, str], dict[str, Any]]] = {}

_IGNORED_NAMES = {".DS_Store", ".gitkeep", "README.md"}
_CURATED_SPARK_KEYS = (
    "spark.app.id",
    "spark.app.name",
    "spark.master",
    "spark.submit.deployMode",
    "spark.driver.memory",
    "spark.driver.host",
    "spark.sql.session.timeZone",
    "spark.sql.shuffle.partitions",
    "spark.sql.adaptive.enabled",
    "spark.sql.execution.arrow.pyspark.enabled",
    "spark.eventLog.enabled",
    "spark.eventLog.dir",
    "spark.eventLog.compress",
    "spark.ui.enabled",
    "spark.jars.packages",
    "spark.mongodb.read.connection.uri",
)


def _int_or_none(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _int_zero(val: Any) -> int:
    parsed = _int_or_none(val)
    return parsed if parsed is not None else 0


def _collect_sql_operators(plan_info: Any, out: list[str] | None = None) -> list[str]:
    """Extract an ordered bottom-up/top-down operator label list from SparkPlanInfo."""
    if out is None:
        out = []
    if not isinstance(plan_info, dict):
        return out
    children = plan_info.get("children") or []
    for child in children:
        _collect_sql_operators(child, out)
    node_name = str(plan_info.get("nodeName") or "").strip()
    if node_name:
        # Collapse repetitive WholeStageCodegen wrappers when adjacent, keep distinct nodes concise
        if not out or out[-1] != node_name:
            out.append(node_name)
    return out


def _iter_eventlog_sources(events_dir: Path) -> list[tuple[str, list[Path], bool]]:
    """Discover Spark event log files or v2 eventlog directories sorted newest first."""
    if not events_dir.is_dir():
        return []

    sources: list[tuple[int, str, list[Path], bool]] = []
    for entry in events_dir.iterdir():
        name = entry.name
        if name in _IGNORED_NAMES or name.startswith("."):
            continue
        # Spark v2 rolling eventlog directory (`eventlog_v2_local-...`)
        if entry.is_dir() and name.startswith("eventlog_v2_"):
            parts = sorted(
                p for p in entry.iterdir()
                if p.is_file() and (p.name.startswith("events_") or p.name.startswith("appstatus_"))
            )
            if not parts:
                continue
            mtime_ns = max(p.stat().st_mtime_ns for p in parts)
            in_progress = any(p.name.endswith(".inprogress") for p in parts)
            sources.append((mtime_ns, name, parts, in_progress))
            continue

        if not entry.is_file():
            continue
        # Skip compressed binary eventlogs we don't configure; plain Spark JSON logs are direct files.
        lower = name.lower()
        if lower.endswith((".lz4", ".zstd", ".snappy")):
            continue
        in_progress = lower.endswith(".inprogress")
        sources.append((entry.stat().st_mtime_ns, name, [entry], in_progress))

    sources.sort(key=lambda item: item[0], reverse=True)
    return [(name, paths, in_prog) for _, name, paths, in_prog in sources]


def _parse_eventlog_files(
    source_name: str,
    files: list[Path],
    in_progress_hint: bool,
    history_public_url: str,
) -> dict[str, Any] | None:
    """Parse one Spark application's event log into summary + full detail dict."""
    total_size = 0
    max_mtime_ns = 0
    for fpath in files:
        st = fpath.stat()
        total_size += st.st_size
        max_mtime_ns = max(max_mtime_ns, st.st_mtime_ns)

    cache_key = str(files[0].resolve())
    sig = (max_mtime_ns, total_size, history_public_url)
    with _CACHE_LOCK:
        cached = _EVENTLOG_CACHE.get(cache_key)
        if cached and cached[0] == sig:
            return cached[1]

    app_id: str | None = None
    app_name: str | None = None
    spark_version: str | None = None
    user: str | None = None
    start_time_ms: int | None = None
    end_time_ms: int | None = None
    latest_ts_ms: int | None = None

    jobs: dict[int, dict[str, Any]] = {}
    stages: dict[tuple[int, int], dict[str, Any]] = {}
    sql_execs: dict[int, dict[str, Any]] = {}
    spark_props: dict[str, str] = {}

    def _ensure_stage(stage_id: int, attempt_id: int = 0) -> dict[str, Any]:
        key = (stage_id, attempt_id)
        rec = stages.get(key)
        if rec is None:
            rec = {
                "stage_id": stage_id,
                "attempt_id": attempt_id,
                "name": f"Stage {stage_id}",
                "status": "Pending",
                "num_tasks": 0,
                "tasks_completed": 0,
                "tasks_succeeded": 0,
                "tasks_failed": 0,
                "submission_time_ms": None,
                "completion_time_ms": None,
                "duration_ms": None,
                "executor_run_time_ms": 0,
                "input_bytes": 0,
                "input_records": 0,
                "output_bytes": 0,
                "output_records": 0,
                "shuffle_read_bytes": 0,
                "shuffle_read_records": 0,
                "shuffle_write_bytes": 0,
                "shuffle_write_records": 0,
                "memory_spilled_bytes": 0,
                "disk_spilled_bytes": 0,
                "failure_reason": None,
            }
            stages[key] = rec
        return rec

    def _touch_ts(ts: int | None) -> None:
        nonlocal latest_ts_ms
        if ts is not None and (latest_ts_ms is None or ts > latest_ts_ms):
            latest_ts_ms = ts

    for fpath in files:
        try:
            with fpath.open("r", encoding="utf-8", errors="replace") as fh:
                for raw_line in fh:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(ev, dict):
                        continue

                    ev_name = str(ev.get("Event") or "")
                    if ev_name == "SparkListenerLogStart":
                        spark_version = str(ev.get("Spark Version") or "") or spark_version

                    elif ev_name == "SparkListenerApplicationStart":
                        app_id = str(ev.get("App ID") or source_name)
                        app_name = str(ev.get("App Name") or source_name)
                        user = str(ev.get("User") or "") or None
                        start_time_ms = _int_or_none(ev.get("Timestamp"))
                        _touch_ts(start_time_ms)

                    elif ev_name == "SparkListenerApplicationEnd":
                        end_time_ms = _int_or_none(ev.get("Timestamp"))
                        _touch_ts(end_time_ms)

                    elif ev_name == "SparkListenerEnvironmentUpdate":
                        props = ev.get("Spark Properties")
                        if isinstance(props, dict):
                            for k, v in props.items():
                                ks = str(k)
                                if ks.startswith("spark."):
                                    spark_props[ks] = str(v)

                    elif ev_name == "SparkListenerJobStart":
                        jid = _int_or_none(ev.get("Job ID"))
                        if jid is None:
                            continue
                        sub_ts = _int_or_none(ev.get("Submission Time"))
                        _touch_ts(sub_ts)
                        stage_ids = [
                            s_id for s_id in (ev.get("Stage IDs") or [])
                            if isinstance(s_id, int)
                        ]
                        stage_infos = ev.get("Stage Infos") or []
                        task_total = 0
                        for st_info in stage_infos:
                            if not isinstance(st_info, dict):
                                continue
                            sid = _int_or_none(st_info.get("Stage ID"))
                            aid = _int_zero(st_info.get("Stage Attempt ID"))
                            if sid is None:
                                continue
                            ntasks = _int_zero(st_info.get("Number of Tasks"))
                            task_total += ntasks
                            st_rec = _ensure_stage(sid, aid)
                            st_rec["name"] = str(st_info.get("Stage Name") or st_rec["name"])
                            st_rec["num_tasks"] = max(st_rec["num_tasks"], ntasks)
                        jobs[jid] = {
                            "job_id": jid,
                            "status": "Running",
                            "submission_time_ms": sub_ts,
                            "completion_time_ms": None,
                            "duration_ms": None,
                            "num_stages": len(stage_ids) or len(stage_infos),
                            "stage_ids": sorted(stage_ids),
                            "num_tasks": task_total,
                        }

                    elif ev_name == "SparkListenerJobEnd":
                        jid = _int_or_none(ev.get("Job ID"))
                        if jid is None:
                            continue
                        comp_ts = _int_or_none(ev.get("Completion Time"))
                        _touch_ts(comp_ts)
                        res = (ev.get("Job Result") or {}).get("Result")
                        j_rec = jobs.setdefault(
                            jid,
                            {
                                "job_id": jid,
                                "status": "Running",
                                "submission_time_ms": None,
                                "completion_time_ms": None,
                                "duration_ms": None,
                                "num_stages": 0,
                                "stage_ids": [],
                                "num_tasks": 0,
                            },
                        )
                        j_rec["completion_time_ms"] = comp_ts
                        j_rec["status"] = "Succeeded" if res == "JobSucceeded" else "Failed"
                        if j_rec["submission_time_ms"] is not None and comp_ts is not None:
                            j_rec["duration_ms"] = max(0, comp_ts - j_rec["submission_time_ms"])

                    elif ev_name in {"SparkListenerStageSubmitted", "SparkListenerStageCompleted"}:
                        st_info = ev.get("Stage Info")
                        if not isinstance(st_info, dict):
                            continue
                        sid = _int_or_none(st_info.get("Stage ID"))
                        if sid is None:
                            continue
                        aid = _int_zero(st_info.get("Stage Attempt ID"))
                        st_rec = _ensure_stage(sid, aid)
                        st_rec["name"] = str(st_info.get("Stage Name") or st_rec["name"])
                        st_rec["num_tasks"] = max(st_rec["num_tasks"], _int_zero(st_info.get("Number of Tasks")))
                        sub_ts = _int_or_none(st_info.get("Submission Time"))
                        comp_ts = _int_or_none(st_info.get("Completion Time"))
                        _touch_ts(sub_ts)
                        _touch_ts(comp_ts)
                        if sub_ts is not None:
                            st_rec["submission_time_ms"] = sub_ts
                        if comp_ts is not None:
                            st_rec["completion_time_ms"] = comp_ts
                        if st_rec["submission_time_ms"] is not None and st_rec["completion_time_ms"] is not None:
                            st_rec["duration_ms"] = max(
                                0, st_rec["completion_time_ms"] - st_rec["submission_time_ms"]
                            )
                        failure_reason = st_info.get("Failure Reason")
                        if failure_reason:
                            st_rec["status"] = "Failed"
                            st_rec["failure_reason"] = str(failure_reason)
                        elif ev_name == "SparkListenerStageCompleted":
                            st_rec["status"] = "Succeeded"
                        elif st_rec["status"] == "Pending":
                            st_rec["status"] = "Running"

                    elif ev_name == "SparkListenerTaskEnd":
                        sid = _int_or_none(ev.get("Stage ID"))
                        if sid is None:
                            continue
                        aid = _int_zero(ev.get("Stage Attempt ID"))
                        st_rec = _ensure_stage(sid, aid)
                        st_rec["tasks_completed"] += 1
                        end_reason = str((ev.get("Task End Reason") or {}).get("Reason") or "")
                        if end_reason == "Success":
                            st_rec["tasks_succeeded"] += 1
                        elif end_reason:
                            st_rec["tasks_failed"] += 1
                        metrics = ev.get("Task Metrics") or {}
                        if isinstance(metrics, dict):
                            st_rec["executor_run_time_ms"] += _int_zero(metrics.get("Executor Run Time"))
                            st_rec["memory_spilled_bytes"] += _int_zero(metrics.get("Memory Bytes Spilled"))
                            st_rec["disk_spilled_bytes"] += _int_zero(metrics.get("Disk Bytes Spilled"))
                            inp = metrics.get("Input Metrics") or {}
                            if isinstance(inp, dict):
                                st_rec["input_bytes"] += _int_zero(inp.get("Bytes Read"))
                                st_rec["input_records"] += _int_zero(inp.get("Records Read"))
                            outp = metrics.get("Output Metrics") or {}
                            if isinstance(outp, dict):
                                st_rec["output_bytes"] += _int_zero(outp.get("Bytes Written"))
                                st_rec["output_records"] += _int_zero(outp.get("Records Written"))
                            shuf_r = metrics.get("Shuffle Read Metrics") or {}
                            if isinstance(shuf_r, dict):
                                st_rec["shuffle_read_bytes"] += (
                                    _int_zero(shuf_r.get("Remote Bytes Read"))
                                    + _int_zero(shuf_r.get("Local Bytes Read"))
                                )
                                st_rec["shuffle_read_records"] += _int_zero(shuf_r.get("Total Records Read"))
                            shuf_w = metrics.get("Shuffle Write Metrics") or {}
                            if isinstance(shuf_w, dict):
                                st_rec["shuffle_write_bytes"] += _int_zero(shuf_w.get("Shuffle Bytes Written"))
                                st_rec["shuffle_write_records"] += _int_zero(shuf_w.get("Shuffle Records Written"))

                    elif ev_name == "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionStart":
                        eid = _int_or_none(ev.get("executionId"))
                        if eid is None:
                            continue
                        ts = _int_or_none(ev.get("time"))
                        _touch_ts(ts)
                        plan_info = ev.get("sparkPlanInfo")
                        sql_execs[eid] = {
                            "execution_id": eid,
                            "description": str(ev.get("description") or f"SQL Execution #{eid}"),
                            "details": str(ev.get("details") or ""),
                            "start_time_ms": ts,
                            "end_time_ms": None,
                            "duration_ms": None,
                            "physical_plan": str(ev.get("physicalPlanDescription") or ""),
                            "operators": _collect_sql_operators(plan_info),
                        }

                    elif ev_name == "org.apache.spark.sql.execution.ui.SparkListenerSQLAdaptiveExecutionUpdate":
                        eid = _int_or_none(ev.get("executionId"))
                        if eid is not None and eid in sql_execs:
                            desc = str(ev.get("physicalPlanDescription") or "")
                            if desc:
                                sql_execs[eid]["physical_plan"] = desc
                            if ev.get("sparkPlanInfo") is not None:
                                sql_execs[eid]["operators"] = _collect_sql_operators(ev.get("sparkPlanInfo"))

                    elif ev_name == "org.apache.spark.sql.execution.ui.SparkListenerSQLExecutionEnd":
                        eid = _int_or_none(ev.get("executionId"))
                        ts = _int_or_none(ev.get("time"))
                        _touch_ts(ts)
                        if eid is not None and eid in sql_execs:
                            rec = sql_execs[eid]
                            rec["end_time_ms"] = ts
                            if rec["start_time_ms"] is not None and ts is not None:
                                rec["duration_ms"] = max(0, ts - rec["start_time_ms"])
        except OSError:
            continue

    if app_id is None and not jobs and not stages:
        return None

    resolved_id = app_id or source_name.removesuffix(".inprogress")
    resolved_name = app_name or resolved_id
    is_completed = end_time_ms is not None and not in_progress_hint
    status = "Completed" if is_completed else "In Progress"

    duration_ms: int | None = None
    if start_time_ms is not None:
        end_ref = end_time_ms if end_time_ms is not None else latest_ts_ms
        if end_ref is not None:
            duration_ms = max(0, end_ref - start_time_ms)

    for st_rec in stages.values():
        if st_rec["status"] == "Pending":
            st_rec["status"] = "Skipped"
        elif is_completed and st_rec["status"] == "Running":
            st_rec["status"] = (
                "Skipped" if st_rec["submission_time_ms"] is None else "Succeeded"
            )

    job_list = sorted(jobs.values(), key=lambda x: x["job_id"])
    stage_list = sorted(stages.values(), key=lambda x: (x["stage_id"], x["attempt_id"]))
    sql_list = sorted(sql_execs.values(), key=lambda x: x["execution_id"])

    total_input_bytes = sum(s["input_bytes"] for s in stage_list)
    total_output_bytes = sum(s["output_bytes"] for s in stage_list)
    total_shuffle_read = sum(s["shuffle_read_bytes"] for s in stage_list)
    total_shuffle_write = sum(s["shuffle_write_bytes"] for s in stage_list)
    total_tasks = sum(s["num_tasks"] for s in stage_list)

    # Order curated properties first, then remaining sorted Spark properties.
    ordered_props: dict[str, str] = {}
    for k in _CURATED_SPARK_KEYS:
        if k in spark_props:
            ordered_props[k] = spark_props[k]
    for k in sorted(spark_props):
        if k not in ordered_props:
            ordered_props[k] = spark_props[k]

    detail = {
        "app_id": resolved_id,
        "app_name": resolved_name,
        "spark_version": spark_version,
        "user": user,
        "status": status,
        "start_time_ms": start_time_ms,
        "end_time_ms": end_time_ms,
        "duration_ms": duration_ms,
        "job_count": len(job_list),
        "stage_count": len(stage_list),
        "sql_count": len(sql_list),
        "task_count": total_tasks,
        "input_bytes": total_input_bytes,
        "output_bytes": total_output_bytes,
        "shuffle_read_bytes": total_shuffle_read,
        "shuffle_write_bytes": total_shuffle_write,
        "event_log_file": source_name,
        "event_log_size_bytes": total_size,
        "history_ui_url": f"{history_public_url}/history/{resolved_id}/jobs/",
        "jobs": job_list,
        "stages": stage_list,
        "sql_executions": sql_list,
        "spark_properties": ordered_props,
    }

    with _CACHE_LOCK:
        _EVENTLOG_CACHE[cache_key] = (sig, detail)
    return detail


def _summary_from_detail(detail: dict[str, Any]) -> dict[str, Any]:
    return {
        "app_id": detail["app_id"],
        "app_name": detail["app_name"],
        "spark_version": detail["spark_version"],
        "user": detail["user"],
        "status": detail["status"],
        "start_time_ms": detail["start_time_ms"],
        "end_time_ms": detail["end_time_ms"],
        "duration_ms": detail["duration_ms"],
        "job_count": detail["job_count"],
        "stage_count": detail["stage_count"],
        "sql_count": detail["sql_count"],
        "task_count": detail["task_count"],
        "input_bytes": detail["input_bytes"],
        "output_bytes": detail["output_bytes"],
        "shuffle_read_bytes": detail["shuffle_read_bytes"],
        "shuffle_write_bytes": detail["shuffle_write_bytes"],
        "event_log_file": detail["event_log_file"],
        "event_log_size_bytes": detail["event_log_size_bytes"],
        "history_ui_url": detail["history_ui_url"],
    }


def _scan_local_eventlogs(
    events_dir: Path,
    history_public_url: str,
) -> list[dict[str, Any]]:
    parsed_by_id: dict[str, dict[str, Any]] = {}
    for source_name, files, in_prog in _iter_eventlog_sources(events_dir):
        detail = _parse_eventlog_files(source_name, files, in_prog, history_public_url)
        if detail is None:
            continue
        existing = parsed_by_id.get(detail["app_id"])
        if existing is None or (
            existing["status"] != "Completed" and detail["status"] == "Completed"
        ):
            parsed_by_id[detail["app_id"]] = detail

    apps = list(parsed_by_id.values())
    apps.sort(
        key=lambda item: (
            item.get("start_time_ms") or 0,
            item.get("app_id") or "",
        ),
        reverse=True,
    )
    return apps


async def probe_history_server(
    history_url: str,
    history_public_url: str,
) -> dict[str, Any]:
    """Check whether Apache Spark History Server (:18080) REST API is responding."""
    if not history_url:
        return {
            "reachable": False,
            "url": history_public_url,
            "api_url": "",
            "app_count": None,
            "source_mode": "eventlog_local",
        }
    api_url = f"{history_url}/api/v1/applications"
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=1.5) as client:
            resp = await client.get(api_url)
            if resp.status_code == 200:
                payload = resp.json()
                app_count = len(payload) if isinstance(payload, list) else None
                return {
                    "reachable": True,
                    "url": history_public_url,
                    "api_url": api_url,
                    "app_count": app_count,
                    "source_mode": "history_server_and_eventlog",
                }
    except Exception:
        pass
    return {
        "reachable": False,
        "url": history_public_url,
        "api_url": api_url,
        "app_count": None,
        "source_mode": "eventlog_local",
    }


async def fetch_spark_history_list(
    events_dir: Path,
    *,
    history_url: str,
    history_public_url: str,
) -> dict[str, Any]:
    """Return local Spark event-log apps, History Server health, and latest app drilldown."""
    apps_task = anyio.to_thread.run_sync(
        _scan_local_eventlogs, events_dir, history_public_url
    )
    server_info = await probe_history_server(history_url, history_public_url)
    details = await apps_task

    summaries = [_summary_from_detail(d) for d in details]
    completed_count = sum(1 for s in summaries if s["status"] == "Completed")
    in_progress_count = len(summaries) - completed_count

    overview_summary = {
        "app_count": len(summaries),
        "completed_count": completed_count,
        "in_progress_count": in_progress_count,
        "total_jobs": sum(s["job_count"] for s in summaries),
        "total_stages": sum(s["stage_count"] for s in summaries),
        "total_sql_executions": sum(s["sql_count"] for s in summaries),
        "total_input_bytes": sum(s["input_bytes"] for s in summaries),
        "total_shuffle_bytes": sum(
            s["shuffle_read_bytes"] + s["shuffle_write_bytes"] for s in summaries
        ),
    }

    return {
        "available": len(summaries) > 0,
        "event_log_dir": str(events_dir),
        "history_server": server_info,
        "summary": overview_summary,
        "applications": summaries,
        "latest_detail": details[0] if details else None,
        "cached": False,
    }


async def fetch_spark_history_detail(
    events_dir: Path,
    app_id: str,
    *,
    history_url: str,
    history_public_url: str,
) -> dict[str, Any] | None:
    """Return full jobs, stages, SQL plans, and config for a single Spark app ID."""
    server_info = await probe_history_server(history_url, history_public_url)
    details = await anyio.to_thread.run_sync(
        _scan_local_eventlogs, events_dir, history_public_url
    )
    match = next((d for d in details if d["app_id"] == app_id), None)
    if match is None:
        return None
    return {
        "history_server": server_info,
        "application": match,
        "cached": False,
    }
