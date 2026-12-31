#!/usr/bin/env python3
"""Atomic, idempotent Delta-Only Writes merger for OTAK-AI user repo-proyek (.ai/inbox/*.json)."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from build_dashboard import _find_escalated_problems, atomic_write_text, render_workspace_artifacts
from validate_workspace import (
    FORBIDDEN_VERIFIED_SOURCES,
    validate_constraints,
    validate_decisions,
    validate_delta,
    validate_facts,
    validate_track_state,
)


def _load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return copy.deepcopy(default)
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _unresolved_failures(tried_hypotheses: list[dict[str, Any]], problem_id: str) -> list[dict[str, Any]]:
    unresolved: list[dict[str, Any]] = []
    for entry in tried_hypotheses:
        if entry.get("problem_id") != problem_id:
            continue
        if entry.get("outcome") == "succeeded":
            unresolved.clear()
        elif entry.get("outcome") == "failed":
            unresolved.append(entry)
    return unresolved


def _load_processed_deltas(processed_dir: Path) -> dict[str, dict[str, Any]]:
    processed: dict[str, dict[str, Any]] = {}
    if not processed_dir.is_dir():
        return processed
    for path in sorted(processed_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        did = data.get("delta_id")
        if isinstance(did, str):
            processed[did] = data
    return processed


def _format_archive_entry(delta: dict[str, Any], payload: dict[str, Any]) -> str:
    created = str(delta["created_at"])[:10]
    session_id = delta["session_id"]
    track = payload.get("track") or delta["track"]
    title = payload.get("title") or f"Update track `{track}`"
    summary = str(payload.get("summary", "")).strip()
    lines = [
        "",
        f"## `[{session_id}]` {created} — {title} (`{track}`)",
        f"- **Delta ID:** `{delta['delta_id']}` (`{delta['source_platform']}`)",
    ]
    if summary:
        lines.append(f"- **Ringkasan:** {summary}")
    open_items = payload.get("open_items")
    if isinstance(open_items, list) and open_items:
        lines.append("- **Item Terbuka:** " + "; ".join(str(x) for x in open_items))
    next_step = payload.get("next_step")
    if isinstance(next_step, str) and next_step.strip():
        lines.append(f"- **Langkah Berikutnya:** {next_step.strip()}")
    return "\n".join(lines) + "\n"


def _format_lesson_entry(delta: dict[str, Any], payload: dict[str, Any]) -> str:
    created = str(delta["created_at"])[:10]
    rule = str(payload.get("rule") or payload.get("lesson") or "").strip()
    context = str(payload.get("context", "")).strip()
    suffix = f" *(konteks: {context})*" if context else ""
    return f"- **{created}** (`[{delta['session_id']}]` / `{delta['track']}`): {rule}{suffix}\n"


def merge_inbox(
    workspace: Path,
    dry_run: bool = False,
    reference_date: date | None = None,
) -> tuple[bool, list[str]]:
    inbox_dir = workspace / ".ai" / "inbox"
    processed_dir = inbox_dir / "processed"
    pending_files = sorted(p for p in inbox_dir.glob("*.json") if p.is_file()) if inbox_dir.is_dir() else []

    if not pending_files:
        return True, ["NOOP: No pending delta files in .ai/inbox/."]

    # 1. Parse and validate all pending deltas up front (atomic fail-fast)
    parsed_deltas: list[tuple[Path, dict[str, Any]]] = []
    errors: list[str] = []
    seen_batch_ids: set[str] = set()
    processed_map = _load_processed_deltas(processed_dir)
    duplicate_files_to_drop: list[Path] = []

    for path in pending_files:
        try:
            delta = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{path.name}: invalid JSON ({exc}).")
            continue
        delta_errors = validate_delta(delta, source_name=path.name)
        if delta_errors:
            errors.extend(delta_errors)
            continue

        did = delta["delta_id"]
        if did in seen_batch_ids:
            errors.append(f"{path.name}: duplicate delta_id '{did}' within pending inbox.")
            continue
        seen_batch_ids.add(did)

        if did in processed_map:
            if processed_map[did] == delta:
                duplicate_files_to_drop.append(path)
                continue
            errors.append(f"{path.name}: delta_id '{did}' already processed with different content.")
            continue

        parsed_deltas.append((path, delta))

    if errors:
        return False, errors

    # 2. Load current workspace state into memory
    config = _load_json(workspace / ".ai" / "config.json", {})
    mem_dir = workspace / ".ai" / "memory"
    constraints = _load_json(mem_dir / "constraints.json", {"schema_version": "1.0", "items": []})
    decisions = _load_json(mem_dir / "decisions.json", {"schema_version": "1.0", "items": []})
    facts = _load_json(mem_dir / "facts.json", {"schema_version": "1.0", "items": []})

    tracks: dict[str, dict[str, Any]] = {}
    new_tracks: set[str] = set()
    tracks_dir = workspace / "tracks"
    if tracks_dir.is_dir():
        for state_path in sorted(tracks_dir.glob("*/state.json")):
            if state_path.is_file():
                tracks[state_path.parent.name] = _load_json(state_path, {})

    archive_path = workspace / ".ai" / "sessions" / "archive.md"
    lessons_path = workspace / "LESSONS.md"
    archive_text = archive_path.read_text(encoding="utf-8") if archive_path.is_file() else "# Session Archive\n"
    lessons_text = lessons_path.read_text(encoding="utf-8") if lessons_path.is_file() else "# LESSONS\n"
    archive_appends: list[str] = []
    lessons_appends: list[str] = []

    # 3. Apply operations in memory
    for path, delta in parsed_deltas:
        delta_date = str(delta["created_at"])[:10]
        for op_idx, op in enumerate(delta["operations"]):
            target = op["target"]
            action = op["action"]
            payload = copy.deepcopy(op["payload"])
            op_label = f"{path.name}.operations[{op_idx}] ({target}.{action})"

            if target == "constraints":
                if action == "add":
                    item = payload
                    if any(c.get("id") == item.get("id") for c in constraints["items"]):
                        errors.append(f"{op_label}: constraint '{item.get('id')}' already exists (immutable verbatim).")
                        continue
                    item.setdefault("status", "active")
                    item.setdefault("immutable_verbatim", True)
                    item.setdefault("created_at", delta_date)
                    constraints["items"].append(item)
                elif action == "revoke":
                    cid = payload.get("id")
                    match = next((c for c in constraints["items"] if c.get("id") == cid), None)
                    if match is None:
                        errors.append(f"{op_label}: constraint '{cid}' not found.")
                        continue
                    if match.get("status") == "revoked":
                        errors.append(f"{op_label}: constraint '{cid}' is already revoked.")
                        continue
                    reason = payload.get("revoked_reason")
                    if not isinstance(reason, str) or len(reason) < 3:
                        errors.append(f"{op_label}: revoke requires revoked_reason (>= 3 chars).")
                        continue
                    match["status"] = "revoked"
                    match["revoked_at"] = str(payload.get("revoked_at") or delta_date)
                    match["revoked_reason"] = reason

            elif target == "decisions":
                if action == "add":
                    item = payload
                    if any(d.get("id") == item.get("id") for d in decisions["items"]):
                        errors.append(f"{op_label}: decision '{item.get('id')}' already exists.")
                        continue
                    item.setdefault("track", delta["track"])
                    item.setdefault("archive_ref", delta["session_id"])
                    item.setdefault("decided_at", delta_date)
                    decisions["items"].append(item)
                elif action == "supersede":
                    did = payload.get("id")
                    sup_by = payload.get("superseded_by")
                    match = next((d for d in decisions["items"] if d.get("id") == did), None)
                    if match is None:
                        errors.append(f"{op_label}: decision '{did}' not found.")
                        continue
                    if not isinstance(sup_by, str) or not sup_by:
                        errors.append(f"{op_label}: supersede requires superseded_by.")
                        continue
                    if sup_by == did:
                        errors.append(f"{op_label}: decision '{did}' cannot supersede itself.")
                        continue
                    if match.get("status") == "SUPERSEDED":
                        errors.append(f"{op_label}: decision '{did}' is already SUPERSEDED.")
                        continue
                    if match.get("status") == "REJECTED":
                        reopen_ev = payload.get("reopen_evidence")
                        if not isinstance(reopen_ev, str) or len(reopen_ev.strip()) < 5:
                            errors.append(
                                f"{op_label}: No Re-litigation Gate — superseding REJECTED decision '{did}' "
                                "requires 'reopen_evidence' (>= 5 chars) proving reopen_condition was met."
                            )
                            continue
                        archive_appends.append(
                            _format_archive_entry(
                                delta,
                                {
                                    "track": match.get("track") or delta["track"],
                                    "title": f"Reopen & Supersede `{did}` -> `{sup_by}`",
                                    "summary": f"Syarat buka ulang `{did}` terpenuhi. Bukti: {reopen_ev.strip()}",
                                },
                            )
                        )
                    match["status"] = "SUPERSEDED"
                    match["superseded_by"] = sup_by

            elif target == "facts":
                if action == "add":
                    item = payload
                    if any(f.get("id") == item.get("id") for f in facts["items"]):
                        errors.append(f"{op_label}: fact/hypothesis '{item.get('id')}' already exists.")
                        continue
                    item.setdefault("track", delta["track"])
                    facts["items"].append(item)
                elif action == "refresh":
                    fid = payload.get("id")
                    match = next((f for f in facts["items"] if f.get("id") == fid), None)
                    if match is None:
                        errors.append(f"{op_label}: fact '{fid}' not found.")
                        continue
                    if match.get("epistemic_status") != "verified":
                        errors.append(f"{op_label}: facts.refresh only applies to 'verified' facts (found '{match.get('epistemic_status')}').")
                        continue
                    new_vat = payload.get("verified_at")
                    if not isinstance(new_vat, str) or not new_vat:
                        errors.append(f"{op_label}: facts.refresh requires verified_at (YYYY-MM-DD).")
                        continue
                    match["verified_at"] = new_vat
                    if "ttl_days" in payload:
                        match["ttl_days"] = payload["ttl_days"]
                    if "source" in payload:
                        src = payload["source"]
                        if not isinstance(src, str) or src.strip().lower() in FORBIDDEN_VERIFIED_SOURCES:
                            errors.append(f"{op_label}: Anti-MIST violation — invalid verified source '{src}'.")
                            continue
                        match["source"] = src
                elif action == "revoke":
                    fid = payload.get("id")
                    match = next((f for f in facts["items"] if f.get("id") == fid), None)
                    if match is None:
                        errors.append(f"{op_label}: fact/hypothesis '{fid}' not found.")
                        continue
                    if match.get("epistemic_status") == "refuted":
                        errors.append(f"{op_label}: fact/hypothesis '{fid}' is already refuted.")
                        continue
                    reason = payload.get("refuted_reason")
                    if not isinstance(reason, str) or len(reason) < 3:
                        errors.append(f"{op_label}: facts.revoke requires refuted_reason (>= 3 chars).")
                        continue
                    match["epistemic_status"] = "refuted"
                    match["refuted_reason"] = reason

            elif target == "track_state":
                slug = str(payload.get("slug") or delta["track"])
                if action == "update_track":
                    if slug not in tracks:
                        new_state = {
                            "schema_version": "1.0",
                            "slug": slug,
                            "title": payload.get("title", slug),
                            "stage": payload.get("stage", "ACTIVE"),
                            "goal": payload.get("goal", ""),
                            "done_when": payload.get("done_when", ""),
                            "out_of_scope": payload.get("out_of_scope", []),
                            "updated_at": str(payload.get("updated_at") or delta_date),
                            "tried_hypotheses": [],
                        }
                        if "active_skills" in payload:
                            new_state["active_skills"] = payload["active_skills"]
                        if "next_step" in payload:
                            new_state["next_step"] = payload["next_step"]
                        tracks[slug] = new_state
                        new_tracks.add(slug)
                    else:
                        state = tracks[slug]
                        for field in ("title", "stage", "goal", "done_when", "out_of_scope", "active_skills", "next_step"):
                            if field in payload:
                                state[field] = payload[field]
                        state["updated_at"] = str(payload.get("updated_at") or delta_date)

                elif action == "record_attempt":
                    if slug not in tracks:
                        errors.append(f"{op_label}: track '{slug}' does not exist yet (run update_track first).")
                        continue
                    state = tracks[slug]
                    pid = payload.get("problem_id")
                    hhash = payload.get("hypothesis_hash")
                    outcome = payload.get("outcome")
                    if not isinstance(pid, str) or not isinstance(hhash, str):
                        errors.append(f"{op_label}: record_attempt requires problem_id and hypothesis_hash.")
                        continue

                    unresolved = _unresolved_failures(state.get("tried_hypotheses", []), pid)
                    if len(unresolved) >= 2:
                        errors.append(
                            f"{op_label}: Loop Breaker active — '{pid}' already reached 2/2 failures. "
                            "Use reset_attempts after owner picks a new direction."
                        )
                        continue

                    expected_attempt = len(unresolved) + 1
                    attempt_val = payload.get("attempt", expected_attempt)
                    if attempt_val != expected_attempt:
                        errors.append(
                            f"{op_label}: attempt={attempt_val} does not match expected attempt {expected_attempt} for '{pid}'."
                        )
                        continue

                    entry: dict[str, Any] = {
                        "problem_id": pid,
                        "attempt": attempt_val,
                        "hypothesis_hash": hhash,
                        "summary": payload.get("summary", ""),
                        "outcome": outcome,
                        "recorded_at": str(payload.get("recorded_at") or delta_date),
                    }
                    if "reason" in payload:
                        entry["reason"] = payload["reason"]

                    duplicate_hash = any(e.get("hypothesis_hash") == hhash for e in unresolved)
                    state.setdefault("tried_hypotheses", []).append(entry)
                    state["updated_at"] = str(payload.get("recorded_at") or delta_date)

                    if outcome == "failed" and (attempt_val >= 2 or duplicate_hash):
                        state["stage"] = "ESCALATION_REQUIRED"

                elif action == "reset_attempts":
                    if slug not in tracks:
                        errors.append(f"{op_label}: track '{slug}' does not exist.")
                        continue
                    state = tracks[slug]
                    pid = payload.get("problem_id")
                    reason = str(payload.get("reason", "")).strip()
                    if not isinstance(pid, str) or not reason:
                        errors.append(f"{op_label}: reset_attempts requires problem_id and reason.")
                        continue
                    prior = [e for e in state.get("tried_hypotheses", []) if e.get("problem_id") == pid]
                    if not prior:
                        errors.append(f"{op_label}: no recorded attempts found for '{pid}' in track '{slug}'.")
                        continue
                    state["tried_hypotheses"] = [
                        e for e in state.get("tried_hypotheses", []) if e.get("problem_id") != pid
                    ]
                    remaining_escalated = _find_escalated_problems(state["tried_hypotheses"])
                    if remaining_escalated:
                        state["stage"] = "ESCALATION_REQUIRED"
                    else:
                        state["stage"] = str(payload.get("new_stage") or "ACTIVE")
                    state["updated_at"] = str(payload.get("recorded_at") or delta_date)
                    archive_appends.append(
                        _format_archive_entry(
                            delta,
                            {
                                "track": slug,
                                "title": f"Loop Breaker Reset `{pid}`",
                                "summary": f"Reset {len(prior)} percobaan sebelumnya untuk `{pid}`. Alasan arah baru: {reason}",
                            },
                        )
                    )

            elif target == "archive":
                summary = payload.get("summary")
                if not isinstance(summary, str) or len(summary.strip()) < 3:
                    errors.append(f"{op_label}: archive.append requires non-empty summary (>= 3 chars).")
                    continue
                archive_appends.append(_format_archive_entry(delta, payload))

            elif target == "lessons":
                rule = payload.get("rule") or payload.get("lesson")
                if not isinstance(rule, str) or len(rule.strip()) < 3:
                    errors.append(f"{op_label}: lessons.append requires non-empty 'rule' (>= 3 chars).")
                    continue
                lessons_appends.append(_format_lesson_entry(delta, payload))

    if errors:
        return False, errors

    # 4. Validate entire resulting state AND pre-render DASHBOARD.md in memory BEFORE touching disk (K-4)
    errors.extend(validate_constraints(constraints))
    errors.extend(validate_decisions(decisions))
    errors.extend(validate_facts(facts))
    for slug, state in sorted(tracks.items()):
        errors.extend(validate_track_state(state, expected_slug=slug))

    if errors:
        return False, errors

    proposed_state = {
        "config": config,
        "constraints": constraints["items"],
        "decisions": decisions["items"],
        "facts": facts["items"],
        "tracks": [tracks[s] for s in sorted(tracks)],
        "pending_inbox": 0,
    }
    ok_render, index_text, dashboard_text, render_msgs = render_workspace_artifacts(
        workspace,
        reference_date=reference_date,
        state_override=proposed_state,
    )
    if not ok_render:
        return False, render_msgs

    if dry_run:
        return True, [
            f"DRY-RUN OK: {len(parsed_deltas)} delta(s) validated "
            f"(+{len(duplicate_files_to_drop)} duplicate skipped); DASHBOARD.md {render_msgs[0]}."
        ]

    # 5. Commit all memory, track, archive, lessons, index, and dashboard files atomically
    #    via temp-file + fsync + os.replace BEFORE marking inbox deltas as processed (SEDANG-02).
    _write_json(mem_dir / "constraints.json", constraints)
    _write_json(mem_dir / "decisions.json", decisions)
    _write_json(mem_dir / "facts.json", facts)

    for slug, state in sorted(tracks.items()):
        _write_json(tracks_dir / slug / "state.json", state)
        notes_path = tracks_dir / slug / "notes.md"
        if slug in new_tracks and not notes_path.is_file():
            atomic_write_text(notes_path, f"# Track: {state['title']} (`{slug}`)\n\n## Catatan Kerja\n")

    if archive_appends:
        base = archive_text if archive_text.endswith("\n") else archive_text + "\n"
        atomic_write_text(archive_path, base + "".join(archive_appends))

    if lessons_appends:
        base = lessons_text if lessons_text.endswith("\n") else lessons_text + "\n"
        atomic_write_text(lessons_path, base + "".join(lessons_appends))

    # Write pre-validated index.json and DASHBOARD.md atomically
    atomic_write_text(mem_dir / "index.json", index_text)
    atomic_write_text(workspace / "DASHBOARD.md", dashboard_text)

    # 6. Final commit marker: move processed inbox deltas LAST (by canonical delta_id.json)
    #    so an interrupted run leaves pending deltas in .ai/inbox/ for safe recovery.
    processed_dir.mkdir(parents=True, exist_ok=True)
    for path, delta in parsed_deltas:
        dest = processed_dir / f"{delta['delta_id']}.json"
        path.replace(dest)
    for dup_path in duplicate_files_to_drop:
        dup_path.unlink()

    return True, [
        f"MERGED: {len(parsed_deltas)} delta(s) applied to memory "
        f"({len(duplicate_files_to_drop)} identical duplicate skipped).",
        f"BUILT: DASHBOARD.md {render_msgs[0]} & .ai/memory/index.json.",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Merge pending .ai/inbox/*.json deltas atomically")
    parser.add_argument("--workspace", type=Path, required=True, help="Path to user repo-proyek root")
    parser.add_argument("--dry-run", action="store_true", help="Validate deltas without modifying disk")
    parser.add_argument("--as-of", type=str, default=None, help="Optional YYYY-MM-DD reference date for TTL checks")
    args = parser.parse_args(argv)

    ref_date = date.fromisoformat(args.as_of) if args.as_of else None
    ok, messages = merge_inbox(args.workspace.resolve(), dry_run=args.dry_run, reference_date=ref_date)
    stream = sys.stdout if ok else sys.stderr
    for msg in messages:
        print(msg, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
