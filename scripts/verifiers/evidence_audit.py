#!/usr/bin/env python3
"""Deterministic L3 Specialist Verifier: Research Evidence & Memory Hygiene Auditor.

Audits workspace .ai/memory/facts.json & decisions.json (or a standalone claims JSON) for:
- Anti-MIST compliance (no opinion sources in verified facts)
- Expired & soon-to-expire verified facts (TTL hygiene)
- Weak/non-primary source citations on verified claims
- Retrieval metadata coverage (tags & links completeness)
Pure Python standard library.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

FORBIDDEN_VERIFIED_SOURCES = frozenset({"user_opinion", "user_unverified_claim", "assumption", ""})
WEAK_SOURCE_PATTERNS = (
    re.compile(
        r"\b(?:user_opinion|user_unverified_claim|assumption|guess|feeling|katanya|rumor|anonim|anonymous|trust me)\b",
        re.I,
    ),
    re.compile(r"^(?:chat|diskusi|obrolan|ingatan)$", re.I),
)
PRIMARY_SOURCE_HINTS = (
    re.compile(r"https?://", re.I),
    re.compile(r"\barxiv:[0-9]{4}\.[0-9]+", re.I),
    re.compile(r"\b(?:rfc|iso|nist|owasp|doi|sha|run\s*#|pr\s*#|commit|test|docs|spec)\b", re.I),
    re.compile(r"\.(?:py|md|json|yml|yaml|pdf)\b", re.I),
)


def _parse_iso(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def audit_evidence(workspace: Path, reference_date: date | None = None, warn_days: int = 14) -> dict[str, Any]:
    workspace = workspace.resolve()
    facts_path = workspace / ".ai" / "memory" / "facts.json"
    decisions_path = workspace / ".ai" / "memory" / "decisions.json"

    if not facts_path.is_file():
        raise FileNotFoundError(f"Missing {facts_path}")

    facts = json.loads(facts_path.read_text(encoding="utf-8")).get("items", [])
    decisions = (
        json.loads(decisions_path.read_text(encoding="utf-8")).get("items", [])
        if decisions_path.is_file()
        else []
    )

    ref_date = reference_date or date.today()
    counts = {"verified": 0, "hypothesis": 0, "refuted": 0}
    expired: list[str] = []
    expiring_soon: list[str] = []
    weak_sources: list[dict[str, str]] = []
    invalid_verified_meta: list[dict[str, str]] = []
    non_primary_hints: list[dict[str, str]] = []
    missing_tags: list[str] = []

    for item in facts:
        fid = str(item.get("id", "?"))
        status = str(item.get("epistemic_status", "hypothesis"))
        if status in counts:
            counts[status] += 1
        if not item.get("tags"):
            missing_tags.append(fid)

        source = str(item.get("source", "")).strip()
        if status == "verified":
            if (
                not source
                or source.lower() in FORBIDDEN_VERIFIED_SOURCES
                or any(p.search(source) for p in WEAK_SOURCE_PATTERNS)
            ):
                weak_sources.append({"id": fid, "source": source})
            elif not any(p.search(source) for p in PRIMARY_SOURCE_HINTS):
                non_primary_hints.append({"id": fid, "source": source})

            vat = _parse_iso(item.get("verified_at"))
            ttl = item.get("ttl_days")
            if vat is None or not isinstance(ttl, int) or isinstance(ttl, bool) or not (1 <= ttl <= 3650):
                invalid_verified_meta.append(
                    {"id": fid, "reason": "verified fact requires valid verified_at (YYYY-MM-DD) and ttl_days (1..3650)"}
                )
            else:
                expiry = vat + timedelta(days=ttl)
                if expiry < ref_date:
                    expired.append(fid)
                elif expiry <= ref_date + timedelta(days=warn_days):
                    expiring_soon.append(fid)

    decisions_without_tags = [str(d.get("id", "?")) for d in decisions if not d.get("tags")]
    total_tagged = (len(facts) - len(missing_tags)) + (len(decisions) - len(decisions_without_tags))
    total_items = len(facts) + len(decisions)
    tag_coverage_pct = round((total_tagged / total_items) * 100.0, 1) if total_items else 100.0

    critical_issues = len(weak_sources) + len(invalid_verified_meta)
    medium_issues = len(expired) + len(non_primary_hints)
    verdict = "LOLOS" if critical_issues == 0 and len(expired) == 0 else (
        "PERLU REVISI" if critical_issues > 0 else "PERLU REFRESH_TTL"
    )

    return {
        "verifier": "evidence_audit",
        "as_of_date": ref_date.isoformat(),
        "warn_days": warn_days,
        "verdict": verdict,
        "summary": {
            **counts,
            "decisions_total": len(decisions),
            "expired_facts": len(expired),
            "expiring_soon_facts": len(expiring_soon),
            "weak_verified_sources": len(weak_sources),
            "invalid_verified_metadata": len(invalid_verified_meta),
            "non_primary_source_warnings": len(non_primary_hints),
            "tag_coverage_pct": tag_coverage_pct,
        },
        "expired_ids": sorted(expired),
        "expiring_soon_ids": sorted(expiring_soon),
        "weak_sources": weak_sources,
        "invalid_verified_metadata": invalid_verified_meta,
        "non_primary_warnings": non_primary_hints,
        "missing_tags_ids": sorted(missing_tags + decisions_without_tags),
        "counts": {"KRITIS": critical_issues, "SEDANG": medium_issues},
    }


def _format_human(report: dict[str, Any]) -> str:
    s = report["summary"]
    warn_days = report.get("warn_days", 14)
    lines = [
        f"VERIFIER: evidence_audit ({report['as_of_date']}) | Verdict: {report['verdict']}",
        f"- Fakta: {s['verified']} verified | {s['hypothesis']} hypothesis | {s['refuted']} refuted",
        f"- Kesehatan TTL: {s['expired_facts']} expired | {s['expiring_soon_facts']} expiring <={warn_days}d",
        f"- Keterlacakan Retrieval (tags): {s['tag_coverage_pct']}%",
    ]
    if report["weak_sources"]:
        lines.append("- [KRITIS] Sumber lemah/terlarang pada fakta verified: " + ", ".join(x["id"] for x in report["weak_sources"]))
    if report.get("invalid_verified_metadata"):
        lines.append(
            "- [KRITIS] Fakta verified tanpa verified_at/ttl_days valid: "
            + ", ".join(x["id"] for x in report["invalid_verified_metadata"])
        )
    if report["expired_ids"]:
        lines.append("- [SEDANG] Fakta kedaluwarsa (perlu facts.refresh): " + ", ".join(report["expired_ids"]))
    if report["non_primary_warnings"]:
        lines.append(
            "- [CATATAN] Sumber tanpa penanda primer eksplisit (URL/arXiv/file/spec): "
            + ", ".join(x["id"] for x in report["non_primary_warnings"])
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic L3 Research Evidence & TTL Hygiene Verifier")
    parser.add_argument("--workspace", type=Path, required=True, help="Path to user repo-proyek root")
    parser.add_argument("--as-of", type=str, default=None, help="Optional YYYY-MM-DD reference date")
    parser.add_argument("--warn-days", type=int, default=14, help="Days threshold for expiring_soon warnings")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    ref_date = date.fromisoformat(args.as_of) if args.as_of else None
    try:
        report = audit_evidence(args.workspace, reference_date=ref_date, warn_days=args.warn_days)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_human(report))
    return 0 if report["counts"]["KRITIS"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
