"""Failing-first tests for FRAME privacy allowlist (#1) & honesty (#4)."""
from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from frame_organ.compare import compare_federation, compare_organ
from frame_organ.probe import FederationProbe, OrganProbe, probe_organ
from frame_organ.report import generate_report
from frame_organ.trend import TrendPoint, get_federation_trend

FORBIDDEN_HUMAN_KEYS = {"metrics", "sleep", "stress", "mood", "energy", "fatigue", "clarity", "well_score", "owner_summary", "human_lanes", "human_substrate"}
ALLOWLIST_PROBE_KEYS = {"organ", "port", "healthy", "status", "latency_ms", "version", "tool_count", "probe_path", "error"}


def test_probe_organ_allowlist_strips_human_data():
    fake_payload = {
        "status": "healthy",
        "version": "v2026-12-21",
        "tool_count": 10,
        "well_score": 65.0,
        "clarity": 8.5,
        "metrics": {"sleep": {"last_night_hours": 8.0}, "stress": {"subjective_load": 2.0}},
        "owner_summary": "private summary",
    }

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "application/json"}

        def json(self):
            return fake_payload

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            return _FakeResp()

    import asyncio

    with patch.object(httpx, "AsyncClient", _FakeClient):
        p = asyncio.run(probe_organ("well", 18083))
    dumped = p.model_dump()
    assert set(dumped.keys()) <= ALLOWLIST_PROBE_KEYS, f"Extra keys leaked: {set(dumped.keys()) - ALLOWLIST_PROBE_KEYS}"
    assert not (FORBIDDEN_HUMAN_KEYS & set(dumped.keys()))
    assert dumped["version"] == "v2026-12-21"
    assert dumped["tool_count"] == 10


def test_compare_federation_partial_coverage_never_stable():
    organs = [
        OrganProbe(organ=f"org_{i}", port=8000 + i, healthy=True, status="healthy", latency_ms=10.0)
        for i in range(15)
    ]
    probe = FederationProbe(
        timestamp="2026-12-28T12:00:00Z",
        total_organs=15,
        healthy_organs=15,
        degraded_organs=0,
        down_organs=0,
        organs=organs,
        fq={"quotient": 2.0, "verdict": "FLOWING"},
    )
    fake_bl = {
        "federation": {"avg_fq": 1.0},
        "organs": {f"org_{i}": {"health": "healthy", "latency_ms": 50.0, "tool_count": 5} for i in range(9)},
    }
    with patch("frame_organ.compare.get_baseline", return_value=fake_bl), \
         patch("frame_organ.compare.get_organ_baseline", side_effect=lambda name: fake_bl["organs"].get(name)):
        report = compare_federation(probe)

    assert report.call_status == "OK"
    assert report.baseline_coverage == "9/15"
    assert report.coverage_complete is False
    assert report.overall_verdict == "PARTIAL"
    assert len(report.unbaselined_organs) == 6


def test_compare_organ_detects_tool_count_drift():
    p = OrganProbe(organ="geox", port=8081, healthy=True, status="healthy", latency_ms=50.0, tool_count=29)
    with patch("frame_organ.compare.get_organ_baseline", return_value={"health": "healthy", "latency_ms": 50.0, "tool_count": 27}):
        signals = compare_organ(p)
    tc = [s for s in signals if s.metric == "tool_count"]
    assert len(tc) == 1
    assert tc[0].signal_class == "structural"
    assert tc[0].baseline_value == "27"
    assert tc[0].current_value == "29"
    assert tc[0].drift_delta == "+2"


def test_trend_truncated_reports_actual_hours_returned(tmp_path):
    now = time.time()
    # 80 points spanning 8 hours (1 point every 6 min); cap 50 returns last ~4.9h
    pts = [
        TrendPoint(
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - (79 - i) * 360)),
            epoch=now - (79 - i) * 360,
            fq=2.0,
            organs_up=15,
            organs_total=15,
            avg_latency_ms=50.0,
            drift_count=0,
            verdict="FLOWING",
        )
        for i in range(80)
    ]
    with patch("frame_organ.trend.read_trends", return_value=pts):
        ts = get_federation_trend(hours=24)
    assert ts.truncated is True
    assert ts.requested_hours == 24
    assert ts.returned_points_count == 50
    assert ts.coverage_complete is False
    assert 4.8 <= ts.actual_hours_returned <= 5.0


def test_report_never_calls_partial_stable():
    from frame_organ.compare import DriftReport

    dr = DriftReport(
        timestamp="2026-12-28T12:00:00Z",
        total_drifts=0,
        signals=[],
        overall_verdict="PARTIAL",
        call_status="OK",
        baseline_coverage="9/15",
        baselined_organs_count=9,
        probed_organs_count=15,
        unbaselined_organs=["a", "b", "c", "d", "e", "f"],
        coverage_complete=False,
    )
    rep = generate_report(drift=dr, period="daily")
    assert rep.seal_ready is False
    assert not any("federation is STABLE" in r for r in rep.recommendations)
    assert rep.drift_summary["baseline_coverage"] == "9/15"


def test_fastmcp_envelope_separates_call_and_coverage():
    pytest.importorskip("fastmcp")
    mcp_path = Path(__file__).resolve().parent.parent / "mcp" / "frame_mcp_fastmcp.py"
    spec = importlib.util.spec_from_file_location("frame_mcp_fastmcp_mod", mcp_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod._attach_evidence_identity(
        {"overall_verdict": "PARTIAL", "coverage_complete": False, "baseline_coverage": "9/15"},
        operation="/frame/drift",
    )
    assert out["call_status"] == "OK"
    assert out["coverage_status"] == "partial"

    out_tr = mod._attach_evidence_identity(
        {"truncated": True, "requested_hours": 24, "actual_hours_returned": 2.97},
        operation="/frame/trend?hours=24",
    )
    assert out_tr["call_status"] == "OK"
    assert out_tr["coverage_status"] == "partial"


def test_probe_organ_strips_nested_private_canary():
    fake_payload = {
        "status": "healthy",
        "version": "v2026-12-28",
        "tool_count": 10,
        "nested": {"private_canary": "CANARY_SECRET_XYZ_999", "sleep": 7.5},
        "unknown_upstream_field": "LEAK_CANARY",
    }

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "application/json"}

        def json(self):
            return fake_payload

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            return _FakeResp()

    import asyncio
    import json

    with patch.object(httpx, "AsyncClient", _FakeClient):
        p = asyncio.run(probe_organ("well", 18083))
    serialized = json.dumps(p.model_dump())
    assert "CANARY_SECRET_XYZ_999" not in serialized
    assert "LEAK_CANARY" not in serialized
    assert "unknown_upstream_field" not in serialized


def test_compare_federation_tracks_legacy_baselined_organs():
    organs = [
        OrganProbe(organ="arifos", port=8088, healthy=True, status="healthy", latency_ms=10.0),
    ]
    probe = FederationProbe(
        timestamp="2026-12-28T12:00:00Z",
        total_organs=1,
        healthy_organs=1,
        degraded_organs=0,
        down_organs=0,
        organs=organs,
        fq={"quotient": 2.0, "verdict": "FLOWING"},
    )
    fake_bl = {
        "federation": {"avg_fq": 1.0},
        "organs": {
            "arifos": {"health": "healthy", "latency_ms": 50.0},
            "retired_legacy": {"health": "healthy", "latency_ms": 50.0},
        },
    }
    with patch("frame_organ.compare.get_baseline", return_value=fake_bl), \
         patch("frame_organ.compare.get_organ_baseline", side_effect=lambda name: fake_bl["organs"].get(name)):
        report = compare_federation(probe)
    assert report.legacy_baselined_organs == ["retired_legacy"]


def test_trend_exposes_window_fields_and_coverage():
    now = time.time()
    pts = [
        TrendPoint(
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - (79 - i) * 360)),
            epoch=now - (79 - i) * 360,
            fq=2.0,
            organs_up=15,
            organs_total=15,
            avg_latency_ms=50.0,
            drift_count=0,
            verdict="FLOWING",
        )
        for i in range(80)
    ]
    with patch("frame_organ.trend.read_trends", return_value=pts):
        ts = get_federation_trend(hours=24)
    assert ts.requested_window == "24h"
    assert ts.observed_window is not None
    assert ts.returned_window is not None
    assert ts.coverage == "partial"
