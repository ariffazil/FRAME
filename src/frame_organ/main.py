"""
FRAME — Federation Reference & Assessment Measurement Engine
Port: 18085 · Authority: OBSERVE_ONLY (measures, never mutates)

Nine active chambers (plus pre-flight web gate):
  1. BASELINE   — reference metrics for every organ/gateway/floor
  2. PROBE      — live organ and shared-tool sampling
  3. COMPARE    — drift detection against baselines
  4. TREND      — time-series aggregation
  5. ALERT      — threshold escalation via SIGNAL
  6. REPORT     — daily/weekly institutional health brief
  7. RSI_VERIFY — trend monotonicity & rollback guard
  8. REJECTION  — unified organ rejection telemetry
  9. WITNESS    — mechanical path, consumption & claim checks
"""

import os
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from .baseline import (
    get_baseline,
    get_baseline_coverage,
    get_organ_baseline,
    get_federation_baseline,
    update_organ_baseline,
    load_baseline,
)
from .probe import probe_federation, probe_organ
from .compare import compare_federation
from .trend import append_trend, get_federation_trend, TrendPoint
from .rsi_verify import verify_monotonicity
from .alert import escalate_drift
from .report import generate_report
from .rejection import load_rejections, get_rejection_summary
from .witness import action_witness, capture_target_snapshot, claims_witness, consumption_witness, path_witness
from .config import FRAME_PORT, FRAME_HOST, FRAME_LOG_LEVEL


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: load baseline. Shutdown: no-op."""
    load_baseline()
    print(f"FRAME organ: baseline loaded, {len(get_baseline().get('organs', {}))} organs tracked")
    yield


app = FastAPI(
    title="FRAME Organ",
    description="Federation Reference & Assessment Measurement Engine",
    version="1.0.0",
    lifespan=lifespan,
)


# ── Health ──────────────────────────────────────────────────────────


@app.get("/health")
async def health():
    baseline = get_baseline()
    return {
        "status": "ok",
        "organ": "frame",
        "port": FRAME_PORT,
        "version": "1.0.0",
        "baseline_organs": len(baseline.get("organs", {})),
        "baseline_established": baseline.get("established_at", "unknown"),
        "chambers": {
            "baseline": "active",
            "probe": "active",
            "compare": "active",
            "trend": "active",
            "alert": "active",
            "report": "active",
            "rsi_verify": "active",
            "rejection": "active",
            "witness": "active",
        },
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


# ── Chamber 1: Baseline ────────────────────────────────────────────


@app.get("/frame/baseline")
async def frame_baseline():
    """Full baseline for all tracked organs and floors, plus coverage."""
    data = dict(get_baseline())
    data["coverage"] = get_baseline_coverage()
    return data


@app.get("/frame/baseline/{organ}")
async def frame_baseline_organ(organ: str):
    """Baseline for a specific organ."""
    bl = get_organ_baseline(organ)
    if not bl:
        return JSONResponse(status_code=404, content={"error": f"organ '{organ}' not in baseline"})
    return {organ: bl}


@app.post("/frame/baseline/{organ}")
async def frame_baseline_update(organ: str, metrics: dict):
    """Update baseline metrics for an organ (locked by default per F13 HOLD)."""
    if os.environ.get("FRAME_ALLOW_BASELINE_MUTATION", "").strip() != "1":
        return JSONResponse(
            status_code=403,
            content={
                "error": (
                    "baseline mutation locked (F13 HOLD 2026-11-21); "
                    "set FRAME_ALLOW_BASELINE_MUTATION=1 only for authorized rebase"
                )
            },
        )
    update_organ_baseline(organ, metrics)
    return {"status": "updated", "organ": organ, "metrics": metrics}


# ── Chamber 2: Probe ───────────────────────────────────────────────


@app.get("/frame/probe")
async def frame_probe():
    """Probe all federation organs and return live health snapshot."""
    result = await probe_federation()

    # Append to trend log with live structural drift count
    fq_val = result.fq.get("quotient") if result.fq and isinstance(result.fq, dict) else None
    drift_snapshot = compare_federation(result)
    _raw_verdict = (
        result.fq.get("verdict", "UNKNOWN")
        if result.fq and isinstance(result.fq, dict)
        else "UNKNOWN"
    )
    if result.total_organs > 0 and result.healthy_organs < result.total_organs:
        _point_verdict = "PARTIAL_OUTAGE" if result.healthy_organs > 0 else "DOWN"
    else:
        _point_verdict = _raw_verdict
    append_trend(
        TrendPoint(
            timestamp=result.timestamp,
            epoch=time.time(),
            fq=fq_val,
            organs_up=result.healthy_organs,
            organs_total=result.total_organs,
            avg_latency_ms=sum(o.latency_ms for o in result.organs) / max(len(result.organs), 1),
            drift_count=drift_snapshot.total_drifts,
            verdict=_point_verdict,
        )
    )

    # Flow-wire (2026-12-08): this measurement cycle IS the organ's work — emit it
    # to arifFlow so metabolism sees FRAME, not just prose about FRAME.
    try:
        from .flow_emit import emit_flow

        emit_flow(
            actor_id="frame",
            step_type="Verify",
            summary=f"frame probe cycle: {result.healthy_organs}/{result.total_organs} organs up",
            evidence={
                "endpoint": "/frame/probe",
                "organs_up": result.healthy_organs,
                "organs_total": result.total_organs,
                "drift_count": drift_snapshot.total_drifts,
                "fq_quotient": fq_val,
                "fq_verdict": result.fq.get("verdict")
                if isinstance(result.fq, dict)
                else None,
            },
            organ="frame",
            intent_reason="FRAME measurement cycle — federation state observed, trend appended",
            stable_keys=("endpoint", "organs_up", "organs_total", "fq_verdict"),
        )
    except Exception:
        pass

    return result.model_dump()


@app.get("/frame/probe/{organ}")
async def frame_probe_organ(organ: str):
    """Probe a single organ."""
    from .config import ORGAN_PORTS

    port = ORGAN_PORTS.get(organ)
    if not port:
        return JSONResponse(status_code=404, content={"error": f"organ '{organ}' not in topology"})
    result = await probe_organ(organ, port)
    return result.model_dump()



# ── OBSERVER DOCTRINE HARDENING (2026-08-15, external audit) ────────
# Every observational payload carries authority + verdict_source so no
# consumer can mistake severity for a verdict (Gödel leak guard), and
# baselines older than 90d emit BASELINE_STALE as a meta-signal —
# refresh remains sovereign-gated, never automatic (anti-Goodhart).
import datetime as _dt

BASELINE_STALE_AFTER_DAYS = 90


def _observe(payload: dict) -> dict:
    payload["authority"] = "OBSERVATIONAL_ONLY"
    payload["verdict_source"] = None
    try:
        from .baseline import load_baseline
        est = (load_baseline() or {}).get("updated_at") or (load_baseline() or {}).get("established_at", "")
        if est:
            age_days = (_dt.datetime.now(_dt.timezone.utc)
                        - _dt.datetime.strptime(est, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)).days
            payload["baseline_age_days"] = age_days
            payload["baseline_stale"] = age_days > BASELINE_STALE_AFTER_DAYS
    except Exception:
        pass
    return payload


# ── Chamber 3: Compare ─────────────────────────────────────────────


@app.get("/frame/drift")
async def frame_drift():
    """Run a full federation probe and compare against baselines."""
    probe = await probe_federation()
    drift = compare_federation(probe)
    # Flow-wire: the baseline comparison IS the organ's product — emit it to arifFlow.
    try:
        from .flow_emit import emit_flow

        emit_flow(
            actor_id="frame",
            step_type="Verify",
            summary=f"frame drift compare: {probe.healthy_organs}/{probe.total_organs} organs up vs baseline ({drift.overall_verdict})",
            evidence={
                "endpoint": "/frame/drift",
                "organs_up": probe.healthy_organs,
                "organs_total": probe.total_organs,
                "drift_verdict": drift.overall_verdict,
            },
            organ="frame",
            intent_reason="FRAME drift chamber — live probe compared against baseline",
            stable_keys=("endpoint", "organs_up", "organs_total", "drift_verdict"),
        )
    except Exception:
        pass
    return _observe(drift.model_dump())


# ── Chamber 4: Trend ───────────────────────────────────────────────


@app.get("/frame/trend")
async def frame_trend(
    hours: int = Query(default=24, ge=1, le=168),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    metric: str = Query(default="fq"),
):
    """Get federation trend over specified time window or explicit start/end."""
    trend = get_federation_trend(hours=hours, start=start, end=end, metric=metric)
    return trend.model_dump()


# ── Chamber 7: RSI VERIFY (verdict monotonicity) ──────────────────


@app.get("/frame/rsi-verify")
async def frame_rsi_verify():
    """Verify trend time-series monotonicity + cross-restart integrity.

    F11 AUDITABILITY guard — detects silent rollback, truncation, or replay
    on the FRAME trend log. Read-only. Pure verification, no mutation.
    """
    result = verify_monotonicity()
    return result.model_dump()


# ── Chamber 5: Alert ───────────────────────────────────────────────


@app.post("/frame/alert")
async def frame_alert():
    """Run drift detection and escalate via SIGNAL if thresholds exceeded."""
    probe = await probe_federation()
    drift = compare_federation(probe)
    alert_result = await escalate_drift(drift)
    return _observe({
        "drift": drift.model_dump(),
        "alert": alert_result,
    })


# ── Chamber 6: Report ──────────────────────────────────────────────


@app.get("/frame/report/{period}")
async def frame_report(period: str = "daily"):
    """Generate and return an institutional health report."""
    if period not in ("daily", "weekly"):
        period = "daily"

    probe = await probe_federation()
    drift = compare_federation(probe)
    trend = get_federation_trend(hours=24 if period == "daily" else 168)

    report = generate_report(probe=probe, drift=drift, trend=trend, period=period)
    return _observe(report.model_dump())


@app.get("/frame/report")
async def frame_report_default():
    """Default: daily report."""
    return await frame_report("daily")



# ── Chamber 8: Pre-Flight Web Gate (Fix 2) ────────────────────────
from .web_gate import check_preflight_web_gate, enforce_web_gate_or_abort


@app.get("/frame/gate/web-preflight")
async def frame_gate_web_preflight():
    """Verify /llms.txt, rsl.xml, and vault999_hash in index.html before deployment."""
    res = check_preflight_web_gate()
    if res["status"] != "PASS":
        return JSONResponse(status_code=400, content=_observe(res))
    return _observe(res)


@app.post("/frame/gate/web-preflight")
async def frame_gate_web_preflight_post():
    """Enforce pre-flight web gate, aborting if violations detected."""
    res = check_preflight_web_gate()
    if res["status"] != "PASS":
        return JSONResponse(status_code=400, content=_observe(res))
    return _observe(res)


# ── Chamber 9: Rejection Telemetry ────────────────────────────────


@app.get("/frame/rejections")
async def frame_rejections(
    hours: int = Query(default=24, ge=1, le=8760),
    organ: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
):
    """Unified rejection telemetry across all organs.

    Returns aggregated counts by organ/type/severity plus recent events.
    Optional filters: organ, source, severity, limit.
    """
    summary = get_rejection_summary(hours=hours)
    events = load_rejections(
        limit=limit, organ=organ, source=source, severity=severity,
        since=(
            _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=hours)
        ).isoformat(),
    )
    return _observe({
        "summary": summary.model_dump(),
        "filtered_events": events,
        "filters": {"hours": hours, "organ": organ, "source": source, "severity": severity},
    })


@app.get("/frame/rejections/summary")
async def frame_rejection_summary(hours: int = Query(default=24, ge=1, le=8760)):
    """Compact rejection summary — counts only, no event detail."""
    summary = get_rejection_summary(hours=hours)
    return _observe(summary.model_dump(exclude={"recent_events"}))


# ── Chamber 7: Witness ─────────────────────────────────────────────


@app.get("/frame/witness/paths")
async def frame_witness_paths():
    """Which file each registered consumer actually reads; decoy/NOT_SET flags."""
    return _observe(path_witness())


@app.get("/frame/witness/consumption")
async def frame_witness_consumption():
    """Organ truth vs every human-facing surface; the mistie is the headline."""
    return _observe(consumption_witness())


@app.post("/frame/witness/claims")
async def frame_witness_claims(request: Request):
    """Mechanical check of atomic claims: {claims:[{text, evidence:{...}}]}.

    Evidence kinds: file_exists, file_fresh, json_field. Anything unpointed is
    UNVERIFIABLE. FRAME never executes the actor's commands.
    """
    body = await request.json()
    claims = body.get("claims") if isinstance(body, dict) else None
    if not isinstance(claims, list):
        return JSONResponse(status_code=422, content={"error": "claims must be a list"})
    return _observe(claims_witness(claims))


@app.get("/frame/witness/target")
async def frame_witness_target(path: str = Query(..., min_length=1)):
    """Independently read a staging target's sha256, size, and readability."""
    return _observe(capture_target_snapshot(path))


@app.post("/frame/witness/action")
async def frame_witness_action(request: Request):
    """Per-action witness: match independent target observation with action_id,
    kernel_verdict, and executor_receipt_id."""
    body = await request.json()
    if not isinstance(body, dict) or not body.get("action_id") or not body.get("target_path"):
        return JSONResponse(status_code=422, content={"error": "action_id and target_path are required"})
    res = action_witness(
        action_id=str(body["action_id"]),
        target_path=str(body["target_path"]),
        outcome=str(body.get("outcome") or ""),
        before_sha256=body.get("before_sha256"),
        before_exists=body.get("before_exists"),
        expected_sha256=body.get("expected_sha256"),
        kernel_verdict=body.get("kernel_verdict"),
        executor_receipt_id=body.get("executor_receipt_id"),
    )
    return _observe(res)


# ── Entrypoint ──────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "frame_organ.main:app",
        host=FRAME_HOST,
        port=FRAME_PORT,
        log_level=FRAME_LOG_LEVEL,
    )
