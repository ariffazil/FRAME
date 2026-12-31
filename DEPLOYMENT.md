# Deployment — FRAME (Standalone Observer Organ)

> **Authority:** `OBSERVE_ONLY` — measures federation state, drift, trends, rejections, and
> mechanical witnesses. Never judges, executes, or self-certifies.
>
> **Note:** The 2026-08-26 note claiming FRAME was merged into AAA's state plane (`:3001`)
> is superseded by live production reality (reconciled 2026-12-28).

## Live Deployment (KVM8)

FRAME runs as two standalone systemd services bound to loopback:

| Service | Port | Entrypoint |
|---|---|---|
| `frame-organ.service` | `127.0.0.1:18085` | `/opt/frame/venv/bin/python -m uvicorn frame_organ.main:app` |
| `frame-mcp.service` | `127.0.0.1:18086` | `/usr/bin/python3 /opt/frame/mcp/frame_mcp_fastmcp.py` (11 read-only MCP tools) |

- **Public surface:** `https://frame.arif-fazil.com` proxies `/health` (`:18085`) and `/mcp*` (`:18086`) only.
- **Protected baseline:** `/var/lib/frame/baseline.json` (`POST /frame/baseline/{organ}` fails closed with `HTTP 403` unless `FRAME_ALLOW_BASELINE_MUTATION=1`; `F13 HOLD 2026-11-21`).
- **Source package:** `/root/FRAME/src/frame_organ/` synced to `/opt/frame/venv/lib/python3.13/site-packages/frame_organ/`.
- **Health probe:** `curl -sS http://127.0.0.1:18085/health`

## Historical Note

In 2026-08-26 a transition note recorded FRAME as consolidated into AAA (`:3001`). AAA routes and
displays FRAME state; FRAME remains a standalone observer organ so observer and router duties
stay separated.
