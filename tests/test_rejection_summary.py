"""Chamber 7 rejection summary — saturation, cause grouping and honest rate basis.

ZEN-REALITY-CLOSURE-20261220: before this, the summary read only the last
MAX_REJECTION_ENTRIES events, so a single repeating source (arifflow_fq
``fq_imbalance``) evicted every other organ from the counts and the headline
was a round "50,000". Raw records must never be altered by the summary.
"""

from __future__ import annotations

import json

import pytest

from frame_organ import rejection


def _ev(i: int, organ: str, source: str, event_type: str, detail: str, ts: str) -> dict:
    return {
        "timestamp": ts,
        "source": source,
        "organ": organ,
        "event_type": event_type,
        "severity": "medium",
        "detail": detail,
        "raw_ref": f"{organ}:{i}",
    }


def _write(path, events):
    with open(path, "w") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")


def _set_file(tmp_path, monkeypatch, events, cap=None):
    p = tmp_path / "rejections.jsonl"
    _write(p, events)
    monkeypatch.setattr(rejection, "REJECTION_FILE", str(p))
    if cap is not None:
        monkeypatch.setattr(rejection, "MAX_REJECTION_ENTRIES", cap)
    return p


def test_one_repeating_source_no_longer_evicts_other_organs(tmp_path, monkeypatch):
    """A flooding source must not push a small organ's rejections out of the counts."""
    events = [_ev(0, "geox", "geox_mcp", "rate_limit", "too many requests", "2026-12-19T00:00:00Z")]
    # 5,000 repeats AFTER the geox event — far past the old tail cap of 50 in this test.
    events += [
        _ev(
            i,
            "arifflow",
            "arifflow_fq",
            "fq_imbalance",
            f"Actor agent-{i % 25}: IMBALANCED, held=True, throttled=False",
            f"2026-12-19T01:{i // 60:02d}:{i % 60:02d}Z",
        )
        for i in range(5000)
    ]
    _set_file(tmp_path, monkeypatch, events, cap=50)

    s = rejection.get_rejection_summary(hours=24 * 30)

    assert s.by_organ["geox"] == 1, "small organ must still be counted over the full window"
    assert s.by_organ["arifflow"] == 5000
    assert s.window_events_total == 5001
    assert s.total_events == 5001


def test_repeats_collapse_into_causes_with_first_and_last_seen(tmp_path, monkeypatch):
    events = [
        _ev(
            1,
            "arifflow",
            "arifflow_fq",
            "fq_imbalance",
            "Actor a: IMBALANCED, held=True",
            "2026-12-19T00:00:00Z",
        ),
        _ev(
            2,
            "arifflow",
            "arifflow_fq",
            "fq_imbalance",
            "Actor b: IMBALANCED, held=True",
            "2026-12-19T00:05:00Z",
        ),
        _ev(
            3,
            "arifflow",
            "arifflow_fq",
            "fq_imbalance",
            "Actor a: IMBALANCED, held=True",
            "2026-12-19T06:00:00Z",
        ),
        _ev(
            4,
            "geox",
            "geox_mcp",
            "rate_limit",
            "too many requests id=deadbeef1234",
            "2026-12-19T07:00:00Z",
        ),
        _ev(
            5,
            "geox",
            "geox_mcp",
            "rate_limit",
            "too many requests id=cafe1234abcd",
            "2026-12-19T08:00:00Z",
        ),
    ]
    _set_file(tmp_path, monkeypatch, events)

    s = rejection.get_rejection_summary(hours=24 * 30)

    assert s.unique_causes == 3
    by_sig = {c["signature"]: c for c in s.top_causes}
    a = next(c for c in by_sig.values() if c["sample_detail"].startswith("Actor a"))
    assert a["count"] == 2
    assert a["first_seen"] == "2026-12-19T00:00:00Z" and a["last_seen"] == "2026-12-19T06:00:00Z"
    geox = next(c for c in by_sig.values() if c["organ"] == "geox")
    assert geox["count"] == 2, "volatile hex ids must not split one cause into many"
    assert s.top_causes[0]["count"] == 2, "busiest causes first"


def test_deduped_recent_shows_every_cause_not_just_the_flood(tmp_path, monkeypatch):
    events = [_ev(0, "wealth", "wealth_mcp", "hold", "lease refused", "2026-12-19T00:00:00Z")]
    events += [
        _ev(
            i,
            "arifflow",
            "arifflow_fq",
            "fq_imbalance",
            "Actor x: IMBALANCED, held=True",
            f"2026-12-19T0{i % 9}:{i:02d}:00Z",
        )
        for i in range(1, 60)
    ]
    _set_file(tmp_path, monkeypatch, events)

    s = rejection.get_rejection_summary(hours=24 * 30)

    assert all(e["organ"] == "arifflow" for e in s.recent_events), "raw tail is the flood"
    organs = {e["organ"] for e in s.deduped_recent_events}
    assert organs == {"wealth", "arifflow"}


def test_saturation_and_rate_basis_are_explicit(tmp_path, monkeypatch):
    events = [
        _ev(
            i,
            "arifflow",
            "arifflow_fq",
            "fq_imbalance",
            "Actor x: IMBALANCED, held=True",
            f"2026-12-19T00:{i:02d}:00Z",
        )
        for i in range(10)
    ]
    _set_file(tmp_path, monkeypatch, events, cap=10)

    s = rejection.get_rejection_summary(hours=24 * 30)

    assert s.saturated is True and s.saturation_threshold == 10
    assert s.truncated is False
    rr = s.rejection_rate["arifflow"]
    assert rr["calls_observed"] == "UNKNOWN" and rr["basis"] == "rejection_count_only"
    assert s.measurement["per_organ_call_totals"] == "UNKNOWN"


def test_raw_records_untouched_and_window_filter_respected(tmp_path, monkeypatch):
    import datetime as _dt

    now = _dt.datetime.now(_dt.timezone.utc)
    inside = (now - _dt.timedelta(hours=1)).isoformat()
    events = [
        _ev(1, "a", "s", "t", "old", "2026-01-01T00:00:00Z"),
        _ev(2, "a", "s", "t", "new", inside),
    ]
    p = _set_file(tmp_path, monkeypatch, events)
    before = p.read_bytes()

    s = rejection.get_rejection_summary(hours=24)
    assert s.window_events_total == 1, "events before the window are excluded from counts"
    assert p.read_bytes() == before, "the summary must never rewrite the audit trail"
    loaded = rejection.load_rejections(limit=10)
    assert len(loaded) == 2, "raw loading still returns every record"


@pytest.mark.parametrize(
    "detail,expected",
    [
        ("too many requests id=deadbeef1234", "too many requests id=<hex>"),
        ("Actor 12345: held", "Actor <n>: held"),
    ],
)
def test_normalize_detail(detail, expected):
    assert rejection.normalize_detail(detail) == expected
