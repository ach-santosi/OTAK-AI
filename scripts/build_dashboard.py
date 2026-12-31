#!/usr/bin/env python3
"""Deterministically generate DASHBOARD.md (<= 100 lines) and .ai/memory/index.json."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from memory_search import SEARCH_ARTIFACTS, SEARCH_DIR_REL, build_search_artifacts

MAX_DASHBOARD_LINES = 100


def atomic_write_text(path: Path, text: str) -> None:
    """Write text atomically via same-directory temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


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
    return sorted(p for p in inbox_dir.glob("*.json") if p.is_file() and not p.name.startswith("."))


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
    valid_dates: list[date] = []
    for item in constraints:
        for key in ("created_at", "revoked_at"):
            parsed = _parse_iso_date(item.get(key))
            if parsed is not None:
                valid_dates.append(parsed)
    for item in decisions:
        parsed = _parse_iso_date(item.get("decided_at"))
        if parsed is not None:
            valid_dates.append(parsed)
    for item in facts:
        parsed = _parse_iso_date(item.get("verified_at"))
        if parsed is not None:
            valid_dates.append(parsed)
    for track in tracks:
        parsed = _parse_iso_date(track.get("updated_at"))
        if parsed is not None:
            valid_dates.append(parsed)
        for hyp in track.get("tried_hypotheses", []):
            rparsed = _parse_iso_date(hyp.get("recorded_at"))
            if rparsed is not None:
                valid_dates.append(rparsed)
    return max(valid_dates).isoformat() if valid_dates else "init"


def _find_expired_fact_ids(facts: list[dict[str, Any]], reference_date: date | None) -> list[str]:
    if reference_date is None:
        return []
    expired: list[str] = []
    for item in facts:
        if item.get("epistemic_status") != "verified":
            continue
        verified_at = _parse_iso_date(item.get("verified_at"))
        ttl_days = item.get("ttl_days")
        if verified_at is not None and isinstance(ttl_days, int) and not isinstance(ttl_days, bool):
            if verified_at + timedelta(days=ttl_days) < reference_date:
                expired.append(str(item.get("id", "")))
    return sorted(fid for fid in expired if fid)


def _load_workspace_state(workspace: Path, state_override: dict[str, Any] | None = None) -> dict[str, Any]:
    if state_override is not None:
        return state_override
    mem_dir = workspace / ".ai" / "memory"
    return {
        "config": _load_json(workspace / ".ai" / "config.json", {}),
        "constraints": _load_json(mem_dir / "constraints.json", {"items": []}).get("items", []),
        "decisions": _load_json(mem_dir / "decisions.json", {"items": []}).get("items", []),
        "facts": _load_json(mem_dir / "facts.json", {"items": []}).get("items", []),
        "tracks": _load_tracks(workspace),
        "pending_inbox": len(_list_pending_inbox(workspace)),
    }


def _find_escalated_problems(tried_hypotheses: list[dict[str, Any]]) -> list[str]:
    unresolved_hashes: dict[str, list[str]] = {}
    for hyp in tried_hypotheses:
        pid = str(hyp.get("problem_id", ""))
        if not pid:
            continue
        outcome = hyp.get("outcome")
        if outcome == "succeeded":
            unresolved_hashes.pop(pid, None)
        elif outcome == "failed":
            unresolved_hashes.setdefault(pid, []).append(str(hyp.get("hypothesis_hash", "")))
    return sorted(
        pid
        for pid, hashes in unresolved_hashes.items()
        if len(hashes) >= 2 or len(hashes) != len(set(hashes))
    )


def build_index(
    workspace: Path,
    reference_date: date | None = None,
    state_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = _load_workspace_state(workspace, state_override)
    constraints = state["constraints"]
    decisions = state["decisions"]
    facts = state["facts"]
    tracks = state["tracks"]
    pending_inbox_count = int(state["pending_inbox"])

    latest_date = _find_latest_memory_date(constraints, decisions, facts, tracks)
    eff_ref_date = reference_date or _parse_iso_date(latest_date)
    as_of_str = eff_ref_date.isoformat() if eff_ref_date is not None else "init"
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
        escalated_problems = _find_escalated_problems(track.get("tried_hypotheses", []))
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
        "as_of_date": as_of_str,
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
            "pending_inbox": pending_inbox_count,
        },
        "tracks": track_entries,
        "constraints_by_scope": dict(sorted(constraints_by_scope.items())),
        "decisions_by_track": dict(sorted(decisions_by_track.items())),
        "facts_by_track": dict(sorted(facts_by_track.items())),
        "expired_fact_ids": expired_fact_ids,
    }


def _render_tracks_section(sorted_tracks: list[dict[str, Any]], max_rows: int) -> list[str]:
    lines = ["## 2. Peta Track Aktif"]
    if not sorted_tracks:
        lines.append("- *(belum ada track)*")
    elif max_rows <= 0:
        lines.append(f"- *(+{len(sorted_tracks)} track lainnya di `.ai/memory/index.json`)*")
    else:
        lines.append("| Track | Stage | Goal | Langkah Berikutnya |")
        lines.append("| :--- | :--- | :--- | :--- |")
        for track in sorted_tracks[:max_rows]:
            slug = _sanitize_cell(track.get("slug", ""), 28)
            stage = _sanitize_cell(track.get("stage", ""), 22)
            goal = _sanitize_cell(track.get("goal", ""), 56)
            nxt = _sanitize_cell(track.get("next_step", "-"), 52)
            lines.append(f"| `{slug}` | `{stage}` | {goal} | {nxt} |")
        hidden = len(sorted_tracks) - max_rows
        if hidden > 0:
            lines.append(f"- *(+{hidden} track lainnya di `.ai/memory/index.json`)*")
    lines.append("")
    return lines


def _render_rejected_section(rejected_decisions: list[dict[str, Any]], max_rows: int) -> list[str]:
    lines = ["## 3. No Re-litigation Gate (`[REJECTED]`)"]
    if not rejected_decisions:
        lines.append("- *(belum ada opsi berstatus `[REJECTED]`)*")
    elif max_rows <= 0:
        lines.append(f"- *(+{len(rejected_decisions)} entri `[REJECTED]` lainnya di `.ai/memory/decisions.json`)*")
    else:
        for dec in rejected_decisions[:max_rows]:
            topic = _sanitize_cell(dec.get("topic", ""), 48)
            reopen = _sanitize_cell(dec.get("reopen_condition", ""), 56)
            lines.append(
                f"- **`{dec['id']}`** (`{dec['track']}`): {topic} — *Buka ulang jika:* {reopen}"
            )
        hidden = len(rejected_decisions) - max_rows
        if hidden > 0:
            lines.append(f"- *(+{hidden} entri `[REJECTED]` lainnya di `.ai/memory/decisions.json`)*")
    lines.append("")
    return lines


def render_dashboard(
    workspace: Path,
    reference_date: date | None = None,
    state_override: dict[str, Any] | None = None,
) -> str:
    state = _load_workspace_state(workspace, state_override)
    config = state["config"]
    constraints = state["constraints"]
    decisions = state["decisions"]
    tracks = state["tracks"]
    index = build_index(workspace, reference_date=reference_date, state_override=state)
    summary = index["summary"]

    brain_repo = config.get("brain_repo", "ach-santosi/OTAK-AI")
    brain_ver = config.get("brain_version", "v1")
    default_tier = config.get("default_tier", "auto")
    inbox_status = "Sync" if summary["pending_inbox"] == 0 else f"Pending:{summary['pending_inbox']}"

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
            rule_text = str(con["rule"]).replace("\r\n", " ").replace("\n", " ")
            constraint_lines.append(f"- **`{con['id']}`** (`{con['scope']}`): {rule_text}")
    constraint_lines.append("")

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
            f"({summary['tracks_escalated']} `ESCALATION_REQUIRED`) | "
            "**Indeks:** `.ai/memory/index.json` & `.ai/memory/search/`"
        ),
    ]

    stage_rank = {"ESCALATION_REQUIRED": 0, "ACTIVE": 1, "WAITING_USER": 2, "PAUSED": 3, "DONE": 4}
    sorted_tracks = sorted(
        tracks,
        key=lambda t: (stage_rank.get(str(t.get("stage", "")), 9), str(t.get("slug", ""))),
    )
    rejected_decisions = [d for d in decisions if d.get("status") == "REJECTED"]

    # Exact line-budget allocation: iteratively shrink rows until total <= MAX_DASHBOARD_LINES
    fixed_lines = len(header_lines) + len(constraint_lines) + len(footer_lines)
    max_track_rows = len(sorted_tracks)
    max_rejected_rows = len(rejected_decisions)

    while (
        fixed_lines
        + len(_render_tracks_section(sorted_tracks, max_track_rows))
        + len(_render_rejected_section(rejected_decisions, max_rejected_rows))
        > MAX_DASHBOARD_LINES
        and (max_track_rows > 0 or max_rejected_rows > 0)
    ):
        if max_rejected_rows >= max_track_rows and max_rejected_rows > 0:
            max_rejected_rows -= 1
        elif max_track_rows > 0:
            max_track_rows -= 1

    track_lines = _render_tracks_section(sorted_tracks, max_track_rows)
    rejected_lines = _render_rejected_section(rejected_decisions, max_rejected_rows)

    all_lines = header_lines + constraint_lines + track_lines + rejected_lines + footer_lines
    return "\n".join(all_lines) + "\n"


def render_search_artifacts(
    workspace: Path,
    reference_date: date | None = None,
    state_override: dict[str, Any] | None = None,
    archive_overrides: dict[str, str] | None = None,
) -> dict[str, str]:
    """Render deterministic JSON text for all static search index artifacts under .ai/memory/search/."""
    state = _load_workspace_state(workspace, state_override)
    latest_date = _find_latest_memory_date(
        state["constraints"], state["decisions"], state["facts"], state["tracks"]
    )
    eff_ref_date = reference_date or _parse_iso_date(latest_date)
    artifacts = build_search_artifacts(
        workspace=workspace,
        constraints=state["constraints"],
        decisions=state["decisions"],
        facts=state["facts"],
        reference_date=eff_ref_date,
        archive_overrides=archive_overrides,
    )
    return {
        f"{SEARCH_DIR_REL}/{name}": json.dumps(artifacts[name], indent=2, ensure_ascii=False) + "\n"
        for name in SEARCH_ARTIFACTS
    }


def render_workspace_artifacts(
    workspace: Path,
    reference_date: date | None = None,
    state_override: dict[str, Any] | None = None,
) -> tuple[bool, str, str, list[str]]:
    """Build index.json and DASHBOARD.md in memory without touching disk."""
    state = _load_workspace_state(workspace, state_override)
    index_data = build_index(workspace, reference_date=reference_date, state_override=state)
    index_text = json.dumps(index_data, indent=2, ensure_ascii=False) + "\n"
    dashboard_text = render_dashboard(workspace, reference_date=reference_date, state_override=state)
    line_count = len(dashboard_text.splitlines())
    if line_count > MAX_DASHBOARD_LINES:
        return (
            False,
            index_text,
            dashboard_text,
            [
                f"Generated DASHBOARD.md has {line_count} lines (limit: {MAX_DASHBOARD_LINES}). "
                "Reduce active CON-xxx count or revoke obsolete constraints."
            ],
        )
    return True, index_text, dashboard_text, [f"({line_count}/{MAX_DASHBOARD_LINES} lines)"]


def sync_dashboard(
    workspace: Path,
    check_only: bool = False,
    reference_date: date | None = None,
) -> tuple[bool, list[str]]:
    ok_render, index_text, dashboard_text, render_msgs = render_workspace_artifacts(
        workspace,
        reference_date=reference_date,
    )
    if not ok_render:
        return False, render_msgs

    search_files = render_search_artifacts(workspace, reference_date=reference_date)
    line_count = len(dashboard_text.splitlines())
    dashboard_path = workspace / "DASHBOARD.md"
    index_path = workspace / ".ai" / "memory" / "index.json"

    if check_only:
        messages: list[str] = []
        ok = True
        if not dashboard_path.is_file() or dashboard_path.read_text(encoding="utf-8") != dashboard_text:
            messages.append("DASHBOARD.md is missing or out of sync. Run scripts/build_dashboard.py.")
            ok = False
        if not index_path.is_file() or index_path.read_text(encoding="utf-8") != index_text:
            messages.append(".ai/memory/index.json is missing or out of sync. Run scripts/build_dashboard.py.")
            ok = False
        for rel_path, expected_text in search_files.items():
            target = workspace / rel_path
            if not target.is_file() or target.read_text(encoding="utf-8") != expected_text:
                messages.append(f"{rel_path} is missing or out of sync. Run scripts/build_dashboard.py.")
                ok = False
        if ok:
            messages.append(
                f"OK: DASHBOARD.md ({line_count}/{MAX_DASHBOARD_LINES} lines), index.json, "
                "and .ai/memory/search/ are in sync."
            )
        return ok, messages

    atomic_write_text(index_path, index_text)
    for rel_path, content in search_files.items():
        atomic_write_text(workspace / rel_path, content)
    atomic_write_text(dashboard_path, dashboard_text)
    return True, [
        f"BUILT: DASHBOARD.md ({line_count}/{MAX_DASHBOARD_LINES} lines), "
        ".ai/memory/index.json, & .ai/memory/search/."
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build OTAK-AI workspace DASHBOARD.md, index.json, and search index")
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
