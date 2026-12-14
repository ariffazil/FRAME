"""
FRAME — Chamber 5: ALERT
Threshold-based escalation. Routes drift events to SIGNAL kabarkan.
"""

import asyncio
import hashlib
import json
import os
import time

import httpx

from .compare import DriftReport, DriftSignal
from .config import SIGNAL_URL, PROBE_TIMEOUT_SECONDS

_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "NONE": 4}
ALERT_STATE_PATH = "/var/lib/frame/alert_state.json"  # ReadWritePaths-sanctioned (ProtectHome blocks /root)


def _sort_signals(signals: list[DriftSignal]) -> list[DriftSignal]:
    """Order signals most-severe first so CRITICAL root causes are never truncated."""
    return sorted(
        signals,
        key=lambda s: (_SEVERITY_ORDER.get(s.severity, 9), s.organ, s.metric),
    )


async def publish_drift_event(
    report: DriftReport,
    host: str = "127.0.0.1",
    port: int = 4222,
    subject: str = "arifOS.frame.drift",
) -> dict:
    """Best-effort NATS PUB for drift events (fail-open, 1s timeout, zero extra deps)."""
    if report.overall_verdict == "STABLE" and report.total_drifts == 0:
        return {"published": False, "reason": "stable_no_event"}
    ordered = _sort_signals(report.signals)
    payload = json.dumps(
        {
            "source": "frame",
            "timestamp": report.timestamp,
            "overall_verdict": report.overall_verdict,
            "total_drifts": report.total_drifts,
            "top_signals": [s.model_dump() for s in ordered[:5]],
        },
        separators=(",", ":"),
    ).encode("utf-8")
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=1.0
        )
        try:
            await asyncio.wait_for(reader.readline(), timeout=1.0)
            frame = (
                b'CONNECT {"verbose":false,"pedantic":false,"name":"frame-organ"}\r\n'
                + f"PUB {subject} {len(payload)}\r\n".encode("ascii")
                + payload
                + b"\r\n"
            )
            writer.write(frame)
            await asyncio.wait_for(writer.drain(), timeout=1.0)
        finally:
            writer.close()
        return {"published": True, "subject": subject, "bytes": len(payload)}
    except Exception as exc:
        return {"published": False, "error": str(exc)[:120]}


async def escalate_drift(report: DriftReport) -> dict:
    """Escalate a drift report to SIGNAL for kabarkan dispatch."""
    if report.overall_verdict == "STABLE":
        return {"sent": False, "reason": "stable_no_alert"}

    ordered_signals = _sort_signals(report.signals)
    sig_str = "|".join(f"{s.organ}:{s.metric}:{s.severity}" for s in ordered_signals)
    sig_hash = hashlib.sha256(sig_str.encode("utf-8")).hexdigest()[:12]

    # SUPPRESS chamber (2026-08-15, observer-fatigue hardening; 2026-12-14 signature-scoped):
    # identical drift signature collapses to one alert per 24h window, while a
    # genuinely new organ-down or drift transition still fires immediately.
    state_path = ALERT_STATE_PATH
    key = f"DRIFT_INCIDENT_{report.overall_verdict}:{sig_hash}"
    now = time.time()
    try:
        with open(state_path) as fh:
            state = json.load(fh) if os.path.exists(state_path) else {}
    except Exception:
        state = {}

    has_organ_down = any(
        s.severity == "CRITICAL" and s.metric == "health" for s in ordered_signals
    )
    severity = "MEDIUM"
    is_breach = False
    requires_sovereign = False

    if report.overall_verdict == "CRITICAL" and has_organ_down:
        severity = "CRITICAL"
        requires_sovereign = True
    elif report.overall_verdict in ("CRITICAL", "DEGRADING"):
        # Operational drift (e.g. single-actor FQ drop or latency spike while organs
        # still answer HTTP 200) must NOT page the sovereign as CRITICAL.
        severity = "HIGH"
        requires_sovereign = False

    if state.get("key") == key and now - state.get("ts", 0) < 86400:
        return {"sent": False, "reason": "suppressed_duplicate_24h", "severity": severity}
    try:
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, "w") as fh:
            json.dump({"key": key, "ts": now}, fh)
    except Exception:
        pass

    # Build alert body (severity-sorted so CRITICAL cause is always visible first)
    signal_lines = [
        f"- {s.organ}/{s.metric}: {s.current_value} (was {s.baseline_value}) [{s.severity}]"
        for s in ordered_signals[:5]
    ]
    body = f"Drift detected: {report.total_drifts} signals\n" + "\n".join(signal_lines)

    title = f"FRAME: Federation {report.overall_verdict} — {report.total_drifts} drift signals"

    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                f"{SIGNAL_URL}/kabarkan/broadcast",
                json={
                    "title": title,
                    "body": body,
                    "source_organ": "frame",
                    "event_type": f"DRIFT_{report.overall_verdict}",
                    "severity": severity,
                    "is_constitutional_breach": is_breach,
                    "requires_sovereign": requires_sovereign,
                },
            )
            return (
                resp.json()
                if resp.status_code in (200, 202)
                else {"sent": False, "error": f"HTTP {resp.status_code}"}
            )
    except Exception as exc:
        return {"sent": False, "error": str(exc)[:120]}


async def alert_on_organ_down(organ: str, consecutive: int) -> dict:
    """Alert when an organ has been down for consecutive probes."""
    if consecutive < 2:
        return {"sent": False, "reason": "below_threshold"}

    severity = "CRITICAL" if consecutive >= 5 else "HIGH"

    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                f"{SIGNAL_URL}/kabarkan/broadcast",
                json={
                    "title": f"FRAME: {organ} DOWN — {consecutive} consecutive probes",
                    "body": f"Organ {organ} has been unreachable for {consecutive} consecutive probes.",
                    "source_organ": "frame",
                    "event_type": "ORGAN_DOWN",
                    "severity": severity,
                    "requires_sovereign": severity == "CRITICAL",
                },
            )
            return resp.json() if resp.status_code in (200, 202) else {"sent": False}
    except Exception:
        return {"sent": False, "error": "signal_unreachable"}
