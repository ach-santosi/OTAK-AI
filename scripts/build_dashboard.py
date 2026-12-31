#!/usr/bin/env python3
"""Deterministically generate DASHBOARD.md (<= 100 lines) and .ai/memory/index.json."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

MAX_DASHBOARD_LINES = 100


def _load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_iso_date(value: str | None) -> date | None:
    if not value or not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _sanitize_cell(text: str, max_len: int = 72) -> str:
    clean = " ".join(str(text).replace("|", "/").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def _list_pending_inbox(workspace: Path) -> list[Path]:
    inbox_dir = workspace / ".ai" / "inbox"
    if not inbox_dir.is_dir():
        return []
    return sorted(p for p in inbox_dir.glob("*.json") if p.is_file())


def _load_tracks(workspace: Path) -> list[dict[str, Any]]:
    tracks_dir = workspace / "tracks"
    if not tracks_dir.is_dir():
        return []
    tracks: list[dict[str, Any]] = []
    for state_path in sorted(tracks_dir.glob("*/state.json")):
        if state_path.is_file():
            tracks.append(_load_json(state_path, {}))
    return tracks


def _find_latest_memory_date(
    constraints: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    facts: list[dict[str, Any]],
    tracks: list[dict[str, Any]],
) -> str:
    dates: list[str] = []
    for item in constraints:
        for key in ("created_at", "revoked_at"):
            val = item.get(key)
            if isinstance(val, str) and len(val) >= 10:
                dates.append(val[:10])
    for item in decisions:
        val = item.get("decided_at")
        if isinstance(val, str) and len(val) >= 10:
            dates.append(val[:10])
    for item in facts:
        val = item.get("verified_at")
        if isinstance(val, str) and len(val) >= 10:
            dates.append(val[:10])
    for track in tracks:
        val = track.get("updated_at")
        if isinstance(val, str) and len(val) >= 10:
            dates.append(val[:10])
        for hyp in track.get("tried_hypotheses", []):
            rval = hyp.get("recorded_at")
            if isinstance(rval, str) and len(rval) >= 10:
                dates.append(rval[:10])
    return max(dates) if dates else "init"


def _find_expired_fact_ids(facts: list[dict[str, Any]], reference_date: date | None) -> list[str]:
    if reference_date is None:
        return []
    expired: list[str] = []
    for item in facts:
        if item.get("epistemic_status") != "verified":
            continue
        verified_at = _parse_iso_date(item.get("verified_at"))
        ttl_days = item.get("ttl_days")
        if verified_at is not None and isinstance(ttl_days, int):
            if verified_at + timedelta(days=ttl_days) < reference_date:
                expired.append(str(item.get("id", "")))
    return sorted(fid for fid in expired if fid)


def build_index(workspace: Path, reference_date: date | None = None) -> dict[str, Any]:
    mem_dir = workspace / ".ai" / "memory"
    constraints = _load_json(mem_dir / "constraints.json", {"items": []}).get("items", [])
    decisions = _load_json(mem_dir / "decisions.json", {"items": []}).get("items", [])
    facts = _load_json(mem_dir / "facts.json", {"items": []}).get("items", [])
    tracks = _load_tracks(workspace)
    pending_inbox = _list_pending_inbox(workspace)

    latest_date = _find_latest_memory_date(constraints, decisions, facts, tracks)
    eff_ref_date = reference_date or _parse_iso_date(latest_date)
    expired_fact_ids = _find_expired_fact_ids(facts, eff_ref_date)

    constraints_by_scope: dict[str, list[str]] = {}
    for item in constraints:
        if item.get("status") == "active":
            scope = str(item.get("scope", "global"))
            constraints_by_scope.setdefault(scope, []).append(str(item["id"]))
    for scope in constraints_by_scope:
        constraints_by_scope[scope].sort()

    decisions_by_track: dict[str, dict[str, list[str]]] = {}
    for item in decisions:
        track = str(item.get("track", "global"))
        status = str(item.get("status", "CONFIRMED"))
        bucket = decisions_by_track.setdefault(track, {"CONFIRMED": [], "REJECTED": [], "SUPERSEDED": []})
        if status in bucket:
            bucket[status].append(str(item["id"]))
    for bucket in decisions_by_track.values():
        for ids in bucket.values():
            ids.sort()

    facts_by_track: dict[str, dict[str, list[str]]] = {}
    for item in facts:
        track = str(item.get("track", "global"))
        status = str(item.get("epistemic_status", "hypothesis"))
        bucket = facts_by_track.setdefault(track, {"verified": [], "hypothesis": [], "refuted": []})
        if status in bucket:
            bucket[status].append(str(item["id"]))
    for bucket in facts_by_track.values():
        for ids in bucket.values():
            ids.sort()

    track_entries: list[dict[str, Any]] = []
    for track in sorted(tracks, key=lambda t: str(t.get("slug", ""))):
        failed_counts: dict[str, int] = {}
        for hyp in track.get("tried_hypotheses", []):
            if hyp.get("outcome") == "failed":
                pid = str(hyp.get("problem_id", ""))
                failed_counts[pid] = failed_counts.get(pid, 0) + 1
        escalated_problems = sorted(pid for pid, cnt in failed_counts.items() if cnt >= 2)
        track_entries.append(
            {
                "slug": track.get("slug", ""),
                "title": track.get("title", ""),
                "stage": track.get("stage", ""),
                "next_step": track.get("next_step", ""),
                "active_skills": list(track.get("active_skills", [])),
                "escalated_problems": escalated_problems,
            }
        )

    return {
        "schema_version": "1.0",
        "last_memory_date": latest_date,
        "summary": {
            "active_constraints": sum(1 for c in constraints if c.get("status") == "active"),
            "revoked_constraints": sum(1 for c in constraints if c.get("status") == "revoked"),
            "confirmed_decisions": sum(1 for d in decisions if d.get("status") == "CONFIRMED"),
            "rejected_decisions": sum(1 for d in decisions if d.get("status") == "REJECTED"),
            "superseded_decisions": sum(1 for d in decisions if d.get("status") == "SUPERSEDED"),
            "verified_facts": sum(1 for f in facts if f.get("epistemic_status") == "verified"),
            "expired_facts": len(expired_fact_ids),
            "hypotheses": sum(1 for f in facts if f.get("epistemic_status") == "hypothesis"),
            "refuted_facts": sum(1 for f in facts if f.get("epistemic_status") == "refuted"),
            "tracks_total": len(track_entries),
            "tracks_escalated": sum(1 for t in track_entries if t.get("stage") == "ESCALATION_REQUIRED"),
            "pending_inbox": len(pending_inbox),
        },
        "tracks": track_entries,
        "constraints_by_scope": dict(sorted(constraints_by_scope.items())),
        "decisions_by_track": dict(sorted(decisions_by_track.items())),
        "facts_by_track": dict(sorted(facts_by_track.items())),
        "expired_fact_ids": expired_fact_ids,
    }


def render_dashboard(workspace: Path, reference_date: date | None = None) -> str:
    config = _load_json(workspace / ".ai" / "config.json", {})
    mem_dir = workspace / ".ai" / "memory"
    constraints = _load_json(mem_dir / "constraints.json", {"items": []}).get("items", [])
    decisions = _load_json(mem_dir / "decisions.json", {"items": []}).get("items", [])
    tracks = _load_tracks(workspace)
    index = build_index(workspace, reference_date=reference_date)
    summary = index["summary"]

    brain_repo = config.get("brain_repo", "ach-santosi/OTAK-AI")
    brain_ver = config.get("brain_version", "v1")
    default_tier = config.get("default_tier", "auto")
    inbox_status = "Sync" if summary["pending_inbox"] == 0 else f"Pending:{summary['pending_inbox']}"

    # Header (fixed lines)
    header_lines = [
        "<!-- AUTO-GENERATED BY scripts/build_dashboard.py — DO NOT EDIT DIRECTLY. -->",
        "# OTAK-AI Workspace Dashboard",
        "",
        (
            f"> **Brain:** `{brain_repo}@{brain_ver}` | **Tier Default:** `{default_tier}` | "
            f"**Inbox:** `{inbox_status}` | **Last Update:** `{index['last_memory_date']}`"
        ),
        "",
    ]

    # Section 1: Active Constraints — NEVER summarized or truncated (Knowledge Triage Type 1)
    active_constraints = [c for c in constraints if c.get("status") == "active"]
    constraint_lines = ["## 1. Pinned Constraints (Verbatim — Dilarang Dirangkum)"]
    if not active_constraints:
        constraint_lines.append("- *(belum ada constraint aktif)*")
    else:
        for con in active_constraints:
            # Preserve exact verbatim rule text (flatten accidental newlines only if any)
            rule_text = str(con["rule"]).replace("\r\n", " ").replace("\n", " ")
            constraint_lines.append(f"- **`{con['id']}`** (`{con['scope']}`): {rule_text}")
    constraint_lines.append("")

    # Section 4 (footer) — calculated early so we know exact remaining budget for Sections 2 & 3
    expired_note = (
        f" (kedaluwarsa: {', '.join(index['expired_fact_ids'][:5])})"
        if index["expired_fact_ids"]
        else ""
    )
    footer_lines = [
        "## 4. Ringkasan Kesehatan Memori",
        (
            f"- **Keputusan:** {summary['confirmed_decisions']} `CONFIRMED` | "
            f"{summary['rejected_decisions']} `REJECTED` | {summary['superseded_decisions']} `SUPERSEDED`"
        ),
        (
            f"- **Fakta & Karantina (Anti-MIST):** {summary['verified_facts']} `verified`{expired_note} | "
            f"{summary['hypotheses']} `hypothesis` | {summary['refuted_facts']} `refuted`"
        ),
        (
            f"- **Track:** {summary['tracks_total']} total "
            f"({summary['tracks_escalated']} `ESCALATION_REQUIRED`) | **Indeks Lengkap:** `.ai/memory/index.json`"
        ),
    ]

    # Prioritize ESCALATION_REQUIRED and ACTIVE tracks first
    stage_rank = {"ESCALATION_REQUIRED": 0, "ACTIVE": 1, "WAITING_USER": 2, "PAUSED": 3, "DONE": 4}
    sorted_tracks = sorted(
        tracks,
        key=lambda t: (stage_rank.get(str(t.get("stage", "")), 9), str(t.get("slug", ""))),
    )
    rejected_decisions = [d for d in decisions if d.get("status") == "REJECTED"]

    # Budget lines for Sections 2 & 3 so total <= MAX_DASHBOARD_LINES (100)
    fixed_overhead = len(header_lines) + len(constraint_lines) + len(footer_lines)
    # Section 2 fixed lines: heading + table header + separator + trailing blank = 4 (or 3 if empty)
    # Section 3 fixed lines: heading + trailing blank = 2
    remaining = max(0, MAX_DASHBOARD_LINES - fixed_overhead - 6)

    # Split remaining budget dynamically between tracks and rejected decisions
    max_track_rows = len(sorted_tracks)
    max_rejected_rows = len(rejected_decisions)
    if max_track_rows + max_rejected_rows > remaining:
        # Reserve space for overflow indicator lines if needed
        track_budget = max(1, remaining // 2)
        rej_budget = max(1, remaining - track_budget)
        if max_track_rows < track_budget:
            rej_budget += track_budget - max_track_rows
        elif max_rejected_rows < rej_budget:
            track_budget += rej_budget - max_rejected_rows
        if max_track_rows > track_budget:
            max_track_rows = max(0, track_budget - 1)
        if max_rejected_rows > rej_budget:
            max_rejected_rows = max(0, rej_budget - 1)

    track_lines = ["## 2. Peta Track Aktif"]
    if not sorted_tracks:
        track_lines.append("- *(belum ada track)*")
    else:
        track_lines.append("| Track | Stage | Goal | Langkah Berikutnya |")
        track_lines.append("| :--- | :--- | :--- | :--- |")
        for track in sorted_tracks[:max_track_rows]:
            slug = _sanitize_cell(track.get("slug", ""), 28)
            stage = _sanitize_cell(track.get("stage", ""), 22)
            goal = _sanitize_cell(track.get("goal", ""), 56)
            nxt = _sanitize_cell(track.get("next_step", "-"), 52)
            track_lines.append(f"| `{slug}` | `{stage}` | {goal} | {nxt} |")
        hidden_tracks = len(sorted_tracks) - max_track_rows
        if hidden_tracks > 0:
            track_lines.append(f"- *(+{hidden_tracks} track lainnya di `.ai/memory/index.json`)*")
    track_lines.append("")

    rejected_lines = ["## 3. No Re-litigation Gate (`[REJECTED]`)"]
    if not rejected_decisions:
        rejected_lines.append("- *(belum ada opsi berstatus `[REJECTED]`)*")
    else:
        for dec in rejected_decisions[:max_rejected_rows]:
            topic = _sanitize_cell(dec.get("topic", ""), 48)
            reopen = _sanitize_cell(dec.get("reopen_condition", ""), 56)
            rejected_lines.append(
                f"- **`{dec['id']}`** (`{dec['track']}`): {topic} — *Buka ulang jika:* {reopen}"
            )
        hidden_rej = len(rejected_decisions) - max_rejected_rows
        if hidden_rej > 0:
            rejected_lines.append(f"- *(+{hidden_rej} entri `[REJECTED]` lainnya di `.ai/memory/decisions.json`)*")
    rejected_lines.append("")

    all_lines = header_lines + constraint_lines + track_lines + rejected_lines + footer_lines
    return "\n".join(all_lines) + "\n"


def sync_dashboard(
    workspace: Path,
    check_only: bool = False,
    reference_date: date | None = None,
) -> tuple[bool, list[str]]:
    messages: list[str] = []
    index_data = build_index(workspace, reference_date=reference_date)
    index_text = json.dumps(index_data, indent=2, ensure_ascii=False) + "\n"
    dashboard_text = render_dashboard(workspace, reference_date=reference_date)

    line_count = len(dashboard_text.splitlines())
    if line_count > MAX_DASHBOARD_LINES:
        messages.append(
            f"Generated DASHBOARD.md has {line_count} lines (limit: {MAX_DASHBOARD_LINES}). "
            "Reduce active CON-xxx count or revoke obsolete constraints."
        )
        return False, messages

    dashboard_path = workspace / "DASHBOARD.md"
    index_path = workspace / ".ai" / "memory" / "index.json"

    if check_only:
        ok = True
        if not dashboard_path.is_file() or dashboard_path.read_text(encoding="utf-8") != dashboard_text:
            messages.append("DASHBOARD.md is missing or out of sync. Run scripts/build_dashboard.py.")
            ok = False
        if not index_path.is_file() or index_path.read_text(encoding="utf-8") != index_text:
            messages.append(".ai/memory/index.json is missing or out of sync. Run scripts/build_dashboard.py.")
            ok = False
        if ok:
            messages.append(f"OK: DASHBOARD.md ({line_count}/{MAX_DASHBOARD_LINES} lines) & index.json are in sync.")
        return ok, messages

    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(index_text, encoding="utf-8")
    dashboard_path.write_text(dashboard_text, encoding="utf-8")
    messages.append(f"BUILT: DASHBOARD.md ({line_count}/{MAX_DASHBOARD_LINES} lines) & .ai/memory/index.json.")
    return True, messages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build OTAK-AI workspace DASHBOARD.md and index.json")
    parser.add_argument("--workspace", type=Path, required=True, help="Path to user repo-proyek root")
    parser.add_argument("--check", action="store_true", help="Verify generated files are up to date without writing")
    parser.add_argument("--as-of", type=str, default=None, help="Optional YYYY-MM-DD reference date for TTL checks")
    args = parser.parse_args(argv)

    ref_date = date.fromisoformat(args.as_of) if args.as_of else None
    ok, messages = sync_dashboard(args.workspace.resolve(), check_only=args.check, reference_date=ref_date)
    stream = sys.stdout if ok else sys.stderr
    for msg in messages:
        print(msg, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
