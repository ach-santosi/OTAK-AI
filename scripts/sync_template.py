#!/usr/bin/env python3
"""Safe 1-click initializer & non-destructive upgrader for user repo-proyek from templates/user-workspace."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from build_dashboard import sync_dashboard
from validate_workspace import validate_workspace

# Boilerplate files owned by the OTAK-AI template (safe to refresh during upgrade).
# All user data files (PROFILE.md, LESSONS.md, .ai/config.json, .ai/memory/*,
# .ai/sessions/archive.md, .ai/inbox/*, tracks/*) are strictly protected.
WORKFLOW_REL_PATH = ".github/workflows/brain-sync.yml"
TEMPLATE_SYNC_WORKFLOW_REL_PATH = ".github/workflows/template-sync.yml"
WORKFLOW_REL_PATHS = (
    WORKFLOW_REL_PATH,
    TEMPLATE_SYNC_WORKFLOW_REL_PATH,
)
MANAGED_TEMPLATE_FILES = (
    "AGENTS.md",
    *WORKFLOW_REL_PATHS,
)

# Fresh-repo top-level entries allowed when running --mode init (SEDANG-01).
# Any other existing file or directory (including .ai/, tracks/, PROFILE.md,
# .ai/memory/index.json, tracks/*/state.json, etc.) blocks init to prevent data loss.
ALLOWED_INIT_TOP_LEVEL = frozenset(
    {
        ".git",
        ".gitignore",
        ".gitattributes",
        "README.md",
        "LICENSE",
        "LICENSE.md",
        "LICENSE.txt",
    }
)


def _render_managed_workflow(template_text: str, brain_repo: str, brain_version: str) -> str:
    updated = re.sub(
        r"uses:\s*[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/\.github/workflows/(rw-(?:memory|template)-sync\.yml)@[^\s]+",
        rf"uses: {brain_repo}/.github/workflows/\1@{brain_version}",
        template_text,
    )
    updated = re.sub(
        r"brain_repo:\s*[^\s]+",
        f"brain_repo: {brain_repo}",
        updated,
    )
    updated = re.sub(
        r"brain_ref:\s*[^\s]+",
        f"brain_ref: {brain_version}",
        updated,
    )
    return updated


def _render_managed_agents(template_text: str, brain_repo: str) -> str:
    return template_text.replace("ach-santosi/OTAK-AI", brain_repo)


def sync_workspace(
    template_dir: Path,
    target_dir: Path,
    mode: str,
    owner_handle: str | None = None,
    brain_repo: str | None = None,
    brain_version: str | None = None,
    language: str | None = None,
    timezone: str | None = None,
    skip_workflows: bool = False,
    dry_run: bool = False,
) -> tuple[bool, list[str]]:
    if not template_dir.is_dir():
        return False, [f"Template directory does not exist: {template_dir}"]
    if mode not in {"init", "upgrade"}:
        return False, [f"Invalid mode '{mode}' (expected 'init' or 'upgrade')."]

    config_path = target_dir / ".ai" / "config.json"
    messages: list[str] = []

    if mode == "init":
        if target_dir.is_dir():
            disallowed = sorted(
                entry.name for entry in target_dir.iterdir() if entry.name not in ALLOWED_INIT_TOP_LEVEL
            )
            if disallowed:
                return False, [
                    f"Target '{target_dir}' is not empty and contains existing workspace entry/entries: {disallowed}. "
                    "Refusing --mode init to prevent overwriting existing user data. "
                    "Use --mode upgrade for existing workspaces."
                ]
        if dry_run:
            note = " (skipping managed .github/workflows/*.yml)" if skip_workflows else ""
            return True, [f"DRY-RUN INIT: would copy {template_dir} -> {target_dir}{note} and customize config."]

        target_dir.mkdir(parents=True, exist_ok=True)
        for src in sorted(template_dir.rglob("*")):
            rel = src.relative_to(template_dir)
            rel_posix = rel.as_posix()
            if skip_workflows and rel_posix in WORKFLOW_REL_PATHS:
                continue
            dst = target_dir / rel
            if src.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        if owner_handle:
            cfg["owner_handle"] = owner_handle
        if brain_repo:
            cfg["brain_repo"] = brain_repo
        if brain_version:
            cfg["brain_version"] = brain_version
        if language:
            cfg["language"] = language
        if timezone:
            cfg["timezone"] = timezone
        config_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        # Keep managed workflows & AGENTS.md aligned with chosen brain_repo/brain_version
        if not skip_workflows:
            for wf_rel in WORKFLOW_REL_PATHS:
                wf_path = target_dir / wf_rel
                if wf_path.is_file():
                    wf_path.write_text(
                        _render_managed_workflow(
                            wf_path.read_text(encoding="utf-8"), cfg["brain_repo"], cfg["brain_version"]
                        ),
                        encoding="utf-8",
                    )
        agents_path = target_dir / "AGENTS.md"
        agents_path.write_text(
            _render_managed_agents(agents_path.read_text(encoding="utf-8"), cfg["brain_repo"]),
            encoding="utf-8",
        )

        ok, dash_msgs = sync_dashboard(target_dir, check_only=False)
        if not ok:
            return False, dash_msgs
        val_errors = validate_workspace(target_dir, check_dashboard=True)
        if skip_workflows:
            skip_missing = {f"Missing required workspace file: {wf_rel}" for wf_rel in WORKFLOW_REL_PATHS}
            val_errors = [e for e in val_errors if e not in skip_missing]
        if val_errors:
            return False, val_errors
        messages.append(f"INITIALIZED: workspace created at {target_dir} (owner={cfg['owner_handle']}).")
        if skip_workflows:
            messages.append(
                f"NOTICE: Skipped writing {', '.join(WORKFLOW_REL_PATHS)} (--skip-workflows). "
                "Add them manually or re-run with a PAT/App token that has 'workflows: write'."
            )
        messages.extend(dash_msgs)
        return True, messages

    # mode == "upgrade" (strictly non-destructive!)
    if not config_path.is_file():
        return False, [
            f"Target '{target_dir}' is missing .ai/config.json. Use --mode init for a new workspace."
        ]

    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    eff_repo = brain_repo or cfg.get("brain_repo", "ach-santosi/OTAK-AI")
    eff_ver = brain_version or cfg.get("brain_version", "v1")

    planned_updates: list[str] = []
    skipped_workflows: list[str] = []
    for rel in MANAGED_TEMPLATE_FILES:
        src = template_dir / rel
        if not src.is_file():
            return False, [f"Template missing managed file: {rel}"]
        content = src.read_text(encoding="utf-8")
        if rel in WORKFLOW_REL_PATHS:
            content = _render_managed_workflow(content, eff_repo, eff_ver)
        elif rel == "AGENTS.md":
            content = _render_managed_agents(content, eff_repo)
        dst = target_dir / rel
        differs = not dst.is_file() or dst.read_text(encoding="utf-8") != content
        if differs:
            if skip_workflows and rel in WORKFLOW_REL_PATHS:
                skipped_workflows.append(rel)
                continue
            planned_updates.append(rel)
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(content, encoding="utf-8")

    # Ensure inbox placeholder exists without touching pending deltas
    inbox_gitkeep = target_dir / ".ai" / "inbox" / ".gitkeep"
    if not inbox_gitkeep.is_file():
        planned_updates.append(".ai/inbox/.gitkeep")
        if not dry_run:
            inbox_gitkeep.parent.mkdir(parents=True, exist_ok=True)
            inbox_gitkeep.write_text("", encoding="utf-8")

    # Update brain_repo/brain_version in config.json only if explicitly passed
    config_changed = False
    if brain_repo and cfg.get("brain_repo") != brain_repo:
        cfg["brain_repo"] = brain_repo
        config_changed = True
    if brain_version and cfg.get("brain_version") != brain_version:
        cfg["brain_version"] = brain_version
        config_changed = True
    if config_changed:
        planned_updates.append(".ai/config.json (brain pin only)")
        if not dry_run:
            config_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if dry_run:
        msgs = [f"DRY-RUN UPGRADE: would update {planned_updates or ['(no changes)']}."]
        if skipped_workflows:
            msgs.append(
                f"NOTICE: {', '.join(skipped_workflows)} has template updates skipped due to --skip-workflows."
            )
        return True, msgs

    ok, dash_msgs = sync_dashboard(target_dir, check_only=False)
    if not ok:
        return False, dash_msgs
    val_errors = validate_workspace(target_dir, check_dashboard=True)
    if skip_workflows:
        skip_missing = {f"Missing required workspace file: {wf_rel}" for wf_rel in WORKFLOW_REL_PATHS}
        val_errors = [e for e in val_errors if e not in skip_missing]
    if val_errors:
        return False, val_errors

    messages.append(f"UPGRADED: updated {planned_updates or ['(already up to date)']} — user data untouched.")
    if skipped_workflows:
        messages.append(
            f"NOTICE: {', '.join(skipped_workflows)} has template updates skipped (--skip-workflows). "
            "Sync manually from templates/user-workspace or pass a token with 'workflows: write'."
        )
    messages.extend(dash_msgs)
    return True, messages


def main(argv: list[str] | None = None) -> int:
    default_template = Path(__file__).resolve().parent.parent / "templates" / "user-workspace"
    parser = argparse.ArgumentParser(description="Initialize or safely upgrade an OTAK-AI user repo-proyek")
    parser.add_argument("--mode", choices=("init", "upgrade"), required=True)
    parser.add_argument("--target", type=Path, required=True, help="Path to user repo-proyek root")
    parser.add_argument("--template", type=Path, default=default_template, help="Path to templates/user-workspace")
    parser.add_argument("--owner", type=str, default=None, help="GitHub owner handle for .ai/config.json")
    parser.add_argument("--brain-repo", type=str, default=None, help="Public brain repo (owner/repo)")
    parser.add_argument("--brain-version", type=str, default=None, help="Pinned brain version/tag (e.g. v1)")
    parser.add_argument("--language", type=str, default=None, help="Preferred language code (e.g. id, en)")
    parser.add_argument("--timezone", type=str, default=None, help="Preferred IANA timezone (e.g. Asia/Jakarta)")
    parser.add_argument(
        "--skip-workflows",
        action="store_true",
        help="Skip writing .github/workflows/brain-sync.yml (required when running under default GITHUB_TOKEN)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing")
    args = parser.parse_args(argv)

    ok, messages = sync_workspace(
        template_dir=args.template.resolve(),
        target_dir=args.target.resolve(),
        mode=args.mode,
        owner_handle=args.owner,
        brain_repo=args.brain_repo,
        brain_version=args.brain_version,
        language=args.language,
        timezone=args.timezone,
        skip_workflows=args.skip_workflows,
        dry_run=args.dry_run,
    )
    stream = sys.stdout if ok else sys.stderr
    for msg in messages:
        print(msg, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
