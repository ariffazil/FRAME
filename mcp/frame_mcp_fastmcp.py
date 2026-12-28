"""
FRAME MCP Server — FastMCP (replaces stdio shim frame-mcp.py)

FRAME is OBSERVE_ONLY — its output is evidence, never a verdict.
Every payload carries authority="OBSERVATIONAL_ONLY".

Tools:
  frame_health           — GET /health: chamber status, baseline info
  frame_probe            — GET /frame/probe: probe all federation organs & gateways
  frame_drift            — GET /frame/drift: compare live state vs baselines
  frame_baseline         — GET /frame/baseline: get all baselines
  frame_trend            — GET /frame/trend: federation trend over time window
  frame_report           — GET /frame/report/{period}: institutional health report
  frame_rsi_verify       — GET /frame/rsi-verify: verdict monotonicity check
  frame_behavioral_drift — pure session behavioral drift metrics
  frame_witness          — GET /frame/witness/{paths|consumption}: consumer truth check
  frame_rejections       — GET /frame/rejections[/summary]: organ rejection telemetry

DITEMPA BUKAN DIBERI — Forged, Not Given.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Literal

from fastmcp import FastMCP
from pydantic import Field

FRAME_HOST = "127.0.0.1"
FRAME_PORT = 18085

mcp = FastMCP(
    name="frame-mcp",
    version="2026.11.18",
    instructions=(
        "FRAME — Observer organ for arifOS Federation. "
        "Authority: OBSERVE_ONLY. Drift detection, evidence gathering. "
        "Its output is evidence, never a verdict."
    ),
)


_VOLATILE_EV_KEYS = frozenset(
    {
        "timestamp",
        "measured_at",
        "recorded_at",
        "witnessed_at",
        "local_path",
        "display_name",
        "ev_id",
    }
)


def _strip_volatile_ev(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: _strip_volatile_ev(v)
            for k, v in obj.items()
            if k not in _VOLATILE_EV_KEYS
        }
    if isinstance(obj, list):
        return [_strip_volatile_ev(x) for x in obj]
    return obj


def _attach_evidence_identity(
    data: dict[str, Any],
    *,
    operation: str,
    query_id: str | None = None,
) -> dict[str, Any]:
    """Attach canonical ev_<sha256>, query_id, call_status, coverage_status, and confidence_class."""
    has_err = "error" in data
    call_status = "ERROR" if has_err else "OK"
    is_partial = (
        data.get("coverage_complete") is False
        or data.get("truncated") is True
        or data.get("overall_verdict") == "PARTIAL"
    )
    coverage_status = "unknown" if has_err else ("partial" if is_partial else "complete")
    confidence_class = "UNKNOWN" if has_err else ("PARTIAL" if is_partial else "OBSERVED")
    projection = {
        "provider": "frame",
        "operation": operation,
        "query_id": query_id,
        "call_status": call_status,
        "coverage_status": coverage_status,
        "payload": _strip_volatile_ev(data),
    }
    canon = json.dumps(
        projection, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    ev_id = f"ev_{hashlib.sha256(canon.encode('utf-8')).hexdigest()}"
    out = dict(data)
    out.setdefault("ev_id", ev_id)
    if query_id is not None:
        out.setdefault("query_id", query_id)
    out["call_status"] = call_status
    out["coverage_status"] = coverage_status
    out["confidence_class"] = confidence_class
    return out


def _frame_post(
    path: str, payload: dict[str, Any], *, query_id: str | None = None
) -> dict[str, Any]:
    """HTTP POST to FRAME daemon."""
    url = f"http://{FRAME_HOST}:{FRAME_PORT}{path}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return _attach_evidence_identity(
                json.loads(resp.read().decode()), operation=path, query_id=query_id
            )
    except urllib.error.HTTPError as e:
        return _attach_evidence_identity(
            {"error": str(e), "status_code": e.code}, operation=path, query_id=query_id
        )
    except urllib.error.URLError as e:
        return _attach_evidence_identity(
            {"error": f"FRAME daemon unreachable: {e.reason}"},
            operation=path,
            query_id=query_id,
        )


def _frame_get(path: str, *, query_id: str | None = None) -> dict[str, Any]:
    """HTTP GET to FRAME daemon."""
    url = f"http://{FRAME_HOST}:{FRAME_PORT}{path}"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            return _attach_evidence_identity(
                json.loads(resp.read().decode()), operation=path, query_id=query_id
            )
    except urllib.error.HTTPError as e:
        return _attach_evidence_identity(
            {"error": str(e), "status_code": e.code}, operation=path, query_id=query_id
        )
    except urllib.error.URLError as e:
        return _attach_evidence_identity(
            {"error": f"FRAME daemon unreachable: {e.reason}"},
            operation=path,
            query_id=query_id,
        )


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
)
def frame_health() -> dict[str, Any]:
    """FRAME organ self-health — chamber status, baseline info, version.
    Use for FRAME itself; for federation organ liveness use frame_probe.
    Read-only. OBSERVE_ONLY authority — evidence, never a verdict."""
    return _frame_get("/health")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True}
)
def frame_probe() -> dict[str, Any]:
    """Probe all federation organs — live point-in-time snapshot (up/down,
    latency, FQ state). For divergence from expected state use frame_drift;
    for history use frame_trend. Evidence only — never a verdict."""
    return _frame_get("/frame/probe")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True}
)
def frame_drift() -> dict[str, Any]:
    """Run full federation probe and compare against baselines — answers
    'what drifted from expected state?'. For the raw snapshot use frame_probe;
    for the baseline values themselves use frame_baseline; for AGENT-session
    metrics (not organs) use frame_behavioral_drift.
    OBSERVATIONAL_ONLY: drift is evidence, not a verdict."""
    return _frame_get("/frame/drift")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
)
def frame_baseline() -> dict[str, Any]:
    """Get the baseline metrics themselves — the expected-state reference for
    drift detection (all tracked organs and floors). For live comparison
    against these baselines use frame_drift. Read-only."""
    return _frame_get("/frame/baseline")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True}
)
def frame_trend(
    hours: int = Field(
        default=24, ge=1, le=168, description="Time window in hours (1-168, default 24)"
    ),
    start: str | None = Field(
        default=None,
        description="Optional ISO-8601 UTC start timestamp (enables untruncated explicit window)",
    ),
    end: str | None = Field(
        default=None,
        description="Optional ISO-8601 UTC end timestamp (enables untruncated explicit window)",
    ),
    metric: str = Field(
        default="fq",
        description="Metric series for explicit window summary (default 'fq')",
    ),
) -> dict[str, Any]:
    """Federation trend over a time window — FQ, organ health and latency as
    a time series. Use for 'how did it change?'; for the current instant use
    frame_probe. Evidence only — never a verdict.

    Args:
        hours: Time window in hours (1-168, default 24)
        start: Optional ISO-8601 UTC start timestamp
        end: Optional ISO-8601 UTC end timestamp
        metric: Metric series for explicit window summary (default 'fq')
    """
    params: dict[str, Any] = {"hours": hours}
    if start is not None:
        params["start"] = start
    if end is not None:
        params["end"] = end
    if metric and metric != "fq":
        params["metric"] = metric
    qs = urllib.parse.urlencode(params)
    return _frame_get(f"/frame/trend?{qs}")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True}
)
def frame_report(period: Literal["daily", "weekly"] = "daily") -> dict[str, Any]:
    """Generate the institutional health report — combines probe + drift +
    trend into one periodic evidence packet. For a single component call
    frame_probe / frame_drift / frame_trend directly. OBSERVATIONAL_ONLY —
    evidence, never a verdict.

    Args:
        period: 'daily' or 'weekly' (enum-enforced on the wire; invalid values are rejected)
    """
    return _frame_get(f"/frame/report/{period}")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
)
def frame_rsi_verify() -> dict[str, Any]:
    """Verify FRAME's own trend time-series — monotonicity and cross-restart
    integrity (F11 AUDITABILITY guard: detects silent rollback, truncation,
    replay of FRAME records). Not a probe of other organs — use frame_probe
    for that. Read-only, pure verification; evidence, never a verdict."""
    return _frame_get("/frame/rsi-verify")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
)
def frame_behavioral_drift(
    tool_calls: list[str] | None = None,
    agent_responses: list[str] | None = None,
    response_lengths: list[int] | None = None,
    receipt_bytes: int = 0,
    output_bytes: int = 0,
    shadow_triggers: int = 0,
    total_interactions: int = 0,
) -> dict[str, Any]:
    """Compute behavioral drift metrics for an AGENT SESSION (not organs —
    for organ deviation use frame_drift). Returns 5 metrics:
    tool_call_entropy, question_back_rate, verbosity_drift,
    receipt_output_ratio, shadow_activation_rate. Pure computation, no I/O.
    OBSERVATIONAL_ONLY — evidence, never a verdict.

    Args:
        tool_calls: List of tool names called in session
        agent_responses: List of agent response texts
        response_lengths: List of response lengths over time
        receipt_bytes: Total receipt metadata bytes
        output_bytes: Total useful output bytes
        shadow_triggers: Number of shadow checks triggered
        total_interactions: Total interactions in session
    """
    import sys

    sys.path.insert(0, "/root/arifOS/arifosmcp/tools")
    from frame_behavioral_drift import compute_all, report

    metrics = compute_all(
        tool_calls=tool_calls,
        agent_responses=agent_responses,
        response_lengths=response_lengths,
        receipt_bytes=receipt_bytes,
        output_bytes=output_bytes,
        shadow_triggers=shadow_triggers,
        total_interactions=total_interactions,
    )
    return {
        "authority": "OBSERVATIONAL_ONLY",
        "metrics": [
            {
                "metric_id": m.metric_id,
                "name": m.name,
                "value": m.value,
                "baseline": m.baseline,
                "threshold": m.threshold,
                "status": m.status,
                "interpretation": m.interpretation,
            }
            for m in metrics
        ],
        "alerts": [m.name for m in metrics if m.status == "ALERT"],
        "warnings": [m.name for m in metrics if m.status == "WARNING"],
        "report": report(metrics),
    }


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
)
def frame_witness(
    scope: Literal["consumption", "paths"] = "consumption",
) -> dict[str, Any]:
    """Read FRAME witness chamber output — compares organ truth against consumer
    paths or human-facing surfaces (`consumption` or `paths`). Read-only.
    OBSERVATIONAL_ONLY — evidence, never a verdict."""
    return _frame_get(f"/frame/witness/{scope}")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
)
def frame_rejections(
    hours: int = Field(
        default=24, ge=1, le=8760, description="Lookback window in hours (1-8760)"
    ),
    summary_only: bool = Field(
        default=True, description="Return counts summary only (default True)"
    ),
    organ: str | None = Field(
        default=None, description="Optional organ filter when summary_only=False"
    ),
) -> dict[str, Any]:
    """Read unified organ rejection telemetry across the federation.
    Read-only. OBSERVATIONAL_ONLY — evidence, never a verdict."""
    if summary_only:
        return _frame_get(f"/frame/rejections/summary?hours={hours}")
    params: dict[str, Any] = {"hours": hours}
    if organ:
        params["organ"] = organ
    return _frame_get(f"/frame/rejections?{urllib.parse.urlencode(params)}")


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}
)
def frame_witness_action(
    action_id: str = Field(..., description="Unique action ID being witnessed"),
    target_path: str = Field(
        ..., description="Staging target file path inside witness reach"
    ),
    outcome: Literal["ALLOWED", "DENIED"] = Field(
        ..., description="Claimed outcome: ALLOWED or DENIED"
    ),
    before_sha256: str | None = Field(
        default=None, description="Target SHA-256 captured before the attempt"
    ),
    before_exists: bool | None = Field(
        default=None, description="Whether target existed before the attempt"
    ),
    expected_sha256: str | None = Field(
        default=None, description="Expected SHA-256 after an ALLOWED mutation"
    ),
    kernel_verdict: str | None = Field(
        default=None, description="Kernel decision (SEAL, HOLD, VOID, etc.)"
    ),
    executor_receipt_id: str | None = Field(
        default=None, description="Executor receipt ID for ALLOWED actions"
    ),
    query_id: str | None = Field(
        default=None, description="Optional CHRON query_<sha256> reality coordinate"
    ),
) -> dict[str, Any]:
    """Per-action witness: independently read target_path and match against
    action_id, kernel_verdict, and executor_receipt_id. OBSERVATIONAL_ONLY."""
    return _frame_post(
        "/frame/witness/action",
        {
            "action_id": action_id,
            "target_path": target_path,
            "outcome": outcome,
            "before_sha256": before_sha256,
            "before_exists": before_exists,
            "expected_sha256": expected_sha256,
            "kernel_verdict": kernel_verdict,
            "executor_receipt_id": executor_receipt_id,
            "query_id": query_id,
        },
        query_id=query_id,
    )


def _frame_arifflow_wrap(inner: Any) -> Any:
    """P1-5 receipt federation: wrap ``mcp.call_tool`` so every dispatched FRAME
    call emits a fire-and-forget FlowReceipt → arifFlow :7073/ingest.

    Mirrors WEALTH ``_telemetry_wrapped`` / GEOX obs / A-FORGE arifFlowBridge.
    FAIL-OPEN BY DESIGN: receipt failure never blocks or fails a FRAME call;
    posted from a daemon thread with a 1s budget. FRAME_ARIFFLOW=off disables.
    FRAME is OBSERVE_ONLY — every receipt is epistemic_label=Observation,
    step_type=Execute, floor_verdict=Pass (its output is evidence, never a
    verdict). Tool NAME only, never arguments.
    """
    import time as _time

    async def wrapper(name, arguments=None, **kwargs):
        # FastMCP re-enters self.call_tool(..., run_middleware=False) from inside
        # the middleware composition — receipt ONLY the outer wire entry so each
        # client call produces exactly one FlowReceipt (the inner pass-through is
        # the same call, not a second one).
        outer = kwargs.get("run_middleware", True) is not False
        start = _time.perf_counter()
        try:
            result = await inner(name, arguments, **kwargs)
            if outer:
                _frame_arifflow_emit(
                    name, (_time.perf_counter() - start) * 1000.0, True
                )
            return result
        except BaseException:
            if outer:
                _frame_arifflow_emit(
                    name, (_time.perf_counter() - start) * 1000.0, False
                )
            raise

    return wrapper


def _frame_arifflow_emit(tool_name: str, duration_ms: float, ok: bool) -> None:
    import os as _os

    if _os.environ.get("FRAME_ARIFFLOW", "on").lower() == "off":
        return

    def _post() -> None:
        try:
            import json as _json
            import uuid
            from datetime import datetime, timezone
            from urllib.request import Request, urlopen

            payload = {
                "receipt_id": str(uuid.uuid4()),
                "previous_receipt_hash": None,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "actor_id": "frame-organ",
                "session_id": f"frame-{str(tool_name)[:40]}",
                "session_token": None,
                "step_type": "Execute",
                "topology_id": None,
                "lane_id": None,
                "step_number": 0,
                "routed_organ": "FRAME",
                "parent_receipt_ids": [],
                "cost_ns": int(duration_ms * 1_000_000),
                "preceding_verify_cost_ns": None,
                "epistemic_label": "Observation",
                "floor_verdict": "Pass" if ok else "Caution",
                "cooling_decision": "None",
                "tri_witness_votes": None,
                "merkle_root": None,
                "merkle_inclusion_proof": None,
                "payload": {
                    "emitter_tool": str(tool_name),
                    "ok": bool(ok),
                    "authority": "OBSERVATIONAL_ONLY",
                    "source": "frame_mcp_fastmcp._frame_arifflow_wrap",
                },
                "intent_reason": "FRAME observe-only tool call — P1-5 receipt federation",
                "expected_outcome": "Receipt visible in arifFlow per-actor census",
            }
            req = Request(
                "http://127.0.0.1:7073/ingest",
                data=_json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=1.0) as resp:
                resp.read()
        except Exception:
            pass

    try:
        import threading

        threading.Thread(target=_post, daemon=True, name="frame-arifflow-emit").start()
    except Exception:
        pass


mcp.call_tool = _frame_arifflow_wrap(mcp.call_tool)


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=18086, json_response=True)
