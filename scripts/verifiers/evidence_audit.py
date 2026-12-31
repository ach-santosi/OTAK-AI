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
import ipaddress
import json
import re
import socket
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

FORBIDDEN_VERIFIED_SOURCES = frozenset({"user_opinion", "user_unverified_claim", "assumption", ""})
WEAK_SOURCE_PATTERNS = (
    re.compile(
        r"\b(?:user_opinion|user_unverified_claim|assumption|guess|feeling|katanya|rumor|anonim|anonymous|trust me)\b",
        re.I,
    ),
    re.compile(r"^(?:chat|diskusi|obrolan|ingatan)$", re.I),
)
STRUCTURED_REF_PATTERNS = (
    re.compile(r"\barxiv:[0-9]{4}\.[0-9]+", re.I),
    re.compile(r"\b(?:rfc\s*[0-9]+|iso\s*[0-9]+|nist|owasp|doi:10\.[0-9]+|pr\s*#[0-9]+|run\s*#[0-9]+|commit\s+[0-9a-f]{7,})\b", re.I),
    re.compile(r"(?:^|[\s(`])[\w./-]+\.(?:py|md|json|yml|yaml|pdf)\b", re.I),
)
RE_HTML_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


def _extract_first_http_url(text: str) -> str | None:
    for token in re.findall(r"https?://[^\s)\]>\"']+", text, flags=re.I):
        parsed = urlparse(token)
        if parsed.scheme in {"http", "https"} and parsed.netloc and ("." in parsed.netloc or parsed.netloc == "localhost"):
            return token
    return None


def _is_valid_http_url(text: str) -> bool:
    return _extract_first_http_url(text) is not None


def _is_public_host(hostname: str) -> bool:
    """SSRF guard: reject loopback, private, link-local, multicast, or reserved IPs."""
    if not hostname or hostname.lower() in {"localhost", "127.0.0.1", "::1"}:
        return False
    try:
        infos = socket.getaddrinfo(hostname, None)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def _verify_url_live(url: str, timeout: float = 5.0) -> dict[str, Any]:
    """Perform SSRF-guarded bounded HTTP check on a cited URL (opt-in via --verify-urls)."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme not in {"http", "https"} or not _is_public_host(host):
        return {"url": url, "status": "BLOCKED_NON_PUBLIC_HOST", "http_code": None, "title": ""}
    req = urllib.request.Request(url, headers={"User-Agent": "OTAK-AI-EvidenceAudit/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (scheme & public IP verified above)
            code = int(getattr(resp, "status", 200))
            body = resp.read(32768).decode("utf-8", errors="ignore")
            m = RE_HTML_TITLE.search(body)
            title = " ".join(m.group(1).split())[:120] if m else ""
            return {"url": url, "status": "REACHABLE" if 200 <= code < 400 else "HTTP_ERROR", "http_code": code, "title": title}
    except urllib.error.HTTPError as exc:
        return {"url": url, "status": "HTTP_ERROR", "http_code": int(exc.code), "title": ""}
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "status": f"UNREACHABLE ({type(exc).__name__})", "http_code": None, "title": ""}


def _classify_source_format(source: str) -> str:
    """Heuristic format classifier for citation hygiene (NOT semantic truth verification).

    Returns one of:
    - 'FORBIDDEN': opinion/rumor/empty source forbidden for verified facts (Anti-MIST)
    - 'URL_FORMAT_ONLY': syntactically valid http(s) URL (content/authority still requires human/agent check)
    - 'STRUCTURED_REF': explicit arXiv/RFC/PR/Run/commit/file reference
    - 'UNCLASSIFIED': free-text source without recognizable structured citation marker
    """
    clean = source.strip()
    if (
        not clean
        or clean.lower() in FORBIDDEN_VERIFIED_SOURCES
        or any(p.search(clean) for p in WEAK_SOURCE_PATTERNS)
    ):
        return "FORBIDDEN"
    if _is_valid_http_url(clean):
        return "URL_FORMAT_ONLY"
    if any(p.search(clean) for p in STRUCTURED_REF_PATTERNS):
        return "STRUCTURED_REF"
    return "UNCLASSIFIED"


def _parse_iso(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def audit_evidence(
    workspace: Path,
    reference_date: date | None = None,
    warn_days: int = 14,
    verify_urls: bool = False,
) -> dict[str, Any]:
    """Audit facts.json & decisions.json hygiene.

    TTL boundary semantics (R-01): expiry_date = verified_at + timedelta(days=ttl_days) is INCLUSIVE
    as the last valid day; a fact becomes expired strictly after expiry_date (`expiry_date < reference_date`).
    """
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
    source_classifications: dict[str, str] = {}
    url_checks: list[dict[str, Any]] = []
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
            src_class = _classify_source_format(source)
            source_classifications[fid] = src_class
            if src_class == "FORBIDDEN":
                weak_sources.append({"id": fid, "source": source, "classification": src_class})
            elif src_class == "UNCLASSIFIED":
                non_primary_hints.append({"id": fid, "source": source, "classification": src_class})
            elif verify_urls and src_class == "URL_FORMAT_ONLY":
                url = _extract_first_http_url(source)
                if url:
                    chk = _verify_url_live(url)
                    chk["id"] = fid
                    url_checks.append(chk)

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

    dead_urls = [c for c in url_checks if c["status"] != "REACHABLE"]
    blocked_urls = [c for c in url_checks if c["status"] == "BLOCKED_NON_PUBLIC_HOST"]
    critical_issues = len(weak_sources) + len(invalid_verified_meta) + len(blocked_urls)
    medium_issues = len(expired) + len(non_primary_hints) + (len(dead_urls) - len(blocked_urls))
    verdict = "LOLOS" if critical_issues == 0 and len(expired) == 0 and len(dead_urls) == 0 else (
        "PERLU REVISI" if critical_issues > 0 else "PERLU REFRESH_TTL"
    )

    return {
        "verifier": "evidence_audit",
        "as_of_date": ref_date.isoformat(),
        "warn_days": warn_days,
        "verify_urls": verify_urls,
        "ttl_semantics": "inclusive_on_expiry_date (expired when verified_at + ttl_days < as_of_date)",
        "classification_note": (
            "Source classification is heuristic format hygiene only (URL_FORMAT_ONLY / STRUCTURED_REF / "
            "UNCLASSIFIED / FORBIDDEN); presence of a URL does NOT verify factual authority."
        ),
        "verdict": verdict,
        "summary": {
            **counts,
            "decisions_total": len(decisions),
            "expired_facts": len(expired),
            "expiring_soon_facts": len(expiring_soon),
            "weak_verified_sources": len(weak_sources),
            "invalid_verified_metadata": len(invalid_verified_meta),
            "unclassified_source_warnings": len(non_primary_hints),
            "urls_checked": len(url_checks),
            "dead_or_blocked_urls": len(dead_urls),
            "tag_coverage_pct": tag_coverage_pct,
        },
        "source_classifications": source_classifications,
        "url_checks": url_checks,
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
        f"- Kesehatan TTL (inklusif di tgl expiry): {s['expired_facts']} expired | {s['expiring_soon_facts']} expiring <={warn_days}d",
        f"- Keterlacakan Retrieval (tags): {s['tag_coverage_pct']}%",
        "- Catatan: Klasifikasi sumber bersifat heuristik format (URL tidak otomatis membuktikan kebenaran faktual).",
    ]
    if report.get("verify_urls"):
        lines.append(f"- Live URL Check: {s['urls_checked']} diperiksa | {s['dead_or_blocked_urls']} mati/diblokir")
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
    parser.add_argument(
        "--verify-urls",
        action="store_true",
        help="Opt-in live HTTP reachability check on public http(s) URLs (SSRF-guarded, offline by default)",
    )
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    ref_date = date.fromisoformat(args.as_of) if args.as_of else None
    try:
        report = audit_evidence(
            args.workspace,
            reference_date=ref_date,
            warn_days=args.warn_days,
            verify_urls=args.verify_urls,
        )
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
