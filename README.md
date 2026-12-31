<!-- SOT-MANIFEST
federation_release: v2026.12.31
last_verified: 2026-12-31T01:56:08Z
live_commit: not reported by /health (last recorded: 68a4071, 2026-12-28)
live_health: ok :18085 observer (9/9 chambers active; 15 organs & gateways probed: 13 healthy, 2 degraded, 0 down)
mcp_port: 18086
mcp_tools_live: 11 (frame_health, frame_probe, frame_drift, frame_baseline, frame_trend, frame_report, frame_rsi_verify, frame_behavioral_drift, frame_witness, frame_rejections, frame_witness_action)
apex_zen: A2A delegates ⊥ MCP equips ⊥ ACT mutates ⊥ arifOS governs ⊥ F13 decides
organ: FRAME
role: observer-organ (frame-organ.service + frame-mcp.service — federation drift & witness surface)
authority: OBSERVE_ONLY — evaluates contrast and records evidence, never adjudicates
license: AGPL-3.0
truth_rule: live systemctl status frame-organ.service + :18085/health + :18086/mcp tools/list beat any static count in prose
-->

> ### Canonical sync note
> `ariffazil/FRAME` is the public repository for FRAME; the live host runs `frame-organ.service` (`:18085`) and `frame-mcp.service` (`:18086/mcp`), reconciled with the private federation state plane (`ariffazil/AAA`) on `2026-11-18`.

<p align="center"><img src="docs/assets/frame-hero.png" alt="FRAME — many signals, one evidence ledger; evidence, never a verdict" width="1280"></p>

# FRAME

**Observe. Record. Witness.**

FRAME is the independent observer of the arifOS federation: it baselines organs and shared agentic services, probes live runtime state, detects drift and trends, collects unified rejection telemetry, and cross-checks consumer file paths against claims. *Measurement without a reference frame is just numbers.*

**Declared role** [![Observer organ](https://img.shields.io/badge/tier-observer__organ-6b7280?style=flat-square)](#role-invariant) [![Authority: OBSERVE_ONLY](https://img.shields.io/badge/authority-OBSERVE__ONLY-amber?style=flat-square)](#role-invariant) [![License](https://img.shields.io/github/license/ariffazil/FRAME?style=flat-square)](./LICENSE) [![Python](https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fariffazil%2FFRAME%2Fmaster%2Fpyproject.toml&query=%24.project.requires-python&label=python&style=flat-square)](./pyproject.toml)

**Checked by machines** [![uv lock](https://img.shields.io/github/actions/workflow/status/ariffazil/FRAME/ci-uv-lock-invariant.yml?branch=master&label=uv%20lock&style=flat-square)](https://github.com/ariffazil/FRAME/actions/workflows/ci-uv-lock-invariant.yml) [![Public health](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fframe.arif-fazil.com%2Fhealth&query=%24.status&label=public%20health&style=flat-square)](https://frame.arif-fazil.com/health) [![Issues](https://img.shields.io/github/issues/ariffazil/FRAME?style=flat-square)](https://github.com/ariffazil/FRAME/issues) [![Pull requests](https://img.shields.io/github/issues-pr/ariffazil/FRAME?style=flat-square)](https://github.com/ariffazil/FRAME/pulls)

**Repository activity** [![Last commit](https://img.shields.io/github/last-commit/ariffazil/FRAME/master?style=flat-square)](https://github.com/ariffazil/FRAME/commits/master) [![Commits per month](https://img.shields.io/github/commit-activity/m/ariffazil/FRAME?style=flat-square)](https://github.com/ariffazil/FRAME/commits/master) [![Top language](https://img.shields.io/github/languages/top/ariffazil/FRAME?style=flat-square)](https://github.com/ariffazil/FRAME) [![Repo size](https://img.shields.io/github/repo-size/ariffazil/FRAME?style=flat-square)](https://github.com/ariffazil/FRAME) [![Contributors](https://img.shields.io/github/contributors/ariffazil/FRAME?style=flat-square)](https://github.com/ariffazil/FRAME/graphs/contributors) [![Forks](https://img.shields.io/github/forks/ariffazil/FRAME?style=flat-square)](https://github.com/ariffazil/FRAME/forks) 

<sub>Declared-role badges state a design limit, not a measurement. The rest are read live from GitHub or the badge service. Red and grey stay visible on purpose. The live tool and chamber counts are in [Current verified state](#current-verified-state); they are not badges because nothing generates them yet.</sub>

## In 30 seconds

| | |
|---|---|
| **The problem** | A federation of AI organs that only reports on itself cannot be trusted. Something outside has to look. |
| **What FRAME does** | It watches the other organs from outside: probes them, compares against a baseline, tracks drift and records evidence. It never judges and never changes anything. |
| **Who decides** | arifOS judges. FRAME's output is evidence, never a verdict. |
| **Try it** | `curl -s http://127.0.0.1:18085/health` on the host (read-only). |
| **What is not proven yet** | How accurate drift detection is, and whether alerts reach a human. See [What is not yet proven](#what-is-not-yet-proven). |

> ### Role invariant
> **Its output is evidence, never a verdict.** FRAME observes from outside and reports; it never adjudicates, never executes mutations, and never rewrites VAULT999 (read-only witness checks only).
> Judgment belongs to [arifOS](https://github.com/ariffazil/arifOS) and execution belongs to [A-FORGE](https://github.com/ariffazil/A-FORGE).
> *Authority ceiling:* `OBSERVE_ONLY` — every `/frame/drift`, `/frame/alert`, `/frame/report`, `/frame/rejections`, and `/frame/witness/*` response stamps `authority="OBSERVATIONAL_ONLY"` and `verdict_source=null`.

## What works today
*(measured `2026-12-31` through the public address: `/health` at `01:41:40Z`, the probe and MCP `tools/list` at `01:56Z`)*

- **Live observer at `:18085`** — `/health` reports `status: ok`, version `1.0.0`, **9/9 chambers active** (`baseline` · `probe` · `compare` · `trend` · `alert` · `report` · `rsi_verify` · `rejection` · `witness`).
- **Aligned 15-target federation probe** (`/frame/probe`) — tracks core organs (`arifos`, `aforge`, `aforge_mcp`, `geox`, `wealth`, `well`, `aaa`, `signal`, `arifflow`, `arifflow_mcp`, `fed`, `hermes`, `chron`) plus shared model & agentic-tool gateways (`litellm` via `/health/liveliness`, `agentic_tools` `:18430`). Retired `flame: 18901` is decommissioned.
- **Coherent status partitioning (`healthy + degraded + down == total`)** — reachable HTTP 200 endpoints declaring `"status": "degraded"` or `"degraded_mode": true` count as `degraded`, never falsely `healthy`. Live probe observed `15` targets (`13` healthy, `2` degraded, `0` down in `364.41 ms`).
- **FastMCP surface at `:18086/mcp`** (`frame-mcp.service`, `frame-mcp` `2026.11.18`) — serves **11 read-only annotated tools** (`frame_health`, `frame_probe`, `frame_drift`, `frame_baseline`, `frame_trend`, `frame_report`, `frame_rsi_verify`, `frame_behavioral_drift`, `frame_witness`, `frame_rejections`, `frame_witness_action`).
- **Alert & latency drift hardening** — `compare.py` enforces a `max(baseline * 3, 250.0) ms` jitter floor; `alert.py` keys 24h suppression on verdict state (`DRIFT_INCIDENT_<VERDICT>`).
- **Hermetic test suite** (`tests/test_frame_organ.py`) — covers topology alignment, `fed` vs `litellm` health paths, degraded coherence, latency floor, FastAPI routes, and 11-tool MCP annotations.
- **CI governance** — Dependabot `uv` ecosystem + `uv lock --check` & `uv sync --frozen` invariant workflow + constitutional-package denylist on auto-merge.

## What is not yet proven

- **Drift-detection accuracy** — no measured false-positive / false-negative benchmark against synthetic fault injection beyond unit tests; no external audit of `compare.py` signals.
- **Alert escalation delivery rate** — `escalate_drift` targets local SIGNAL (`:18084`); end-to-end operator delivery rates are tracked on SIGNAL, not inside FRAME.
- **Baseline refresh cadence** — `/var/lib/frame/baseline.json` holds `14` persisted baseline entries (`established_at: 2026-12-29T20:12:40Z`) while the probe covers 15 targets; a surface without a baseline returns `[]` drift until persisted via `POST /frame/baseline/{organ}` (`baseline_stale: true` after 90 days).
- **Public ingress** — `:18085` and `:18086` bind loopback (`127.0.0.1`). From outside, only `https://frame.arif-fazil.com/health` and `https://frame.arif-fazil.com/mcp` answer with data (checked 2026-12-31).

## 30-second proof

```bash
curl -s http://127.0.0.1:18085/health
curl -s http://127.0.0.1:18085/frame/probe | jq '{total_organs, healthy_organs, degraded_organs, down_organs}'
```

Observed output (`2026-12-31`):

```json
{"status":"ok","organ":"frame","port":18085,"version":"1.0.0",
 "baseline_organs":14,"baseline_established":"2026-12-29T20:12:40Z",
 "chambers":{"baseline":"active","probe":"active","compare":"active","trend":"active","alert":"active","report":"active","rsi_verify":"active","rejection":"active","witness":"active"}}
```

```json
{"total_organs": 15, "healthy_organs": 13, "degraded_organs": 2, "down_organs": 0}
```

Read-only. Operator surfaces: `make health` · `make probe` · `systemctl status frame-organ.service frame-mcp.service`.

## What FRAME does

1. **Baseline** — hold expected-state metrics (`/frame/baseline`).
2. **Probe & compare** — sample all 15 federation organs & gateways and compute drift vectors (`/frame/probe`, `/frame/drift`).
3. **Trend & RSI verify** — track time series and enforce monotonic log integrity (`/frame/trend`, `/frame/rsi-verify`).
4. **Alert & report** — suppress noisy duplicates and emit structured health briefs (`/frame/alert`, `/frame/report`).
5. **Witness & rejections** — compare consumer paths vs truth files, verify atomic file/JSON claims, and aggregate rejection telemetry (`/frame/witness/*`, `/frame/rejections/*`).

## Where FRAME sits in the loop

The federation loop is: human purpose, arifOS judges, [A-FORGE](https://github.com/ariffazil/A-FORGE#the-loop-with-arifos) executes, reality changes, then something checks what happened. FRAME is the part that looks from outside.

| What FRAME can show | Observed 2026-12-31 | What it cannot show |
|---|---|---|
| Each organ answers its health endpoint | 15 targets: 13 healthy, 2 degraded, 0 down | That the action achieved its intended outcome |
| A-FORGE gateway and sense port are up | `aforge` and `aforge_mcp` both healthy | That an execution was bound to a real `SEAL` verdict |
| Drift against a stored baseline | Baseline from `2026-12-29`, 14 entries | Drift in anything not in the baseline |

So FRAME closes the "is it alive and unchanged" part of the loop. Checking that consequences matched expectations belongs to [CHRON](https://chron.arif-fazil.com/), and judging belongs to [arifOS](https://github.com/ariffazil/arifOS#how-the-federation-works).

## MCP Surface (`:18086/mcp`)

| Tool | Chamber / Source | Read-Only | Purpose |
|---|---|---|---|
| `frame_health` | `/health` | Yes | Chamber readiness & version |
| `frame_probe` | `/frame/probe` | Yes | Live 15-target organ & gateway probe |
| `frame_drift` | `/frame/drift` | Yes | Diff live probes against baselines |
| `frame_baseline` | `/frame/baseline` | Yes | Read baseline reference metrics |
| `frame_trend` | `/frame/trend` | Yes | FQ, up-count, and latency trend series |
| `frame_report` | `/frame/report/{period}` | Yes | Daily/weekly health brief |
| `frame_rsi_verify` | `/frame/rsi-verify` | Yes | Trend log monotonicity guard |
| `frame_behavioral_drift` | in-process metrics | Yes | Session-level agent behavioral drift |
| `frame_witness` | `/frame/witness/{scope}` | Yes | Consumer file-path & truth agreement witness |
| `frame_rejections` | `/frame/rejections*` | Yes | Unified organ rejection telemetry |
| `frame_witness_action` | `/frame/witness/action` | Yes | Compare a claimed ALLOWED or DENIED outcome with the target file itself |

## Current verified state

**Measured `2026-12-31`** — method: `curl -s https://frame.arif-fazil.com/health`, then `tools/list` and `frame_probe` on `https://frame.arif-fazil.com/mcp`.

| Fact | Value |
|---|---|
| HTTP Service | `ok` · `frame-organ.service` (`127.0.0.1:18085`) · version `1.0.0` |
| MCP Service | `active` · `frame-mcp.service` (`127.0.0.1:18086/mcp`, `frame-mcp` `2026.11.18`) · `11` read-only tools |
| Chambers | `9/9` active (`baseline`, `probe`, `compare`, `trend`, `alert`, `report`, `rsi_verify`, `rejection`, `witness`) + `/frame/gate/web-preflight` |
| Tracked Surfaces | `15` (`13` healthy, `2` degraded, `0` down at sample time, 2026-12-31: `arifos` and `geox` reported degraded; `aforge` and `aforge_mcp` healthy) |
| Mutations performed | `0` — `OBSERVE_ONLY`; evidence only |

Dynamic state is generated by probe. **If this section conflicts with the live endpoint, the endpoint wins.**

## Development

```bash
uv sync --frozen
PYTHONPATH=src pytest -v tests/
```

- **Runtime:** `/opt/frame/app` (`frame-organ.service`) and `/opt/frame/mcp/frame_mcp_fastmcp.py` (`frame-mcp.service`), Python 3.13+.
- **Operator surface:** `Makefile` — `install` · `deploy` · `health` · `probe` · `clean`.
- **Logs:** `journalctl -u frame-organ.service -u frame-mcp.service`.
- **CI:** `.github/workflows/` — `dependabot-ci.yml`, `ci-uv-lock-invariant.yml`, `auto-merge-dependabot.yml`.

## License & federation identity

GNU AGPL-3.0 — arifOS Federation. Sovereign: **Muhammad Arif bin Fazil** (F13 SOVEREIGN). *DITEMPA BUKAN DIBERI — Truth must cool before it rules.*

<!-- FEDERATION-STANDARD v2026-12-13 START :: 333-AGI federation alignment :: source: earlier audit rows kept as written + live probes 2026-12-13 :: previous: v2026-11-18 agentic alignment :: source: live probes + codebase -->
## Federation Identity
| Field | Value |
|---|---|
| Organ | `frame` · CORE · federation_measurement |
| Ports | HTTP `18085` · MCP `18086` |
| Units | `frame-organ.service` · `frame-mcp.service` |
| Authority ceiling | `OBSERVE_ONLY` |
| Live (probe `2026-12-31T01:56Z`) | UP (`15` targets probed; `9/9` chambers active; `11` MCP tools) |
| Public MCP | `https://frame.arif-fazil.com/mcp` (`/health` and `/mcp*` proxied; read-only) |
| Machine claims | [`claims.json`](./claims.json) |
| Federation overview | The whole federation in plain language: [arifOS README](https://github.com/ariffazil/arifOS/blob/main/README.md), section "One federation, distinct responsibilities". The ratified boundaries are in [FEDERATION_CONTRACT.md](https://github.com/ariffazil/arifOS/blob/main/FEDERATION_CONTRACT.md). |
| Agent discovery (A2A) | https://aaa.arif-fazil.com/.well-known/agent.json - AAA owns the federation's single discovery card; no component publishes a competing copy |
| Flow graph | [FEDERATION_CONTRACT.md](https://github.com/ariffazil/arifOS/blob/main/FEDERATION_CONTRACT.md) section 4 authority chain and section 2 organ map (ratified, public). The older link to AAA's own mirror was not publicly readable (checked 2026-12-13). |
<!-- FEDERATION-STANDARD v2026-12-13 END -->

---

## External Footprint & Discovery

FRAME is the passive observer and drift-detection witness organ of the arifOS federation.

- **Discoverable:** YES (GitHub repository)
- **Authority Ceiling:** `OBSERVE_ONLY` (evidence and contrast only — never mutates terminal states)
- **Inspectable & Forkable:** YES
- **Independent Validation:** NOT YET ESTABLISHED

Canonical Witness Ledger: [EXTERNAL_WITNESS_LEDGER.md](https://github.com/ariffazil/arifOS/blob/main/docs/EXTERNAL_WITNESS_LEDGER.md)
