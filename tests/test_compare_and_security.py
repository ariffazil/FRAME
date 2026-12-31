"""Adversarial & regression tests for FRAME compare P0 fix, baseline lock, and probe drift_count."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

import frame_organ.compare as compare_mod
import frame_organ.main as main_mod
from frame_organ.probe import FederationProbe, OrganProbe


def _make_probe(organs: list[OrganProbe], fq: dict | None = None) -> FederationProbe:
    healthy = sum(1 for o in organs if o.healthy)
    degraded = sum(1 for o in organs if o.status == "degraded")
    down = sum(1 for o in organs if o.status in ("down", "error"))
    return FederationProbe(
        timestamp="2026-12-28T01:00:00Z",
        total_organs=len(organs),
        healthy_organs=healthy,
        degraded_organs=degraded,
        down_organs=down,
        organs=organs,
        fq=fq,
    )


def _organ_probe(name: str, status: str, latency_ms: float = 10.0) -> OrganProbe:
    return OrganProbe(
        organ=name,
        port=18000,
        healthy=(status == "healthy"),
        status=status,
        latency_ms=latency_ms,
        details={},
    )


def test_all_organs_down_is_critical_regardless_of_baseline_health(monkeypatch):
    fake_baselines = {
        "arifos": {"health": "ok", "latency_ms": 100.0},
        "arifflow": {"health": "unknown", "latency_ms": 20.0},
        "well": {"health": "degraded", "latency_ms": 60.0},
        "kabarkan": {"health": "healthy", "latency_ms": 80.0},
        # "chron" intentionally absent (unbaselined)
    }
    monkeypatch.setattr(compare_mod, "get_organ_baseline", lambda o: fake_baselines.get(o))
    monkeypatch.setattr(compare_mod, "get_baseline", lambda: {"organs": fake_baselines, "federation": {"avg_fq": 1.0}})

    organs = [
        _organ_probe("arifos", "down"),
        _organ_probe("arifflow", "down"),
        _organ_probe("well", "down"),
        _organ_probe("kabarkan", "down"),
        _organ_probe("chron", "error"),
    ]
    report = compare_mod.compare_federation(_make_probe(organs))
    assert report.overall_verdict == "CRITICAL"
    assert report.total_drifts == len(organs)
    for sig in report.signals:
        assert sig.severity == "CRITICAL"
        assert sig.signal_class == "structural"
        assert sig.drift_delta == "DOWN"
    unbaselined_sig = [s for s in report.signals if s.organ == "chron"][0]
    assert unbaselined_sig.baseline_value == "unbaselined"


def test_degraded_against_ok_baseline_emits_medium_structural_signal(monkeypatch):
    fake_baselines = {"arifos": {"health": "ok", "latency_ms": 100.0}}
    monkeypatch.setattr(compare_mod, "get_organ_baseline", lambda o: fake_baselines.get(o))
    monkeypatch.setattr(compare_mod, "get_baseline", lambda: {"organs": fake_baselines, "federation": {"avg_fq": 1.0}})

    report = compare_mod.compare_federation(_make_probe([_organ_probe("arifos", "degraded", latency_ms=50.0)]))
    assert report.overall_verdict == "DRIFTING"
    assert report.total_drifts == 1
    assert report.signals[0].severity == "MEDIUM"
    assert report.signals[0].drift_delta == "DEGRADED"
    assert report.signals[0].signal_class == "structural"


def test_latency_warnings_do_not_trigger_critical(monkeypatch):
    fake_baselines = {"arifos": {"health": "ok", "latency_ms": 50.0}}
    monkeypatch.setattr(compare_mod, "get_organ_baseline", lambda o: fake_baselines.get(o))
    monkeypatch.setattr(compare_mod, "get_baseline", lambda: {"organs": fake_baselines, "federation": {"avg_fq": 1.0}})

    report = compare_mod.compare_federation(_make_probe([_organ_probe("arifos", "healthy", latency_ms=500.0)]))
    assert report.overall_verdict == "STABLE"
    assert report.total_drifts == 0
    assert report.total_latency_warnings == 1
    assert report.latency_signals[0].signal_class == "latency"
    assert report.latency_signals[0].severity == "LOW"


def test_baseline_post_locked_returns_403_and_does_not_mutate(monkeypatch, tmp_path):
    bl_file = tmp_path / "baseline.json"
    original = {"organs": {"arifos": {"health": "ok"}}}
    bl_file.write_text(json.dumps(original))

    called = []
    monkeypatch.delenv("FRAME_ALLOW_BASELINE_MUTATION", raising=False)
    monkeypatch.setattr(main_mod, "update_organ_baseline", lambda o, m: called.append((o, m)))

    client = TestClient(main_mod.app)
    resp = client.post("/frame/baseline/arifos", json={"health": "hacked"})
    assert resp.status_code == 403
    assert "locked" in resp.json()["error"].lower()
    assert called == []
    assert json.loads(bl_file.read_text()) == original


def test_probe_records_nonzero_drift_count_when_organ_down(monkeypatch):
    fake_baselines = {"arifos": {"health": "ok", "latency_ms": 50.0}}
    monkeypatch.setattr(compare_mod, "get_organ_baseline", lambda o: fake_baselines.get(o))
    monkeypatch.setattr(compare_mod, "get_baseline", lambda: {"organs": fake_baselines, "federation": {"avg_fq": 1.0}})

    captured = []
    monkeypatch.setattr(main_mod, "append_trend", lambda pt: captured.append(pt))

    async def fake_probe():
        return _make_probe([_organ_probe("arifos", "down")])

    monkeypatch.setattr(main_mod, "probe_federation", fake_probe)

    res = asyncio.run(main_mod.frame_probe())
    assert res["down_organs"] == 1
    assert len(captured) == 1
    assert captured[0].drift_count >= 1
