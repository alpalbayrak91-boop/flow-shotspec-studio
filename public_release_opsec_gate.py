#!/usr/bin/env python3
"""KURAL-9 (uretici != denetci) Independent Socratic & OPSEC Red-Team Release Gate."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import io
import json
import os
from pathlib import Path
import re
import sys
import zipfile

ASCII_FORBIDDEN_CURRENCY = 36
MAX_ZIP_DEPTH = 3
SAFE_EMAIL_DOMAINS = frozenset({"example.com", "example.org", "example.net", "users.noreply.github.com"})

SECRET_PREFIXES = (
    "polar_" + "act_",
    "polar_" + "acl_",
    "gh" + "o_",
    "gh" + "p_",
    "apify_" + "api_",
    "SUPABASE_" + "SERVICE_ROLE",
)
SK_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_\-])" + "s" + r"k-[A-Za-z0-9_\-]{4,}")
EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,}))\b")
DEFAULT_CODENAMES = (
    "GIZLI" + "ODA",
    "SEKRETER" + "_01",
    "WATCHLIST" + "_MD",
    "ALPLAB" + "_INTERNAL",
    "JARVIS" + "_RAW",
    "KISISEL" + "_SENARYO",
)
RISKY_FILENAMES = frozenset({".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"})


@dataclass(frozen=True)
class Finding:
    rule: str
    location: str
    line: int
    column: int
    detail: str


def _redact(token: str) -> str:
    return token[:6] + "***REDACTED***" if len(token) > 6 else "***REDACTED***"


def verify_kural9(producer_id: str, auditor_id: str) -> list[Finding]:
    p_norm, a_norm = producer_id.strip().lower(), auditor_id.strip().lower()
    if not p_norm or not a_norm:
        return [Finding("KURAL9_MISSING_IDENTITY", "<manifest>", 0, 0, "Producer and auditor IDs must be non-empty")]
    if p_norm == a_norm:
        return [Finding("KURAL9_SELF_AUDIT", "<manifest>", 0, 0, f"uretici == denetci forbidden ({p_norm})")]
    return []


def scan_text(text: str, location: str, codenames: tuple[str, ...] = DEFAULT_CODENAMES, allowed_domains: frozenset[str] = SAFE_EMAIL_DOMAINS) -> list[Finding]:
    findings: list[Finding] = []
    upper_codenames = tuple(c.upper() for c in codenames if c.strip())
    for idx, line in enumerate(text.splitlines(), start=1):
        for col_idx, ch in enumerate(line, start=1):
            if ord(ch) == ASCII_FORBIDDEN_CURRENCY:
                findings.append(Finding("KURAL3_FORBIDDEN_CHAR36", location, idx, col_idx, "ASCII-36 symbol forbidden; use USD"))
        for pref in SECRET_PREFIXES:
            pos = line.find(pref)
            if pos != -1:
                findings.append(Finding("OPSEC_SECRET_PREFIX", location, idx, pos + 1, f"Matched {_redact(pref)}"))
        for m_sk in SK_TOKEN_RE.finditer(line):
            findings.append(Finding("OPSEC_SECRET_PREFIX", location, idx, m_sk.start() + 1, f"Matched {_redact(m_sk.group(0))}"))
        for m_em in EMAIL_RE.finditer(line):
            full_addr, domain = m_em.group(1), m_em.group(2).lower()
            if domain not in allowed_domains:
                findings.append(Finding("OPSEC_PRIVATE_EMAIL", location, idx, m_em.start() + 1, f"{full_addr[:2]}***@{domain}"))
        upper_line = line.upper()
        for cname in upper_codenames:
            cpos = upper_line.find(cname)
            if cpos != -1:
                findings.append(Finding("OPSEC_SCENARIO_CODENAME", location, idx, cpos + 1, f"Codename leak: {cname[:4]}***"))
    return findings


def _is_text_bytes(raw: bytes) -> bool:
    if b"\x00" in raw[:8192]:
        return False
    try:
        raw.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _scan_zip_bytes(raw: bytes, label: str, codenames: tuple[str, ...], allowed_domains: frozenset[str], depth: int = 1) -> list[Finding]:
    findings: list[Finding] = []
    if depth > MAX_ZIP_DEPTH:
        return [Finding("SOCRATIC_ZIP_DEPTH", label, 0, 0, "Nested archive depth exceeded")]
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member_label = f"{label}!/{info.filename}"
            base = Path(info.filename).name.lower()
            if base in RISKY_FILENAMES or base.endswith((".pem", ".key")):
                findings.append(Finding("SOCRATIC_SENSITIVE_FILE", member_label, 0, 0, f"Forbidden secret file: {base}"))
            data = zf.read(info.filename)
            if base.endswith(".zip") and zipfile.is_zipfile(io.BytesIO(data)):
                findings.extend(_scan_zip_bytes(data, member_label, codenames, allowed_domains, depth + 1))
            elif _is_text_bytes(data):
                findings.extend(scan_text(data.decode("utf-8"), member_label, codenames, allowed_domains))
    return findings


def audit_target(target: Path, producer_id: str = "alplab-builder", auditor_id: str = "kural9-opsec-redteam", extra_codenames: tuple[str, ...] = (), allowed_domains: frozenset[str] = SAFE_EMAIL_DOMAINS) -> list[Finding]:
    findings = verify_kural9(producer_id, auditor_id)
    env_codes = tuple(x.strip() for x in os.environ.get("OPSEC_CODENAMES", "").split(",") if x.strip())
    all_codenames = DEFAULT_CODENAMES + env_codes + tuple(extra_codenames)
    if not target.exists():
        findings.append(Finding("SOCRATIC_MISSING_TARGET", str(target), 0, 0, "Target path does not exist"))
        return findings
    paths = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
    for p in paths:
        parts = set(p.parts)
        if ".git" in parts or "__pycache__" in parts or p.suffix in {".pyc", ".pyo"}:
            continue
        base = p.name.lower()
        if base in RISKY_FILENAMES or base.endswith((".pem", ".key")):
            findings.append(Finding("SOCRATIC_SENSITIVE_FILE", str(p), 0, 0, f"Forbidden secret file: {base}"))
        raw = p.read_bytes()
        if base.endswith(".zip") and zipfile.is_zipfile(io.BytesIO(raw)):
            findings.extend(_scan_zip_bytes(raw, str(p), all_codenames, allowed_domains))
        elif _is_text_bytes(raw):
            findings.extend(scan_text(raw.decode("utf-8"), str(p), all_codenames, allowed_domains))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KURAL-9 Public Release OPSEC Gate")
    parser.add_argument("target", type=Path)
    parser.add_argument("--producer-id", default="alplab-producer")
    parser.add_argument("--auditor-id", default="kural9-redteam-auditor")
    parser.add_argument("--codename", action="append", default=[])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    findings = audit_target(args.target, producer_id=args.producer_id, auditor_id=args.auditor_id, extra_codenames=tuple(args.codename))
    payload = {"gate": "public_release_opsec_gate", "kural9_enforced": True, "status": "PASS" if not findings else "BLOCK", "violation_count": len(findings), "violations": [asdict(f) for f in findings]}
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"[{payload['status']}] violations={len(findings)} target={args.target}")
        for f in findings:
            print(f"  - {f.rule} @ {f.location}:{f.line}:{f.column} -> {f.detail}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
