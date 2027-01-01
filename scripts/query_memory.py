#!/usr/bin/env python3
"""Fast deterministic BM25 + 1-hop graph memory query CLI for OTAK-AI user repo-proyek."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from memory_search import query_workspace


def _format_human(result: dict, hops: int = 1) -> str:
    lines = [
        f"Query: {result['query']!r} | Matched: {result['total_matched']}/{result['total_indexed']} indexed items"
    ]
    hits = result["hits"]
    if not hits:
        lines.append("- (tidak ada hasil yang cocok)")
        return "\n".join(lines)

    lines.append("\n[TOP HITS]")
    for idx, hit in enumerate(hits, start=1):
        flags: list[str] = []
        if hit.get("quarantined_hypothesis"):
            flags.append("QUARANTINED_HYPOTHESIS")
        if hit.get("expired"):
            flags.append("EXPIRED_TTL")
        flag_str = f" [{' | '.join(flags)}]" if flags else ""
        loc = hit["source_file"]
        if "line_start" in hit:
            loc = f"{loc}:{hit['line_start']}-{hit['line_end']}"
        lines.append(
            f"{idx}. [{hit['type']}:{hit['status']}] {hit['id']} ({hit['track']}, {hit['date'] or '-'}) "
            f"score={hit['score']}{flag_str}"
        )
        lines.append(f"   {hit['title']}")
        lines.append(f"   src={loc} | matched={','.join(hit['matched'][:6])}")
        if hit.get("content"):
            lines.append(f"   content={hit['content']}")

    linked = result.get("linked_context", [])
    if linked:
        lines.append(f"\n[LINKED CONTEXT (hops={hops})]")
        for rel in linked:
            rflags: list[str] = []
            if rel.get("quarantined_hypothesis"):
                rflags.append("QUARANTINED_HYPOTHESIS")
            if rel.get("expired"):
                rflags.append("EXPIRED_TTL")
            rflag_str = f" [{' | '.join(rflags)}]" if rflags else ""
            loc = rel["source_file"]
            if "line_start" in rel:
                loc = f"{loc}:{rel['line_start']}-{rel['line_end']}"
            hop_num = rel.get("hop", 1)
            lines.append(
                f"- [hop={hop_num}][{rel['type']}:{rel['status']}] {rel['id']} ({rel['track']}) via {', '.join(rel['via'])}{rflag_str}"
            )
            lines.append(f"  {rel['title']} ({loc})")
            if rel.get("content"):
                lines.append(f"  content={rel['content']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Query OTAK-AI workspace memory using BM25 + status weights + 1-2 hop graph expansion"
    )
    parser.add_argument("--workspace", type=Path, required=True, help="Path to user repo-proyek root")
    parser.add_argument("--q", "--query", dest="query", type=str, default="", help="Search query string")
    parser.add_argument("--track", type=str, default=None, help="Optional filter by track slug or scope")
    parser.add_argument("--tag", type=str, default=None, help="Optional exact tag filter")
    parser.add_argument(
        "--types",
        type=str,
        default=None,
        help="Optional comma-separated types filter (CON,DEC,FCT,HYP,SESSION)",
    )
    parser.add_argument("--top", type=int, default=8, help="Max top hits to return (default: 8)")
    parser.add_argument("--hops", type=int, default=1, help="Graph expansion hops (0, 1, or 2; default: 1)")
    parser.add_argument(
        "--include-content",
        action="store_true",
        help="Include full JSON record or exact archive line slice for matched items",
    )
    parser.add_argument("--as-of", type=str, default=None, help="Optional YYYY-MM-DD reference date")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    type_set = (
        {t.strip().upper() for t in args.types.split(",") if t.strip()}
        if args.types
        else None
    )
    ref_date = date.fromisoformat(args.as_of) if args.as_of else None
    eff_hops = max(0, min(2, args.hops))

    try:
        result = query_workspace(
            workspace=args.workspace.resolve(),
            query=args.query,
            top_k=args.top,
            hops=eff_hops,
            track=args.track,
            types=type_set,
            tag_filter=args.tag,
            include_content=args.include_content,
            reference_date=ref_date,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(_format_human(result, hops=eff_hops))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
