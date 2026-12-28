"""Adversarial evidence-contract tests for FRAME witness & trend (2026-12-28)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from frame_organ import trend, witness


def _setup_trusted_root(monkeypatch, tmp_path: Path) -> Path:
    root = tmp_path / "trusted"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(witness, "WITNESS_ROOTS", (str(root),))
    # Pytest's tmp_path lives under /tmp; narrow AGENT_WRITABLE_ROOTS only for the
    # synthetic trusted-root fixture while leaving production defaults untouched.
    assert "/var/tmp" in witness.AGENT_WRITABLE_ROOTS
    assert "/tmp" in witness.AGENT_WRITABLE_ROOTS
    monkeypatch.setattr(witness, "AGENT_WRITABLE_ROOTS", ("/var/tmp",))
    return root


def test_json_field_min_max_and_range(monkeypatch, tmp_path):
    root = _setup_trusted_root(monkeypatch, tmp_path)
    p = root / "metrics.json"
    p.write_text(json.dumps({"latency_ms": 120.0, "score": 93.9}))

    assert witness.claims_witness([{"text": "min pass", "evidence": {"check": "json_field", "path": str(p), "field": "latency_ms", "min": 100}}])["rows"][0]["status"] == "VERIFIED"
    assert witness.claims_witness([{"text": "min fail", "evidence": {"check": "json_field", "path": str(p), "field": "score", "min": 94}}])["rows"][0]["status"] == "CONTRADICTED"
    assert witness.claims_witness([{"text": "max pass", "evidence": {"check": "json_field", "path": str(p), "field": "latency_ms", "max": 150}}])["rows"][0]["status"] == "VERIFIED"
    assert witness.claims_witness([{"text": "max fail", "evidence": {"check": "json_field", "path": str(p), "field": "latency_ms", "max": 100}}])["rows"][0]["status"] == "CONTRADICTED"
    assert witness.claims_witness([{"text": "range pass", "evidence": {"check": "json_field", "path": str(p), "field": "latency_ms", "min": 100, "max": 150}}])["rows"][0]["status"] == "VERIFIED"
    assert witness.claims_witness([{"text": "range fail", "evidence": {"check": "json_field", "path": str(p), "field": "latency_ms", "min": 130, "max": 150}}])["rows"][0]["status"] == "CONTRADICTED"


def test_json_field_unknown_key_or_operator_is_unverifiable(monkeypatch, tmp_path):
    root = _setup_trusted_root(monkeypatch, tmp_path)
    p = root / "metrics.json"
    p.write_text(json.dumps({"score": 95}))

    r_key = witness.claims_witness([{"text": "unknown key", "evidence": {"check": "json_field", "path": str(p), "field": "score", "gte": 94}}])["rows"][0]
    assert r_key["status"] == "UNVERIFIABLE"
    assert "gte" in r_key["note"]

    r_op = witness.claims_witness([{"text": "unknown op", "evidence": {"check": "json_field", "path": str(p), "field": "score", "operator": "approx", "threshold": 94}}])["rows"][0]
    assert r_op["status"] == "UNVERIFIABLE"
    assert "approx" in r_op["note"]


def test_var_tmp_evidence_is_self_reported_and_unverifiable(monkeypatch):
    p = Path("/var/tmp/frame-agent-spoof-test.json")
    p.write_text(json.dumps({"score": 99}))
    try:
        assert "/var/tmp" not in witness.WITNESS_ROOTS
        row = witness.claims_witness([{"text": "agent wrote /var/tmp", "evidence": {"check": "json_field", "path": str(p), "field": "score", "min": 94}}])["rows"][0]
        assert row["status"] == "UNVERIFIABLE"
        assert row["trust_status"] == "SELF_REPORTED"
    finally:
        p.unlink(missing_ok=True)


def test_trend_explicit_window_returns_all_120_points_and_ev_id(monkeypatch, tmp_path):
    tf = tmp_path / "trend.jsonl"
    monkeypatch.setattr(trend, "TREND_FILE", str(tf))
    start_dt = datetime(2026, 12, 27, 0, 0, 0, tzinfo=timezone.utc)
    lines = []
    for i in range(120):
        ts_dt = start_dt + timedelta(minutes=12 * i)
        pt = trend.TrendPoint(
            timestamp=ts_dt.isoformat().replace("+00:00", "Z"),
            epoch=ts_dt.timestamp(),
            fq=0.80 + (i % 10) * 0.01,
            organs_up=10,
            organs_total=10,
            avg_latency_ms=50.0 + i,
            drift_count=0,
            verdict="STABLE",
        )
        lines.append(pt.model_dump_json())
    tf.write_text("\n".join(lines) + "\n")

    s1 = trend.get_federation_trend(
        start="2026-12-27T00:00:00Z",
        end="2026-12-28T00:00:00Z",
        metric="fq",
    )
    s2 = trend.get_federation_trend(
        start="2026-12-27T00:00:00Z",
        end="2026-12-28T00:00:00Z",
        metric="fq",
    )
    assert s1.sample_count == 120
    assert len(s1.points) == 120
    assert s1.truncated is False
    assert s1.min_value == 0.80
    assert abs(s1.max_value - 0.89) < 1e-9
    assert s1.ev_id.startswith("ev_")
    assert s1.ev_id == s2.ev_id
