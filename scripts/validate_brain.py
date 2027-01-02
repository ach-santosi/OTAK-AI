#!/usr/bin/env python3
"""Deterministic integrity & security validator for the public OTAK-AI repository."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from build_brain import MAX_BUNDLE_BYTES, compile_bundle
from validate_workspace import validate_workspace

MAX_AGENTS_BYTES = 24000
MAX_BOOTSTRAP_CHARS = 1800
MAX_SKILL_LINES = 150
MAX_PLAYBOOK_LINES = 220

REQUIRED_SKILL_HEADINGS = (
    "## 1. Peran & Cakupan",
    "## 2. Protokol Eksekusi",
    "## 3. Gerbang Anti-Sycophancy & Anti-Putar",
    "## 4. Aturan Komposisi & Resolusi Konflik",
    "## 5. Format Output & Delta Memori",
)

REQUIRED_PLAYBOOK_HEADINGS = (
    "## 1. Pemicu & Standar Bukti Minimum",
    "## 2. Alur Diagnostik Senior (Langkah demi Langkah)",
    "## 3. Daftar Failure Modes & Anti-Patterns Nyata",
    "## 4. Rubric Pass/Fail Terukur",
    "## 5. Verifier Eksternal (L3) & Fallback Mobile",
)

REQUIRED_SCHEMAS = (
    "config.schema.json",
    "constraints.schema.json",
    "decisions.schema.json",
    "facts.schema.json",
    "delta.schema.json",
    "track-state.schema.json",
)

SECRET_PATTERNS = (
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def extract_fenced_markdown(text: str) -> str | None:
    match = re.search(r"```markdown\n(.*?)\n```", text, flags=re.DOTALL)
    return match.group(1) if match else None


def validate_brain(root: Path, require_skill_files: bool = True) -> list[str]:
    errors: list[str] = []

    # 1. AGENTS.md size limit (Antigravity 24 KB hard cap)
    agents_path = root / "AGENTS.md"
    if not agents_path.is_file():
        errors.append("Missing AGENTS.md at repository root.")
    else:
        agents_bytes = len(agents_path.read_bytes())
        if agents_bytes > MAX_AGENTS_BYTES:
            errors.append(f"AGENTS.md is {agents_bytes} bytes (limit: {MAX_AGENTS_BYTES} bytes).")

    # 2. Compiled dist/CORE_BUNDLE.md sync & size check
    try:
        expected_bundle = compile_bundle(root)
        bundle_bytes = len(expected_bundle.encode("utf-8"))
        if bundle_bytes > MAX_BUNDLE_BYTES:
            errors.append(f"Compiled CORE_BUNDLE.md is {bundle_bytes} bytes (limit: {MAX_BUNDLE_BYTES} bytes).")
        bundle_path = root / "dist" / "CORE_BUNDLE.md"
        if not bundle_path.is_file():
            errors.append("Missing dist/CORE_BUNDLE.md. Run scripts/build_brain.py.")
        elif bundle_path.read_text(encoding="utf-8") != expected_bundle:
            errors.append("dist/CORE_BUNDLE.md is out of sync with core/*.md.")
    except FileNotFoundError as exc:
        errors.append(str(exc))

    # 3. Bootstrap Project Instruction length check (<= 1,800 chars, well under ChatGPT 8,000 limit)
    bootstrap_path = root / "bootstrap" / "project-instruction.md"
    if not bootstrap_path.is_file():
        errors.append("Missing bootstrap/project-instruction.md.")
    else:
        block = extract_fenced_markdown(bootstrap_path.read_text(encoding="utf-8"))
        if block is None:
            errors.append("bootstrap/project-instruction.md must contain a ```markdown fenced block.")
        elif len(block) > MAX_BOOTSTRAP_CHARS:
            errors.append(
                f"bootstrap/project-instruction.md copy block is {len(block)} chars (limit: {MAX_BOOTSTRAP_CHARS})."
            )

    # 4. registry/skills.json validation, CoSA symmetry & skill module checks
    skills_registry_path = root / "registry" / "skills.json"
    if not skills_registry_path.is_file():
        errors.append("Missing registry/skills.json.")
    else:
        try:
            reg = json.loads(skills_registry_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in registry/skills.json: {exc}")
            reg = None

        if isinstance(reg, dict):
            skills = reg.get("skills", [])
            if not isinstance(skills, list) or not skills:
                errors.append("registry/skills.json must define a non-empty 'skills' list.")
            else:
                ids = [s.get("id") for s in skills if isinstance(s, dict)]
                if len(ids) != len(set(ids)):
                    errors.append("Duplicate skill IDs found in registry/skills.json.")
                skill_map = {s["id"]: s for s in skills if isinstance(s, dict) and "id" in s}
                registered_files: set[Path] = set()
                registered_playbooks: set[Path] = set()
                seen_playbook_ids: set[str] = set()

                for sid, skill in skill_map.items():
                    for field in ("name", "file", "summary", "triggers", "default_tier", "composable_with", "conflicts_with"):
                        if field not in skill:
                            errors.append(f"Skill '{sid}' missing required field '{field}'.")
                    if skill.get("default_tier") not in (1, 2, 3):
                        errors.append(f"Skill '{sid}' has invalid default_tier: {skill.get('default_tier')}.")

                    composable = set(skill.get("composable_with", []))
                    conflicts = set(skill.get("conflicts_with", []))
                    overlap = composable & conflicts
                    if overlap:
                        errors.append(f"Skill '{sid}' lists {sorted(overlap)} in both composable_with and conflicts_with.")

                    for ref in composable | conflicts:
                        if ref == sid:
                            errors.append(f"Skill '{sid}' cannot reference itself in composable_with/conflicts_with.")
                        elif ref not in skill_map:
                            errors.append(f"Skill '{sid}' references unknown skill '{ref}'.")

                    # Enforce symmetry for conflicts_with & composable_with
                    for cid in conflicts:
                        if cid in skill_map and sid not in skill_map[cid].get("conflicts_with", []):
                            errors.append(
                                f"Asymmetric conflict: '{sid}' conflicts_with '{cid}', but '{cid}' does not list '{sid}'."
                            )
                    for cid in composable:
                        if cid in skill_map and sid not in skill_map[cid].get("composable_with", []):
                            errors.append(
                                f"Asymmetric composability: '{sid}' composable_with '{cid}', but '{cid}' does not list '{sid}'."
                            )

                    if "file" in skill:
                        registered_files.add(Path(skill["file"]))

                    if require_skill_files and "file" in skill:
                        skill_file = root / skill["file"]
                        if not skill_file.is_file():
                            errors.append(f"Missing skill file for '{sid}': {skill['file']}")
                        else:
                            skill_text = skill_file.read_text(encoding="utf-8")
                            line_count = len(skill_text.splitlines())
                            if line_count > MAX_SKILL_LINES:
                                errors.append(
                                    f"Skill file '{skill['file']}' has {line_count} lines (limit: {MAX_SKILL_LINES})."
                                )
                            expected_id_tag = f"**ID:** `{sid}`"
                            expected_tier_tag = f"**Default Tier:** `{skill.get('default_tier')}`"
                            if expected_id_tag not in skill_text:
                                errors.append(
                                    f"Skill file '{skill['file']}' missing metadata tag: {expected_id_tag}"
                                )
                            if expected_tier_tag not in skill_text:
                                errors.append(
                                    f"Skill file '{skill['file']}' missing metadata tag: {expected_tier_tag}"
                                )
                            for heading in REQUIRED_SKILL_HEADINGS:
                                if heading not in skill_text:
                                    errors.append(
                                        f"Skill file '{skill['file']}' missing required section '{heading}'."
                                    )

                    # Validate optional L2 specialist playbooks & L3 verifiers
                    playbooks = skill.get("playbooks", [])
                    if playbooks is not None:
                        if not isinstance(playbooks, list):
                            errors.append(f"Skill '{sid}': playbooks must be a list.")
                        else:
                            for pb in playbooks:
                                if not isinstance(pb, dict):
                                    errors.append(f"Skill '{sid}': playbook entry must be an object.")
                                    continue
                                for pfield in ("id", "file", "summary", "triggers"):
                                    if pfield not in pb:
                                        errors.append(f"Skill '{sid}' playbook missing required field '{pfield}'.")
                                pid = pb.get("id")
                                if isinstance(pid, str):
                                    if pid in seen_playbook_ids:
                                        errors.append(f"Duplicate playbook ID '{pid}' in registry/skills.json.")
                                    seen_playbook_ids.add(pid)
                                pfile = pb.get("file")
                                if isinstance(pfile, str):
                                    registered_playbooks.add(Path(pfile))
                                    if require_skill_files:
                                        pb_path = root / pfile
                                        if not pb_path.is_file():
                                            errors.append(f"Missing playbook file for '{pid}': {pfile}")
                                        else:
                                            pb_text = pb_path.read_text(encoding="utf-8")
                                            pb_lines = len(pb_text.splitlines())
                                            if pb_lines > MAX_PLAYBOOK_LINES:
                                                errors.append(
                                                    f"Playbook file '{pfile}' has {pb_lines} lines (limit: {MAX_PLAYBOOK_LINES})."
                                                )
                                            if f"**Playbook ID:** `{pid}`" not in pb_text:
                                                errors.append(
                                                    f"Playbook file '{pfile}' missing metadata tag: **Playbook ID:** `{pid}`"
                                                )
                                            if f"**Parent Skill:** `{sid}`" not in pb_text:
                                                errors.append(
                                                    f"Playbook file '{pfile}' missing metadata tag: **Parent Skill:** `{sid}`"
                                                )
                                            for heading in REQUIRED_PLAYBOOK_HEADINGS:
                                                if heading not in pb_text:
                                                    errors.append(
                                                        f"Playbook file '{pfile}' missing required section '{heading}'."
                                                    )
                                verifier_rel = pb.get("verifier")
                                if verifier_rel is not None:
                                    if not isinstance(verifier_rel, str) or not verifier_rel.startswith("scripts/verifiers/"):
                                        errors.append(
                                            f"Playbook '{pid}': verifier must be under scripts/verifiers/ (got {verifier_rel!r})."
                                        )
                                    elif require_skill_files and not (root / verifier_rel).is_file():
                                        errors.append(f"Playbook '{pid}': missing L3 verifier script '{verifier_rel}'.")

                if require_skill_files:
                    skills_dir = root / "skills"
                    if skills_dir.is_dir():
                        for md_file in sorted(skills_dir.glob("*.md")):
                            rel_skill = md_file.relative_to(root)
                            if rel_skill not in registered_files:
                                errors.append(f"Unregistered skill file found: {rel_skill}")
                        for pb_file in sorted(skills_dir.glob("*/playbooks/*.md")):
                            rel_pb = pb_file.relative_to(root)
                            if rel_pb not in registered_playbooks:
                                errors.append(f"Unregistered playbook file found: {rel_pb}")

    # 5. JSON Schemas presence & valid JSON
    schemas_dir = root / "registry" / "schemas"
    for schema_name in REQUIRED_SCHEMAS:
        schema_path = schemas_dir / schema_name
        if not schema_path.is_file():
            errors.append(f"Missing schema file: registry/schemas/{schema_name}")
            continue
        try:
            data = json.loads(schema_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "$schema" not in data:
                errors.append(f"Schema {schema_name} must be a JSON object with '$schema'.")
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in registry/schemas/{schema_name}: {exc}")

    # 6. Validate shipped templates/user-workspace blueprint
    template_dir = root / "templates" / "user-workspace"
    if not template_dir.is_dir():
        errors.append("Missing templates/user-workspace directory.")
    else:
        for tpl_err in validate_workspace(template_dir, check_dashboard=True):
            errors.append(f"templates/user-workspace: {tpl_err}")

    # 7. GitHub Actions workflows & Promptfoo CI security isolation checks
    workflows_dir = root / ".github" / "workflows"
    required_workflows = (
        "brain-ci.yml",
        "brain-eval.yml",
        "rw-memory-sync.yml",
        "rw-template-sync.yml",
    )
    for wf_name in required_workflows:
        wf_path = workflows_dir / wf_name
        if not wf_path.is_file():
            errors.append(f"Missing required workflow: .github/workflows/{wf_name}")
            continue
        wf_text = wf_path.read_text(encoding="utf-8")
        non_comment_lines = [line for line in wf_text.splitlines() if not line.lstrip().startswith("#")]
        non_comment_text = "\n".join(non_comment_lines)
        if wf_name == "brain-eval.yml":
            if re.search(r"^\s*pull_request(?:_target)?\s*:", non_comment_text, flags=re.MULTILINE):
                errors.append(
                    "SECURITY: .github/workflows/brain-eval.yml must NEVER trigger on pull_request or pull_request_target."
                )
            if "promptfoo@latest" in non_comment_text:
                errors.append(
                    "SECURITY: .github/workflows/brain-eval.yml must pin an exact promptfoo semver instead of '@latest'."
                )
            if "github.sha" not in non_comment_text:
                errors.append(
                    ".github/workflows/brain-eval.yml must bind eval report metadata/artifacts to github.sha."
                )
        if wf_name.startswith("rw-"):
            if "workflow_call:" not in non_comment_text:
                errors.append(f"Reusable workflow .github/workflows/{wf_name} must define 'workflow_call:'.")
            if "runner.temp" not in non_comment_text:
                errors.append(
                    f"Reusable workflow .github/workflows/{wf_name} must clone OTAK-AI into runner.temp (outside workspace)."
                )

    # Verify template caller workflows (brain-sync.yml & template-sync.yml)
    caller_wf = template_dir / ".github" / "workflows" / "brain-sync.yml"
    if caller_wf.is_file():
        caller_text = "\n".join(
            line for line in caller_wf.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")
        )
        if re.search(r"^\s*paths\s*:", caller_text, flags=re.MULTILINE) and re.search(
            r"^\s*paths-ignore\s*:", caller_text, flags=re.MULTILINE
        ):
            errors.append("templates/user-workspace/.github/workflows/brain-sync.yml cannot mix paths and paths-ignore.")

    template_sync_wf = template_dir / ".github" / "workflows" / "template-sync.yml"
    if not template_sync_wf.is_file():
        errors.append("Missing required template caller workflow: templates/user-workspace/.github/workflows/template-sync.yml")
    else:
        ts_text = "\n".join(
            line
            for line in template_sync_wf.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        )
        if "workflow_dispatch:" not in ts_text:
            errors.append("templates/user-workspace/.github/workflows/template-sync.yml must define 'workflow_dispatch:'.")
        if "rw-template-sync.yml@" not in ts_text:
            errors.append("templates/user-workspace/.github/workflows/template-sync.yml must call 'rw-template-sync.yml@'.")
        if "upgrade" not in ts_text or "workflow_token" not in ts_text:
            errors.append(
                "templates/user-workspace/.github/workflows/template-sync.yml must expose 'upgrade' mode and optional 'workflow_token' secret."
            )

    # 8. Promptfoo behavioral evals structure
    evals_dir = root / "evals"
    required_evals = (
        "promptfooconfig.yaml",
        "prompt-template.json",
        "suites/anti-sycophancy.yaml",
        "suites/anti-loop.yaml",
        "suites/compaction.yaml",
        "suites/routing.yaml",
        "suites/specialist-depth.yaml",
    )
    for rel_eval in required_evals:
        epath = evals_dir / rel_eval
        if not epath.is_file():
            errors.append(f"Missing required eval file: evals/{rel_eval}")
        elif epath.suffix == ".json":
            try:
                json.loads(epath.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON in evals/{rel_eval}: {exc}")

    # 9. Public-repo secret scan across text files
    for path in root.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path.suffix in {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".pyc"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(root)
        # Skip scanning regex literals inside validator scripts themselves
        if rel in {Path("scripts/validate_brain.py"), Path("scripts/validate_workspace.py")}:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"Potential secret detected in {rel} (pattern: {pattern.pattern}).")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate OTAK-AI repository integrity")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument(
        "--require-skill-files",
        action="store_true",
        default=True,
        help="Require all skills/*.md files to exist and pass structural/budget checks (default: enabled)",
    )
    parser.add_argument(
        "--allow-missing-skills",
        action="store_true",
        help="Skip skills/*.md presence and content checks (bootstrap/early dev only)",
    )
    args = parser.parse_args(argv)

    require_skills = args.require_skill_files and not args.allow_missing_skills
    errors = validate_brain(args.root.resolve(), require_skill_files=require_skills)
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("PASS: All OTAK-AI brain validations succeeded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
