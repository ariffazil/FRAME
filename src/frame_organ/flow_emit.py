"""flow_emit.py — organ → arifFlow (:7073/ingest) flow-receipt emission.

Wires the organ's real measurement work into the arifFlow metabolism plane so the
organ appears in fq.per_actor and its receipts join the flow link graph
(parent_receipt_ids chains → flow_lineage).

Receipt semantics (honest by construction):
  - ONE receipt per real work event — never a synthetic pulse.
  - DELTA GATE: when `stable_keys` is given and the measured signature is unchanged
    since the organ's last receipt, no receipt is emitted (identical repeat = no new
    evidence — an event pile is not a ledger).
  - payload carries MEASURED evidence from the cycle, never narrative.
  - chain state: file where writable, in-memory fallback where the unit sandbox
    forbids writes (ProtectSystem=strict) — chain re-anchors on process restart.
  - emission failures are swallowed: wiring must never break the organ's work.

Precedent: CHRON chron_ariflow_bridge.push_verification_result (proven ingest shape).
"""

from __future__ import annotations

import hashlib
import json
import threading
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ARIFLOW_INGEST = "http://127.0.0.1:7073/ingest"
STATE_FILE = Path("/var/lib/frame/flow_chain.json")
_LOCK = threading.Lock()
_MEM_STATE: dict = {}  # fallback when the unit sandbox forbids the state file


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _load_state() -> dict:
    try:
        if STATE_FILE.exists():
            return json.loads(STATE_FILE.read_text())
    except Exception:
        pass
    return dict(_MEM_STATE)


def _save_state(state: dict) -> None:
    _MEM_STATE.update(state)
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state))
    except Exception:
        pass  # sandbox may forbid writes; memory state keeps the chain within the run


def emit_flow(
    actor_id: str,
    step_type: str,
    summary: str,
    evidence: dict,
    organ: str,
    intent_reason: str,
    epistemic_label: str = "Observation",
    stable_keys: tuple = (),
    background: bool = True,
) -> None:
    """POST one flow receipt to arifFlow, chain-linked to this organ's previous receipt."""

    def _run() -> None:
        try:
            sig = ""
            if stable_keys:
                stable = {k: (evidence or {}).get(k) for k in stable_keys}
                sig = hashlib.sha256(
                    json.dumps(stable, sort_keys=True, default=str).encode()
                ).hexdigest()[:16]

            with _LOCK:
                state = _load_state()
                if sig and state.get("last_signature") == sig:
                    return  # delta gate: measured state unchanged since last receipt
                last = state.get("last_receipt_id")
                step = int(state.get("step_number", 0)) + 1

                payload = {"organ": organ, "summary": summary}
                for k, v in (evidence or {}).items():
                    payload[k] = v
                if last is None:
                    payload["top_level_intent"] = True
                    payload["top_level_reason"] = (
                        f"{organ} flow-wire: first receipt of organ chain"
                    )

                receipt = {
                    "receipt_id": str(uuid.uuid4()),
                    "created_at": _now(),
                    "actor_id": actor_id,
                    "session_id": f"{organ}-flow-{datetime.now(timezone.utc).strftime('%Y%m%d')}",
                    "session_token": None,
                    "step_type": step_type,
                    "topology_id": None,
                    "lane_id": None,
                    "step_number": step,
                    "cost_ns": 0,
                    "preceding_verify_cost_ns": None,
                    "epistemic_label": epistemic_label,
                    "floor_verdict": "Pass",
                    "cooling_decision": "None",
                    "tri_witness_votes": None,
                    "merkle_root": None,
                    "merkle_inclusion_proof": None,
                    "payload": payload,
                    "intent_reason": intent_reason,
                    "expected_outcome": summary,
                }
                if last:
                    receipt["parent_receipt_ids"] = [last]

                req = urllib.request.Request(
                    ARIFLOW_INGEST,
                    data=json.dumps(receipt).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    resp.read()

                _save_state(
                    {
                        "last_receipt_id": receipt["receipt_id"],
                        "last_signature": sig,
                        "step_number": step,
                        "updated_at": _now(),
                    }
                )
        except Exception:
            pass  # emission is wiring, never a fault path for the organ's work

    if background:
        threading.Thread(target=_run, daemon=True).start()
    else:
        _run()
