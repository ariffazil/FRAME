"""
FRAME — Chamber 7: REJECTION
Unified rejection telemetry across all federation organs.
Reads from /var/lib/frame/rejections.jsonl (populated by rejection_collector.py).

ZEN-REALITY-CLOSURE-20261220 (333-AGI) — saturation + dedup fix:
  Before this change the summary only ever saw the LAST ``MAX_REJECTION_ENTRIES``
  events of the window. One repeating source (arifflow_fq ``fq_imbalance``:
  ~25 actors x every 5 min = ~50k/7d) filled that tail and every other organ's
  rejections silently fell out of the counts, while the headline read a round
  "50,000". Now:
    * aggregates are computed over the FULL requested window (bounded memory:
      per-cause aggregates + a small tail deque), so no organ is crowded out;
    * ``saturated`` / ``window_events_total`` say explicitly when a window is
      over the material threshold (50k in 7d) instead of a cap hiding it;
    * ``top_causes`` groups repeated events into causes with first/last seen,
      so one repeating signal reads as ONE cause with a count, not 50k events;
    * ``deduped_recent_events`` shows the latest event per cause;
    * ``measurement`` labels the rate basis honestly: per-organ call totals are
      not measured (UNKNOWN), so ``rejection_rate`` is a count per period.
  Raw records are never rewritten or dropped here — presentation is deduped,
  not the audit trail.
"""

import datetime
import json
import os
import re
import time
from collections import Counter, defaultdict, deque
from typing import Optional

from pydantic import BaseModel, Field

REJECTION_FILE = os.getenv("FRAME_REJECTION_FILE", "/var/lib/frame/rejections.jsonl")
MAX_REJECTION_ENTRIES = int(os.getenv("FRAME_MAX_REJECTIONS", "50000"))
# Safety bound on lines scanned per summary call (the file is append-only and
# grows with the fleet). Exceeding it sets ``truncated`` — reported, never hidden.
MAX_SCAN_LINES = int(os.getenv("FRAME_MAX_SCAN_LINES", "5000000"))
CAUSE_FIELDS = ("organ", "source", "event_type", "severity")
TOP_CAUSES = 10


class RejectionEvent(BaseModel):
    timestamp: str
    source: str
    organ: str
    event_type: str
    severity: str
    detail: str
    raw_ref: str = ""


class CauseAggregate(BaseModel):
    """One repeated rejection cause: same organ/source/type/severity/detail shape."""

    signature: str
    organ: str
    source: str
    event_type: str
    severity: str
    count: int
    first_seen: str
    last_seen: str
    sample_detail: str = ""


class RejectionSummary(BaseModel):
    timestamp: str
    total_events: int
    by_organ: dict
    by_type: dict
    by_severity: dict
    by_source: dict
    recent_events: list
    rejection_rate: dict
    # ── 2026-12-20 additions (all defaulted: existing consumers keep working) ──
    saturated: bool = False
    truncated: bool = False
    saturation_threshold: int = MAX_REJECTION_ENTRIES
    window_events_total: int = 0
    unique_causes: int = 0
    top_causes: list = Field(default_factory=list)
    deduped_recent_events: list = Field(default_factory=list)
    measurement: dict = Field(default_factory=dict)


def normalize_detail(detail: str) -> str:
    """Collapse volatile identifiers so the same recurring condition shares a cause."""
    d = re.sub(r"[0-9a-fA-F]{8,}", "<hex>", detail or "")
    d = re.sub(r"\d{4,}", "<n>", d)
    return d[:200]


def cause_signature(ev: dict) -> str:
    parts = [str(ev.get(k, "unknown")) for k in CAUSE_FIELDS]
    parts.append(normalize_detail(str(ev.get("detail", ""))))
    return "|".join(parts)


def _match(
    ev: dict,
    organ: Optional[str],
    source: Optional[str],
    severity: Optional[str],
    since: Optional[str],
) -> bool:
    if organ and ev.get("organ") != organ:
        return False
    if source and ev.get("source") != source:
        return False
    if severity and ev.get("severity") != severity:
        return False
    if since and str(ev.get("timestamp", "")) < since:
        return False
    return True


def iter_rejections():
    """Yield every parseable record in the file (append-only audit trail)."""
    if not os.path.exists(REJECTION_FILE):
        return
    with open(REJECTION_FILE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def load_rejections(
    limit: int = 100,
    organ: Optional[str] = None,
    source: Optional[str] = None,
    severity: Optional[str] = None,
    since: Optional[str] = None,
) -> list[dict]:
    """Load rejection events (most recent ``limit`` after filters)."""
    events = [ev for ev in iter_rejections() if _match(ev, organ, source, severity, since)]
    return events[-limit:]


def aggregate_rejections(since: Optional[str] = None, tail: int = 20) -> dict:
    """One pass over the audit file: full-window counts + per-cause aggregates + tail.

    Memory is bounded by the number of distinct causes plus ``tail`` events.
    """
    by_organ: Counter = Counter()
    by_type: Counter = Counter()
    by_severity: Counter = Counter()
    by_source: Counter = Counter()
    causes: dict = {}
    latest_by_cause: dict = {}
    recent: deque = deque(maxlen=tail)
    total = 0
    scanned = 0
    for ev in iter_rejections():
        scanned += 1
        if scanned > MAX_SCAN_LINES:
            break
        if since and str(ev.get("timestamp", "")) < since:
            continue
        total += 1
        by_organ[ev.get("organ", "unknown")] += 1
        by_type[ev.get("event_type", "unknown")] += 1
        by_severity[ev.get("severity", "unknown")] += 1
        by_source[ev.get("source", "unknown")] += 1
        sig = cause_signature(ev)
        latest_by_cause[sig] = ev  # latest per cause over the FULL window, not just the tail
        ts = str(ev.get("timestamp", ""))
        c = causes.get(sig)
        if c is None:
            causes[sig] = {
                "signature": sig,
                "organ": ev.get("organ", "unknown"),
                "source": ev.get("source", "unknown"),
                "event_type": ev.get("event_type", "unknown"),
                "severity": ev.get("severity", "unknown"),
                "count": 1,
                "first_seen": ts,
                "last_seen": ts,
                "sample_detail": str(ev.get("detail", ""))[:200],
            }
        else:
            c["count"] += 1
            if ts and ts > c["last_seen"]:
                c["last_seen"] = ts
            if ts and ts < c["first_seen"]:
                c["first_seen"] = ts
        recent.append(ev)
    truncated = scanned > MAX_SCAN_LINES
    top = sorted(causes.values(), key=lambda c: (-c["count"], c["signature"]))[:TOP_CAUSES]
    # Latest event per cause, busiest cause first — one noisy source cannot evict the rest.
    deduped = sorted(
        latest_by_cause.values(),
        key=lambda e: -causes.get(cause_signature(e), {}).get("count", 0),
    )
    return {
        "by_organ": dict(by_organ),
        "by_type": dict(by_type),
        "by_severity": dict(by_severity),
        "by_source": dict(by_source),
        "recent_events": list(recent),
        "window_events_total": total,
        "unique_causes": len(causes),
        "top_causes": top,
        "deduped_recent_events": deduped,
        "truncated": truncated,
    }


def get_rejection_summary(hours: int = 24) -> RejectionSummary:
    """Generate rejection summary for the last N hours (full window, cause-grouped)."""
    cutoff = (
        datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)
    ).isoformat()

    agg = aggregate_rejections(since=cutoff)
    total = agg["window_events_total"]

    # Rejection rate per organ. Per-organ call totals are NOT measured by this
    # chamber, so a true rate cannot be computed: report the count per period and
    # label the basis. Unknown stays UNKNOWN — never a zero that reads as a rate.
    rejection_rate = {}
    for organ, count in agg["by_organ"].items():
        rejection_rate[organ] = {
            "rejection_count": count,
            "period_hours": hours,
            "calls_observed": "UNKNOWN",
            "basis": "rejection_count_only",
        }

    return RejectionSummary(
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        total_events=total,
        by_organ=agg["by_organ"],
        by_type=agg["by_type"],
        by_severity=agg["by_severity"],
        by_source=agg["by_source"],
        recent_events=agg["recent_events"],
        rejection_rate=rejection_rate,
        saturated=total >= MAX_REJECTION_ENTRIES,
        truncated=agg["truncated"],
        saturation_threshold=MAX_REJECTION_ENTRIES,
        window_events_total=total,
        unique_causes=agg["unique_causes"],
        top_causes=[CauseAggregate(**c).model_dump() for c in agg["top_causes"]],
        deduped_recent_events=agg["deduped_recent_events"],
        measurement={
            "window_hours": hours,
            "since": cutoff,
            "rate_basis": "rejection_count_only",
            "per_organ_call_totals": "UNKNOWN",
            "grouping": "organ|source|event_type|severity|normalized_detail",
            "note": (
                "Counts cover the full window. One repeating condition appears as "
                "one cause with a count in top_causes; raw records are untouched."
            ),
        },
    )
