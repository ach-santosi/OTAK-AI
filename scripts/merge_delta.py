#!/usr/bin/env python3
"""Crash-recoverable, idempotent Delta-Only Writes merger for OTAK-AI user repo-proyek (.ai/inbox/*.json).

Uses per-file atomic writes (temp file + fsync + os.replace) combined with a
Write-Ahead Commit Journal (.ai/inbox/.merge-txn.json) so interrupted multi-file
commits replay idempotently without duplicating LESSONS.md, archive.md, or IDs.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

from build_dashboard import (
    _find_escalated_problems,
    atomic_write_text,
    render_search_artifacts,
    render_workspace_artifacts,
)
from memory_search import MAX_ARCHIVE_LINES, plan_archive_writes
from validate_workspace import (
    FORBIDDEN_VERIFIED_SOURCES,
    validate_constraints,
    validate_decisions,
    validate_delta,
    validate_facts,
    validate_track_state,
)

TXN_JOURNAL_NAME = ".merge-txn.json"


def _load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return copy.deepcopy(default)
    return json.loads(path.read_text(encoding="utf-8"))


def _serialize_json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


ALLOWED_WAL_WRITE_EXACT = ("DASHBOARD.md", "LESSONS.md")
ALLOWED_WAL_WRITE_DIRS = (".ai/memory", ".ai/sessions", "tracks")


def _assert_no_symlink_ancestors(workspace: Path) -> Path:
    """Walk EVERY ancestor component from filesystem root down to workspace before canonicalization.

    Rejects direct workspace symlinks, parent symlinks (/tmp/parent-link/ws), and multi-level
    ancestor symlinks (/tmp/a/link/b/ws).
    """
    abs_path = Path(os.path.abspath(str(workspace)))
    for curr in list(reversed(abs_path.parents)) + [abs_path]:
        if curr.is_symlink():
            raise ValueError(
                f"Symbolic link ancestor '{curr}' disallowed in workspace path: {workspace!r}"
            )
    if not abs_path.is_dir():
        raise ValueError(f"Workspace path '{workspace}' is not a valid directory.")
    resolved = abs_path.resolve()
    if resolved != abs_path:
        raise ValueError(
            f"Workspace path '{workspace}' canonicalizes outside lexical path ({abs_path} != {resolved})."
        )
    return resolved


def _assert_no_symlink_components(workspace_root: Path, parts: list[str], raw_label: str) -> Path:
    """Walk every path component from workspace_root down to target and reject any symlink."""
    curr = workspace_root
    for part in parts:
        curr = curr / part
        if curr.is_symlink():
            raise ValueError(
                f"Symbolic link component '{part}' disallowed in merge transaction journal path: {raw_label!r}"
            )
    return curr


def _resolve_workspace_path(workspace_root: Path, rel_path: str) -> tuple[Path, Path]:
    """Validate and resolve a strict relative path inside workspace_root.

    Rejects absolute paths, drive-qualified paths, backslashes/empty segments,
    any '.' or '..' traversal components, and any symlink on ANY ancestor or target component.
    Returns (unresolved_candidate, resolved_path).
    """
    if not isinstance(rel_path, str) or not rel_path:
        raise ValueError(f"Invalid relative path in merge transaction journal: {rel_path!r}")
    norm = rel_path.replace("\\", "/")
    if norm.startswith("/") or ":" in norm.split("/")[0]:
        raise ValueError(f"Absolute or drive-qualified path disallowed in journal: {rel_path!r}")
    parts = norm.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"Traversal or empty path segment disallowed in journal: {rel_path!r}")

    candidate = _assert_no_symlink_components(workspace_root, parts, rel_path)
    resolved = candidate.resolve()
    try:
        resolved.relative_to(workspace_root)
    except ValueError as exc:
        raise ValueError(f"Path escapes workspace in merge transaction journal: {rel_path!r}") from exc
    return candidate, resolved


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _resolve_allowed_dir(workspace_root: Path, dir_rel: str) -> Path:
    """Resolve an allowed workspace directory ensuring NO ancestor or leaf component is a symlink."""
    parts = dir_rel.split("/")
    candidate = _assert_no_symlink_components(workspace_root, parts, dir_rel)
    resolved = candidate.resolve()
    if resolved != candidate or not _is_within(resolved, workspace_root):
        raise ValueError(f"Allowed directory '{dir_rel}' resolves outside expected workspace location.")
    return resolved


def _resolve_allowed_wal_write(workspace_root: Path, rel_path: str) -> Path:
    """Resolve and verify a WAL write target against post-resolve file/directory allowlists."""
    _, resolved = _resolve_workspace_path(workspace_root, rel_path)
    exact_allowed = {
        _assert_no_symlink_components(workspace_root, [name], name).resolve()
        for name in ALLOWED_WAL_WRITE_EXACT
    }
    if resolved in exact_allowed:
        return resolved

    for dir_rel in ALLOWED_WAL_WRITE_DIRS:
        allowed_dir = _resolve_allowed_dir(workspace_root, dir_rel)
        if resolved != allowed_dir and _is_within(resolved, allowed_dir):
            return resolved

    raise ValueError(f"Disallowed write target in merge transaction journal: {rel_path!r}")


def _resolve_allowed_wal_inbox_delta(
    workspace_root: Path,
    rel_path: str,
    *,
    in_processed: bool = False,
) -> Path:
    """Resolve and verify a WAL move/unlink delta path strictly inside .ai/inbox/ or .ai/inbox/processed/."""
    _, resolved = _resolve_workspace_path(workspace_root, rel_path)
    base_rel = ".ai/inbox/processed" if in_processed else ".ai/inbox"
    base_dir = _resolve_allowed_dir(workspace_root, base_rel)
    if resolved.parent != base_dir or not resolved.name.endswith(".json") or resolved.name.startswith("."):
        raise ValueError(
            f"Disallowed {'processed' if in_processed else 'inbox'} target in merge transaction journal: {rel_path!r}"
        )
    return resolved


def _apply_commit_journal(workspace: Path, journal_path: Path) -> list[str]:
    """Replay a persisted Write-Ahead Commit Journal idempotently to completion."""
    workspace_root = workspace.resolve()
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    if not isinstance(journal, dict) or journal.get("status") != "COMMITTING":
        raise ValueError(f"Corrupted merge transaction journal at {journal_path}")

    writes = journal.get("writes")
    moves = journal.get("moves")
    unlinks = journal.get("unlinks")
    delta_ids = journal.get("delta_ids", [])

    if not isinstance(writes, dict) or not isinstance(moves, list) or not isinstance(unlinks, list):
        raise ValueError(f"Malformed merge transaction journal structure at {journal_path}")

    # 0. Pre-validate ALL write, move, and unlink paths against post-resolve allowlists before touching disk
    resolved_writes: list[tuple[Path, str]] = []
    for rel_path, content in writes.items():
        if not isinstance(content, str):
            raise ValueError(f"Non-string file content in journal for {rel_path!r}")
        resolved_writes.append((_resolve_allowed_wal_write(workspace_root, rel_path), content))

    resolved_moves: list[tuple[Path, Path]] = []
    for move in moves:
        if not isinstance(move, dict):
            raise ValueError("Malformed move entry in merge transaction journal.")
        src_path = _resolve_allowed_wal_inbox_delta(workspace_root, move.get("src", ""), in_processed=False)
        dest_path = _resolve_allowed_wal_inbox_delta(workspace_root, move.get("dest", ""), in_processed=True)
        resolved_moves.append((src_path, dest_path))

    resolved_unlinks: list[Path] = [
        _resolve_allowed_wal_inbox_delta(workspace_root, rel_dup, in_processed=False)
        for rel_dup in unlinks
    ]

    # 1. Apply exact pre-validated full-file snapshots atomically per file (safe to replay N times)
    for target_path, content in resolved_writes:
        atomic_write_text(target_path, content)

    # 2. Move inbox deltas to processed/ (skip if already moved before crash)
    for src_path, dest_path in resolved_moves:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if src_path.is_file():
            src_path.replace(dest_path)

    # 3. Drop identical duplicate inbox files (skip if already unlinked before crash)
    for dup_path in resolved_unlinks:
        if dup_path.is_file():
            dup_path.unlink()

    # 4. Remove journal ONLY after every file snapshot and inbox transition has succeeded
    journal_path.unlink(missing_ok=True)
    return [str(did) for did in delta_ids]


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


def _clean_archive_line(value: Any) -> str:
    return " ".join(str(value).replace("\r", " ").replace("\n", " ").split())


def _format_archive_entry(delta: dict[str, Any], payload: dict[str, Any]) -> str:
    created = str(delta["created_at"])[:10]
    session_id = delta["session_id"]
    track = _clean_archive_line(payload.get("track") or delta["track"])
    title = _clean_archive_line(payload.get("title") or f"Update track `{track}`")
    summary = _clean_archive_line(payload.get("summary", ""))
    lines = [
        "",
        f"## `[{session_id}]` {created} — {title} (`{track}`)",
        f"- **Delta ID:** `{delta['delta_id']}` (`{delta['source_platform']}`)",
    ]
    tags = payload.get("tags")
    if isinstance(tags, list) and tags:
        clean_tags = [_clean_archive_line(t).replace("`", "") for t in tags if _clean_archive_line(t)]
        if clean_tags:
            lines.append("- **Tags:** " + ", ".join(f"`{t}`" for t in clean_tags))
    links = payload.get("links")
    if isinstance(links, list) and links:
        clean_links = [_clean_archive_line(lk).replace("`", "") for lk in links if _clean_archive_line(lk)]
        if clean_links:
            lines.append("- **Links:** " + ", ".join(f"`{lk}`" for lk in clean_links))
    if summary:
        lines.append(f"- **Ringkasan:** {summary}")
    open_items = payload.get("open_items")
    if isinstance(open_items, list) and open_items:
        lines.append("- **Item Terbuka:** " + "; ".join(_clean_archive_line(x) for x in open_items))
    next_step = payload.get("next_step")
    if isinstance(next_step, str) and _clean_archive_line(next_step):
        lines.append(f"- **Langkah Berikutnya:** {_clean_archive_line(next_step)}")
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
    max_archive_lines: int = MAX_ARCHIVE_LINES,
) -> tuple[bool, list[str]]:
    try:
        workspace = _assert_no_symlink_ancestors(workspace)
    except ValueError as exc:
        return False, [f"SECURITY BLOCKED: {exc}"]
    inbox_dir = workspace / ".ai" / "inbox"
    processed_dir = inbox_dir / "processed"
    journal_path = inbox_dir / TXN_JOURNAL_NAME
    recovered_messages: list[str] = []

    # 0. Crash recovery: replay any unfinished Write-Ahead Commit Journal before reading new deltas
    if journal_path.is_file():
        if dry_run:
            return False, [
                "PENDING RECOVERY: Incomplete merge transaction journal (.ai/inbox/.merge-txn.json) "
                "detected; run merge_delta.py without --dry-run to complete recovery."
            ]
        recovered_ids = _apply_commit_journal(workspace, journal_path)
        recovered_messages.append(
            f"RECOVERED: Completed interrupted merge transaction ({len(recovered_ids)} delta(s): "
            f"{', '.join(recovered_ids) if recovered_ids else 'duplicates-only'})."
        )

    pending_files = (
        sorted(p for p in inbox_dir.glob("*.json") if p.is_file() and not p.name.startswith("."))
        if inbox_dir.is_dir()
        else []
    )

    if not pending_files:
        if recovered_messages:
            return True, recovered_messages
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
                    if "tags" in payload:
                        match["tags"] = payload["tags"]
                    if "links" in payload:
                        match["links"] = payload["links"]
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

    archive_writes = plan_archive_writes(
        workspace,
        archive_text,
        archive_appends,
        max_lines=max_archive_lines,
    )
    search_files = render_search_artifacts(
        workspace,
        reference_date=reference_date,
        state_override=proposed_state,
        archive_overrides=archive_writes if archive_writes else None,
    )

    if dry_run:
        return True, [
            f"DRY-RUN OK: {len(parsed_deltas)} delta(s) validated "
            f"(+{len(duplicate_files_to_drop)} duplicate skipped); DASHBOARD.md {render_msgs[0]}."
        ]

    # 5. Stage complete pre-validated target snapshots into a Write-Ahead Commit Journal
    #    (.ai/inbox/.merge-txn.json) written atomically BEFORE modifying any target file.
    #    If the process crashes mid-commit, the next merge_inbox() replays exact snapshots
    #    idempotently (zero duplicate LESSONS/archive appends, zero duplicate-ID failures).
    staged_writes: dict[str, str] = {
        ".ai/memory/constraints.json": _serialize_json(constraints),
        ".ai/memory/decisions.json": _serialize_json(decisions),
        ".ai/memory/facts.json": _serialize_json(facts),
    }

    for slug, state in sorted(tracks.items()):
        staged_writes[f"tracks/{slug}/state.json"] = _serialize_json(state)
        notes_path = tracks_dir / slug / "notes.md"
        if slug in new_tracks and not notes_path.is_file():
            staged_writes[f"tracks/{slug}/notes.md"] = f"# Track: {state['title']} (`{slug}`)\n\n## Catatan Kerja\n"

    for rel_archive_path, content in archive_writes.items():
        staged_writes[rel_archive_path] = content

    if lessons_appends:
        base = lessons_text if lessons_text.endswith("\n") else lessons_text + "\n"
        staged_writes["LESSONS.md"] = base + "".join(lessons_appends)

    staged_writes[".ai/memory/index.json"] = index_text
    for rel_search_path, content in search_files.items():
        staged_writes[rel_search_path] = content
    staged_writes["DASHBOARD.md"] = dashboard_text

    staged_moves = [
        {
            "src": path.resolve().relative_to(workspace).as_posix(),
            "dest": f".ai/inbox/processed/{delta['delta_id']}.json",
        }
        for path, delta in parsed_deltas
    ]
    staged_unlinks = [dup_path.resolve().relative_to(workspace).as_posix() for dup_path in duplicate_files_to_drop]

    journal_payload = {
        "schema_version": "1.0",
        "status": "COMMITTING",
        "delta_ids": [delta["delta_id"] for _, delta in parsed_deltas],
        "writes": staged_writes,
        "moves": staged_moves,
        "unlinks": staged_unlinks,
    }
    atomic_write_text(journal_path, _serialize_json(journal_payload))

    # 6. Apply staged snapshots (per-file atomic write), move inbox deltas last, and remove journal
    _apply_commit_journal(workspace, journal_path)

    return True, recovered_messages + [
        f"MERGED: {len(parsed_deltas)} delta(s) applied to memory "
        f"({len(duplicate_files_to_drop)} identical duplicate skipped).",
        f"BUILT: DASHBOARD.md {render_msgs[0]}, .ai/memory/index.json, & .ai/memory/search/.",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Merge pending .ai/inbox/*.json deltas with WAL crash-recovery journal"
    )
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
