#!/usr/bin/env python3
"""Hard-gate Delta Inbox emitter for OTAK-AI user repo-proyek.

Prevents soft-prompt JSON schema drift (e.g. wrong keys like 'data' instead of 'payload',
Anti-MIST opinion leaks, duplicate IDs, or Loop Breaker violations) by validating every
delta against validate_delta() AND running an isolated dry-run merge against the current
workspace state BEFORE writing a single byte to .ai/inbox/<delta_id>.json.

Pure Python standard library.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from build_dashboard import atomic_write_text
from merge_delta import _assert_no_symlink_components, merge_inbox
from validate_workspace import validate_delta


def _generate_delta_id(platform: str, created_dt: datetime, ops: list[dict[str, Any]]) -> str:
    ts = created_dt.strftime("%Y%m%d-%H%M%S")
    digest = hashlib.sha256(
        json.dumps({"ts": ts, "platform": platform, "ops": ops}, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:6]
    return f"{ts}-{platform}-{digest}"


def _dry_run_merge_with_candidate(
    workspace: Path,
    delta_id: str,
    delta_text: str,
    reference_date: date | None = None,
) -> tuple[bool, list[str]]:
    """Run merge_inbox(dry_run=True) on an isolated copy of workspace containing the new delta."""
    with tempfile.TemporaryDirectory(prefix="otak-emit-dryrun-") as tmp:
        sim_ws = Path(tmp) / "ws"
        shutil.copytree(
            workspace,
            sim_ws,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv", "node_modules"),
        )
        inbox_dir = sim_ws / ".ai" / "inbox"
        inbox_dir.mkdir(parents=True, exist_ok=True)
        (inbox_dir / f"{delta_id}.json").write_text(delta_text, encoding="utf-8")
        return merge_inbox(sim_ws, dry_run=True, reference_date=reference_date)


def emit_delta(
    workspace: Path,
    *,
    platform: str,
    track: str,
    session_id: str,
    operations: list[dict[str, Any]],
    delta_id: str | None = None,
    created_at: str | None = None,
    reference_date: date | None = None,
    print_only: bool = False,
) -> tuple[bool, dict[str, Any] | None, list[str]]:
    """Build, strictly validate, dry-run merge, and atomically emit 1 delta into .ai/inbox/."""
    ws_root = workspace.resolve()
    now_utc = datetime.now(timezone.utc)
    eff_created = created_at or now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    eff_delta_id = delta_id or _generate_delta_id(platform, now_utc, operations)

    envelope: dict[str, Any] = {
        "schema_version": "1.0",
        "delta_id": eff_delta_id,
        "source_platform": platform,
        "track": track,
        "session_id": session_id,
        "created_at": eff_created,
        "operations": operations,
    }

    # Gate 1: Strict schema/contract validation (blocks 'data' vs 'payload', bad IDs, bad enums, bad tags/links)
    schema_errors = validate_delta(envelope, source_name=f"{eff_delta_id}.json")
    if schema_errors:
        return False, None, [f"SCHEMA GATE BLOCKED: {e}" for e in schema_errors]

    # Gate 2: Reject any symlinked .ai or .ai/inbox components before touching disk
    try:
        inbox_candidate = _assert_no_symlink_components(ws_root, [".ai", "inbox"], ".ai/inbox")
    except ValueError as exc:
        return False, None, [f"SECURITY GATE BLOCKED: {exc}"]

    delta_text = json.dumps(envelope, indent=2, ensure_ascii=False) + "\n"

    # Gate 3: Full semantic & state dry-run merge against current workspace (Anti-MIST, duplicate IDs, Loop Breaker, DASHBOARD <= 100 lines)
    if (ws_root / ".ai" / "config.json").is_file():
        ok_dry, dry_msgs = _dry_run_merge_with_candidate(
            ws_root,
            eff_delta_id,
            delta_text,
            reference_date=reference_date,
        )
        if not ok_dry:
            return False, None, [f"DRY-RUN MERGE GATE BLOCKED: {m}" for m in dry_msgs]

    rel_target = f".ai/inbox/{eff_delta_id}.json"
    if print_only:
        return True, envelope, [f"VALIDATED (print-only): target={rel_target}"]

    target_path = inbox_candidate / f"{eff_delta_id}.json"
    if target_path.exists():
        return False, None, [f"GATE BLOCKED: {rel_target} already exists in inbox."]
    atomic_write_text(target_path, delta_text)
    return True, envelope, [f"EMITTED: {rel_target} (schema + dry-run merge gates PASSED)."]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hard-gate OTAK-AI delta emitter (schema + dry-run merge validated before write)"
    )
    parser.add_argument("--workspace", type=Path, required=True, help="Path to user repo-proyek root")
    parser.add_argument(
        "--platform",
        type=str,
        default="antigravity",
        choices=("chatgpt", "claude", "antigravity", "github-mobile", "other"),
    )
    parser.add_argument("--track", type=str, required=True, help="Track slug (e.g. getting-started)")
    parser.add_argument("--session", dest="session_id", type=str, required=True, help="Session ID (e.g. S03)")
    parser.add_argument("--ops-json", type=str, default=None, help="JSON array string of operations")
    parser.add_argument("--ops-file", type=Path, default=None, help="Path to JSON file containing operations array")
    parser.add_argument("--delta-id", type=str, default=None, help="Optional explicit delta_id")
    parser.add_argument("--created-at", type=str, default=None, help="Optional ISO timestamp")
    parser.add_argument("--as-of", type=str, default=None, help="Optional YYYY-MM-DD reference date for dry-run")
    parser.add_argument(
        "--print-only",
        action="store_true",
        help="Validate and print DELTA MEMORI SIAP SIMPAN JSON without writing to disk",
    )
    args = parser.parse_args(argv)

    if args.ops_file is not None:
        raw_ops = args.ops_file.read_text(encoding="utf-8")
    elif args.ops_json is not None:
        raw_ops = args.ops_json
    else:
        raw_ops = sys.stdin.read()

    try:
        ops = json.loads(raw_ops)
    except json.JSONDecodeError as exc:
        print(f"ERROR: Invalid operations JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(ops, list) or not ops:
        print("ERROR: operations must be a non-empty JSON array.", file=sys.stderr)
        return 2

    ref_date = date.fromisoformat(args.as_of) if args.as_of else None
    ok, envelope, msgs = emit_delta(
        workspace=args.workspace.resolve(),
        platform=args.platform,
        track=args.track,
        session_id=args.session_id,
        operations=ops,
        delta_id=args.delta_id,
        created_at=args.created_at,
        reference_date=ref_date,
        print_only=args.print_only,
    )
    if not ok:
        for m in msgs:
            print(m, file=sys.stderr)
        return 1

    if args.print_only and envelope is not None:
        print(f"DELTA MEMORI SIAP SIMPAN -> .ai/inbox/{envelope['delta_id']}.json")
        print(json.dumps(envelope, indent=2, ensure_ascii=False))
    else:
        for m in msgs:
            print(m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
