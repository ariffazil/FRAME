"""
FRAME Pre-Flight Web Gate (Fix 2 — upgraded FI-009 2026-12-23)
Authority: OBSERVATIONAL_ONLY / GATEKEEPER

Before A-FORGE executes any static push or Caddy reload to arif-fazil.com,
verify:
  1. Non-empty /llms.txt and /rsl.xml across configured web roots.
  2. Non-empty index.html across configured web roots.
  3. On the authoritative apex root (arif / containing build-info.json):
     - Valid release provenance in build-info.json (strict hex source_commit,
       tree_hash, build_hash; non-zero; surface == 'arif-fazil.com'; non-empty
       deploy_tag and built_at).
     - Consistent zen-home.html token hash (data-tokens matches meta zen-tokens,
       64-char non-zero hex) when zen-home.html is present.

Legacy note: builders are NOT required to stamp vault999_hash into index.html
(under Gödel Lock, builders must never self-seal VAULT999). If an optional
vault999_hash/data-vault999/SEAL-VAULT999 marker is present, it is recorded
informational-only.

If any required check fails, abort with FATAL: AGENTIC_WEB_VIOLATION.
"""

import json
import re
from pathlib import Path
from typing import Dict, Any, List, Optional

WEB_ROOTS = [
    Path("/var/www/html"),
    Path("/var/www/html/arif"),
]

REQUIRED_FILES = [
    "llms.txt",
    "rsl.xml",
]

_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
_HEX16_PLUS_RE = re.compile(r"^[0-9a-f]{16,64}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_ZERO_ONLY_RE = re.compile(r"^0+$")


def _is_real_hex(val: Any, pattern: re.Pattern[str]) -> bool:
    s = str(val or "").strip()
    return bool(pattern.match(s)) and not bool(_ZERO_ONLY_RE.match(s))


def _check_apex_provenance(root: Path, receipt: Dict[str, Any], errors: List[str]) -> None:
    prefix = root.name
    build_info_path = root / "build-info.json"
    if not build_info_path.exists():
        errors.append(f"Missing release provenance: {build_info_path}")
        receipt["checks"][f"{prefix}/build-info.json"] = "MISSING"
        return

    try:
        info = json.loads(build_info_path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"Invalid JSON in {build_info_path}: {exc}")
        receipt["checks"][f"{prefix}/build-info.json"] = f"INVALID_JSON: {exc}"
        return

    if not isinstance(info, dict):
        errors.append(f"Non-object JSON in {build_info_path}")
        receipt["checks"][f"{prefix}/build-info.json"] = "INVALID_SHAPE"
        return

    receipt["checks"][f"{prefix}/build-info.json"] = f"OK ({build_info_path.stat().st_size} bytes)"

    surface = info.get("surface")
    if surface != "arif-fazil.com":
        errors.append(f"Unexpected surface in {build_info_path}: {surface!r}")
        receipt["checks"][f"{prefix}/provenance:surface"] = f"INVALID ({surface!r})"
    else:
        receipt["checks"][f"{prefix}/provenance:surface"] = "OK"

    for field, pattern in (
        ("source_commit", _HEX40_RE),
        ("tree_hash", _HEX40_RE),
        ("build_hash", _HEX16_PLUS_RE),
    ):
        val = info.get(field)
        if not _is_real_hex(val, pattern):
            errors.append(f"Invalid or placeholder {field} in {build_info_path}: {val!r}")
            receipt["checks"][f"{prefix}/provenance:{field}"] = f"INVALID ({val!r})"
        else:
            receipt["checks"][f"{prefix}/provenance:{field}"] = f"OK ({str(val)[:12]})"

    for field in ("deploy_tag", "built_at"):
        val = str(info.get(field) or "").strip()
        if not val:
            errors.append(f"Missing {field} in {build_info_path}")
            receipt["checks"][f"{prefix}/provenance:{field}"] = "MISSING"
        else:
            receipt["checks"][f"{prefix}/provenance:{field}"] = f"OK ({val})"

    zen_home = root / "zen-home.html"
    if zen_home.exists():
        try:
            zh = zen_home.read_text(encoding="utf-8")
        except Exception as exc:
            errors.append(f"Error reading {zen_home}: {exc}")
            receipt["checks"][f"{prefix}/zen-home.html:tokens"] = f"ERROR: {exc}"
            return
        m_data = re.search(r'data-tokens="([0-9a-fA-F]+)"', zh)
        m_meta = re.search(r'name="zen-tokens"\s+content="sha256:([0-9a-fA-F]+)"', zh)
        t_data = m_data.group(1).lower() if m_data else ""
        t_meta = m_meta.group(1).lower() if m_meta else ""
        if not (_is_real_hex(t_data, _HEX64_RE) and _is_real_hex(t_meta, _HEX64_RE) and t_data == t_meta):
            errors.append(
                f"zen-home.html token hash invalid or mismatched at {zen_home}: "
                f"data-tokens={t_data!r}, meta={t_meta!r}"
            )
            receipt["checks"][f"{prefix}/zen-home.html:tokens"] = "MISMATCH_OR_INVALID"
        else:
            receipt["checks"][f"{prefix}/zen-home.html:tokens"] = f"OK ({t_data[:12]})"


def check_preflight_web_gate(web_roots: Optional[List[Path]] = None) -> Dict[str, Any]:
    """Inspects all web roots for required agentic discovery files and release provenance."""
    roots = list(web_roots) if web_roots is not None else WEB_ROOTS
    errors: List[str] = []
    receipt: Dict[str, Any] = {
        "status": "PASS",
        "verified_roots": [],
        "checks": {},
        "contract": "fi009-release-provenance-v2",
    }

    for root in roots:
        root = Path(root)
        receipt["verified_roots"].append(str(root))
        if not root.exists():
            errors.append(f"Web root '{root}' does not exist")
            continue

        # 1. Verify required files (llms.txt, rsl.xml)
        for req_file in REQUIRED_FILES:
            file_path = root / req_file
            key = f"{root.name}/{req_file}"
            if not file_path.exists():
                errors.append(f"Missing required file: {file_path}")
                receipt["checks"][key] = "MISSING"
            elif file_path.stat().st_size == 0:
                errors.append(f"Empty required file: {file_path}")
                receipt["checks"][key] = "EMPTY"
            else:
                receipt["checks"][key] = f"OK ({file_path.stat().st_size} bytes)"

        # 2. Verify non-empty index.html (and note optional legacy seal marker without requiring self-seal)
        index_file = root / "index.html"
        index_key = f"{root.name}/index.html"
        if not index_file.exists():
            errors.append(f"Missing index.html at {index_file}")
            receipt["checks"][index_key] = "MISSING"
        else:
            try:
                content = index_file.read_text(encoding="utf-8")
                if not content.strip():
                    errors.append(f"Empty index.html at {index_file}")
                    receipt["checks"][index_key] = "EMPTY"
                else:
                    receipt["checks"][index_key] = f"OK ({len(content.encode('utf-8'))} bytes)"
                if (
                    "vault999_hash" in content
                    or "data-vault999" in content
                    or "SEAL-VAULT999" in content
                ):
                    receipt["checks"][f"{index_key}:vault999_hash_optional"] = "PRESENT"
                else:
                    receipt["checks"][f"{index_key}:vault999_hash_optional"] = "ABSENT_NOT_REQUIRED"
            except Exception as e:
                errors.append(f"Error reading {index_file}: {e}")
                receipt["checks"][index_key] = f"ERROR: {e}"

        # 3. Verify authoritative release provenance on the apex root
        if root.name == "arif" or (root / "build-info.json").exists():
            _check_apex_provenance(root, receipt, errors)

    if errors:
        receipt["status"] = "FAIL"
        receipt["violation"] = "FATAL: AGENTIC_WEB_VIOLATION"
        receipt["errors"] = errors
        return receipt

    receipt["status"] = "PASS"
    receipt["message"] = "All pre-flight web gates passed"
    return receipt


def enforce_web_gate_or_abort() -> Dict[str, Any]:
    """Strict gate enforcement: raises RuntimeError with FATAL: AGENTIC_WEB_VIOLATION on failure."""
    result = check_preflight_web_gate()
    if result["status"] != "PASS":
        msg = f"FATAL: AGENTIC_WEB_VIOLATION: {'; '.join(result['errors'])}"
        raise RuntimeError(msg)
    return result


if __name__ == "__main__":
    import sys
    try:
        res = enforce_web_gate_or_abort()
        print(f"PASS: Pre-flight web gate verified ({len(res['checks'])} checks ok).")
        sys.exit(0)
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
