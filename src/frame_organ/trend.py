"""
FRAME — Chamber 4: TREND
Time-series aggregation. Detects improvement/decay/oscillation patterns.
"""

import hashlib
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel

from .config import TREND_FILE, MAX_TREND_ENTRIES


class TrendPoint(BaseModel):
    timestamp: str
    epoch: float
    fq: Optional[float] = None
    organs_up: int = 0
    organs_total: int = 0
    avg_latency_ms: float = 0
    drift_count: int = 0
    verdict: str = "UNKNOWN"


class TrendGap(BaseModel):
    from_ts: str
    to_ts: str
    gap_seconds: float


class TrendSeries(BaseModel):
    organ: str
    points: list[TrendPoint]
    direction: str  # "IMPROVING" | "STABLE" | "DECAYING" | "OSCILLATING"
    slope: float  # rate of change per hour
    total_points: int = 0
    gap_count: int = 0
    max_gap_seconds: float = 0.0
    continuity_status: str = "OK"  # "OK" | "CAUTION"
    gaps: list[TrendGap] = []
    window_start: Optional[str] = None
    window_end: Optional[str] = None
    sample_count: int = 0
    truncated: bool = False
    # Explicitly record truncation vs actual time window returned (Defect #4).
    requested_hours: Optional[int] = None
    requested_window: Optional[str] = None
    observed_window: Optional[dict[str, Optional[str]]] = None
    returned_window: Optional[dict[str, Optional[str]]] = None
    actual_hours_returned: float = 0.0
    returned_points_count: int = 0
    returned_window_start: Optional[str] = None
    returned_window_end: Optional[str] = None
    coverage_complete: bool = True
    coverage: str = "complete"
    metric_name: str = "fq"
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    ev_id: str = ""


def _ensure_dir():
    os.makedirs(os.path.dirname(TREND_FILE), exist_ok=True)


def append_trend(point: TrendPoint):
    """Append a trend point to the time-series log."""
    _ensure_dir()
    with open(TREND_FILE, "a") as f:
        f.write(point.model_dump_json() + "\n")

    # Prune old entries if over max
    _prune_trends()


def _prune_trends():
    """Keep only the most recent MAX_TREND_ENTRIES."""
    try:
        with open(TREND_FILE) as f:
            lines = f.readlines()
        if len(lines) > MAX_TREND_ENTRIES:
            with open(TREND_FILE, "w") as f:
                f.writelines(lines[-MAX_TREND_ENTRIES:])
    except FileNotFoundError:
        pass


def read_trends(limit: int = 100) -> list[TrendPoint]:
    """Read recent trend points."""
    try:
        with open(TREND_FILE) as f:
            lines = f.readlines()[-limit:]
        points = []
        for line in lines:
            line = line.strip()
            if line:
                try:
                    points.append(TrendPoint(**json.loads(line)))
                except Exception:
                    pass
        return points
    except FileNotFoundError:
        return []


def compute_trend(points: list[TrendPoint]) -> tuple[str, float]:
    """
    Compute trend direction and slope from a list of points.
    Uses simple linear regression on epoch vs FQ.
    Returns (direction, slope_per_hour).
    """
    if len(points) < 2:
        return ("STABLE", 0.0)

    n = len(points)
    epochs = [p.epoch for p in points]
    fqs = [p.fq or 1.0 for p in points]

    mean_x = sum(epochs) / n
    mean_y = sum(fqs) / n

    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(epochs, fqs))
    den = sum((x - mean_x) ** 2 for x in epochs)

    if den == 0:
        return ("STABLE", 0.0)

    slope = num / den
    # Convert to slope per hour (epoch is in seconds)
    slope_per_hour = slope * 3600

    # Direction classification
    if abs(slope_per_hour) < 0.001:
        direction = "STABLE"
    elif slope_per_hour > 0:
        direction = "IMPROVING"
    else:
        direction = "DECAYING"

    # Detect oscillation: alternating signs
    if n >= 4:
        sign_changes = sum(
            1 for i in range(1, n) if (fqs[i] - fqs[i - 1]) * (fqs[i - 1] - fqs[i - 2]) < 0
        )
        if sign_changes >= n // 2:
            direction = "OSCILLATING"

    return (direction, round(slope_per_hour, 6))


def analyze_trend_gaps(points: list[TrendPoint], gap_threshold_s: float = 600.0) -> tuple[list[TrendGap], float, str]:
    """Identify windows between consecutive trend samples exceeding gap_threshold_s."""
    if len(points) < 2:
        return ([], 0.0, "OK")
    ordered = sorted(points, key=lambda p: p.epoch)
    gaps: list[TrendGap] = []
    max_gap = 0.0
    for prev, cur in zip(ordered, ordered[1:]):
        delta = cur.epoch - prev.epoch
        if delta > max_gap:
            max_gap = delta
        if delta > gap_threshold_s:
            gaps.append(
                TrendGap(
                    from_ts=prev.timestamp,
                    to_ts=cur.timestamp,
                    gap_seconds=round(delta, 1),
                )
            )
    status = "CAUTION" if gaps else "OK"
    return (gaps, round(max_gap, 1), status)


def _read_all_trends() -> list[TrendPoint]:
    """Read all trend points without truncation (used for explicit start/end windows)."""
    try:
        with open(TREND_FILE) as f:
            lines = f.readlines()
        points = []
        for line in lines:
            line = line.strip()
            if line:
                try:
                    points.append(TrendPoint(**json.loads(line)))
                except Exception:
                    pass
        return points
    except FileNotFoundError:
        return []


def _parse_iso_epoch(raw: str) -> float:
    dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def get_federation_trend(
    hours: int = 24,
    start: Optional[str] = None,
    end: Optional[str] = None,
    metric: str = "fq",
) -> TrendSeries:
    """Get federation-wide trend over an explicit [start, end] window or trailing hours.

    When ``start`` or ``end`` is supplied, NO 50-point truncation occurs
    (``truncated=False``) so downstream verifiers (e.g. CHRON) evaluate the full window.
    """
    explicit_window = bool(start or end)
    if explicit_window:
        all_points = _read_all_trends()
        start_epoch = _parse_iso_epoch(start) if start else float("-inf")
        end_epoch = _parse_iso_epoch(end) if end else float("inf")
        recent = sorted(
            [p for p in all_points if start_epoch <= p.epoch <= end_epoch],
            key=lambda p: p.epoch,
        )
        returned_points = recent
        truncated = False
        win_start = start or (recent[0].timestamp if recent else None)
        win_end = end or (recent[-1].timestamp if recent else None)
    else:
        all_points = read_trends(limit=500)
        cutoff = time.time() - (hours * 3600)
        recent = [p for p in all_points if p.epoch > cutoff]
        returned_points = recent[-50:]  # Legacy cap for trailing hours mode
        truncated = len(recent) > 50
        win_start = recent[0].timestamp if recent else None
        win_end = recent[-1].timestamp if recent else None

    metric_vals = [
        float(v)
        for p in recent
        if (v := getattr(p, metric, None)) is not None and isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    min_val = min(metric_vals) if metric_vals else None
    max_val = max(metric_vals) if metric_vals else None

    direction, slope = compute_trend(recent)
    gaps, max_gap, continuity = analyze_trend_gaps(recent)

    ev_material = json.dumps(
        {
            "metric": metric,
            "window_start": win_start,
            "window_end": win_end,
            "sample_count": len(recent),
            "min_value": min_val,
            "max_value": max_val,
            "gap_count": len(gaps),
            "epochs": [round(p.epoch, 3) for p in recent],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    ev_id = "ev_" + hashlib.sha256(ev_material.encode("utf-8")).hexdigest()[:16]

    actual_hours = (
        round((returned_points[-1].epoch - returned_points[0].epoch) / 3600.0, 2)
        if len(returned_points) >= 2
        else 0.0
    )
    ret_start = returned_points[0].timestamp if returned_points else None
    ret_end = returned_points[-1].timestamp if returned_points else None

    return TrendSeries(
        organ="federation",
        points=returned_points,
        direction=direction,
        slope=slope,
        total_points=len(recent),
        gap_count=len(gaps),
        max_gap_seconds=max_gap,
        continuity_status=continuity,
        gaps=gaps if explicit_window else gaps[-20:],
        window_start=win_start,
        window_end=win_end,
        sample_count=len(recent),
        truncated=truncated,
        metric_name=metric,
        min_value=min_val,
        max_value=max_val,
        ev_id=ev_id,
        requested_hours=None if explicit_window else hours,
        requested_window=(f"{win_start}..{win_end}" if explicit_window else f"{hours}h"),
        observed_window={"start": win_start, "end": win_end},
        returned_window={"start": ret_start, "end": ret_end},
        actual_hours_returned=actual_hours,
        returned_points_count=len(returned_points),
        returned_window_start=ret_start,
        returned_window_end=ret_end,
        coverage_complete=not truncated,
        coverage="partial" if truncated else "complete",
    )
