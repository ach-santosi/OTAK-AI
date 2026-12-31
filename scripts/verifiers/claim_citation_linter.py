#!/usr/bin/env python3
"""L3 Verifier: Claim, Citation, PRD Scope & Executive Triage Linter.

Pure Python stdlib linter for:
- `writing-comms` (`--mode general`): detects hype/cliche phrases and unbacked
  quantitative/benchmark claims lacking evidence tags or source links.
- `product-architect` (`--mode prd`): also verifies mandatory PRD/MVP sections
  (Goal, Done When / Kriteria Selesai, Out of Scope, Edge Cases / Fallback).
- `executive-ops` (`--mode triage`): also enforces anti-busywork P0 cap (<= 3).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HYPE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("HYPE_REVOLUSIONER", re.compile(r"\b(revolusioner|revolutionary|game[\s-]?changer|disruptif|disruptive)\b", re.IGNORECASE)),
    ("HYPE_GUARANTEE", re.compile(r"\b(pasti\s+laku|dijamin\s+(sukses|untung|berhasil|aman)|100%\s+aman|tanpa\s+risiko|zero\s+risk)\b", re.IGNORECASE)),
    ("HYPE_UNLIMITED", re.compile(r"\b(gratis\s+selamanya|tanpa\s+batasan|unlimited\s+forever|sempurna\s+tanpa\s+celah)\b", re.IGNORECASE)),
    ("CLICHE_OPENER", re.compile(r"(di\s+era\s+digital\s+yang\s+serba\s+cepat|seperti\s+yang\s+kita\s+ketahui\s+bersama|in\s+today'?s\s+fast[\s-]?paced\s+world)", re.IGNORECASE)),
]

# Quantitative / benchmark claims: percentages, multipliers, currency, latency/throughput
QUANT_CLAIM_RE = re.compile(
    r"(?:"
    r"\b\d+(?:[.,]\d+)?\s?%"
    r"|\b\d+(?:[.,]\d+)?x\b"
    r"|\b(?:Rp|IDR|USD)\s?[\d.,]+(?:\s?(?:rb|ribu|jt|juta|miliar|M|K|B))?\b"
    r"|\$\s?\d[\d.,]*(?:\s?[KMB])?\b"
    r"|\b\d+(?:[.,]\d+)?\s?(?:ms|detik|sec|req/s|rps|qps|MB|GB|TB)\b"
    r")",
    re.IGNORECASE,
)

EVIDENCE_TAG_OR_SOURCE_RE = re.compile(
    r"(?:"
    r"\[(?:VERIFIED|ESTIMASI|BELUM TERBUKTI|PERLU DATA|CONFIRMED|REJECTED|OWNER-SUPPLIED)\]"
    r"|https?://\S+"
    r"|`[^`]+\.(?:py|md|json|yml|yaml)`"
    r"|\b(?:FCT|DEC|CON|HYP|PR|RFC|NIST|OWASP)[-\s#]?\d+\b"
    r")",
    re.IGNORECASE,
)

PRD_REQUIRED_SECTIONS: list[tuple[str, str, re.Pattern[str]]] = [
    ("PRD_MISSING_GOAL", "Goal / Tujuan", re.compile(r"^#{1,4}\s+.*(goal|tujuan|masalah|problem)", re.IGNORECASE)),
    ("PRD_MISSING_DONE_WHEN", "Done When / Kriteria Selesai", re.compile(r"^#{1,4}\s+.*(done\s+when|kriteria|acceptance|sukses|success\s+metric)", re.IGNORECASE)),
    ("PRD_MISSING_OUT_OF_SCOPE", "Out of Scope / Bukan Lingkup", re.compile(r"^#{1,4}\s+.*(out\s+of\s+scope|di\s+luar\s+lingkup|non[\s-]?goal|bukan\s+lingkup)", re.IGNORECASE)),
    ("PRD_MISSING_EDGE_FALLBACK", "Edge Cases / Fallback", re.compile(r"^#{1,4}\s+.*(edge\s+case|fallback|risiko|error\s+handling|failure)", re.IGNORECASE)),
]

P0_ITEM_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s*(?:\[[^\]]*\]\s*)?(?:\*\*)?P0\b", re.IGNORECASE)


def lint_markdown(text: str, mode: str = "general", source_label: str = "<input>") -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    lines = text.splitlines()

    in_code_fence = False
    p0_lines: list[int] = []
    headings: list[str] = []

    for lineno, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence or not stripped:
            continue

        if stripped.startswith("#"):
            headings.append(stripped)

        if P0_ITEM_RE.match(raw):
            p0_lines.append(lineno)

        for rule_id, pat in HYPE_PATTERNS:
            m = pat.search(raw)
            if m:
                findings.append(
                    {
                        "severity": "SEDANG",
                        "rule": rule_id,
                        "location": f"{source_label}:{lineno}",
                        "evidence": f"Frasa hiperbolis/klise terdeteksi: '{m.group(0)}'.",
                        "remediation": "Ganti dengan pernyataan faktual terukur atau beri label [ESTIMASI]/[BELUM TERBUKTI].",
                    }
                )

        # Skip pure markdown table separator rows and headings for quantitative claim checks
        if not stripped.startswith("#") and not re.match(r"^\|?[\s:-]+\|[\s|:-]*$", stripped):
            qm = QUANT_CLAIM_RE.search(raw)
            if qm and not EVIDENCE_TAG_OR_SOURCE_RE.search(raw):
                findings.append(
                    {
                        "severity": "RINGAN",
                        "rule": "UNBACKED_QUANT_CLAIM",
                        "location": f"{source_label}:{lineno}",
                        "evidence": f"Angka/klaim terukur '{qm.group(0)}' tanpa tag bukti ([VERIFIED]/[ESTIMASI]) atau tautan sumber.",
                        "remediation": "Tambahkan sumber primer/URL, ID fakta (FCT-xxx), atau label [ESTIMASI]/[PERLU DATA].",
                    }
                )

    if mode == "prd":
        for rule_id, label, pat in PRD_REQUIRED_SECTIONS:
            if not any(pat.search(h) for h in headings):
                findings.append(
                    {
                        "severity": "SEDANG",
                        "rule": rule_id,
                        "location": f"{source_label}:1",
                        "evidence": f"Section wajib PRD tidak ditemukan: {label}.",
                        "remediation": f"Tambahkan heading Markdown untuk '{label}' agar ruang lingkup & kriteria selesai terkunci.",
                    }
                )

    if mode == "triage" and len(p0_lines) > 3:
        findings.append(
            {
                "severity": "SEDANG",
                "rule": "TRIAGE_TOO_MANY_P0",
                "location": f"{source_label}:{p0_lines[3]}",
                "evidence": f"Ditemukan {len(p0_lines)} item P0 (batas maksimal executive-ops = 3 P0 aktif).",
                "remediation": "Turunkan item P0 ke-4 dst menjadi P1 atau [Parkir Ide] agar fokus harian tetap tajam.",
            }
        )

    counts = {"KRITIS": 0, "SEDANG": 0, "RINGAN": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1

    verdict = "LOLOS" if counts["KRITIS"] == 0 and counts["SEDANG"] == 0 else "PERLU REVISI"
    return {
        "verifier": "claim_citation_linter",
        "mode": mode,
        "target": source_label,
        "verdict": verdict,
        "counts": counts,
        "p0_count": len(p0_lines),
        "lines_scanned": len(lines),
        "findings": findings,
        "linter_note": (
            "Pemeriksaan berbasis pola statis (hype, angka tanpa tag/sumber, kelengkapan section PRD, "
            "dan batas P0). Tidak memverifikasi kebenaran isi sumber eksternal."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint markdown docs for unbacked claims, hype, PRD sections, and P0 cap.")
    parser.add_argument("--input", required=True, help="Path to Markdown file to lint.")
    parser.add_argument("--mode", choices=["general", "prd", "triage"], default="general")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    path = Path(args.input).resolve()
    if not path.is_file():
        print(f"ERROR: file tidak ditemukan: {path}", file=sys.stderr)
        return 2

    text = path.read_text(encoding="utf-8")
    result = lint_markdown(text, mode=args.mode, source_label=path.name)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"VERIFIER: {result['verifier']} (mode={result['mode']})")
        print(f"Target  : {result['target']}")
        print(
            f"Verdict : {result['verdict']} "
            f"(KRITIS={result['counts']['KRITIS']}, "
            f"SEDANG={result['counts']['SEDANG']}, "
            f"RINGAN={result['counts']['RINGAN']})"
        )
        for f in result["findings"]:
            print(f"  - [{f['severity']}] {f['rule']} @ {f['location']}: {f['evidence']}")

    return 0 if result["verdict"] == "LOLOS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
