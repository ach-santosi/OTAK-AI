#!/usr/bin/env python3
"""Deterministic L3 Specialist Verifier: Static Security, Supply-Chain & Hygiene Auditor.

Uses Python standard library AST + regex analysis to detect concrete, evidence-backed
security and reliability hazards in Python code and GitHub Actions workflows:
- Hardcoded secrets/tokens
- Dangerous Python sinks (eval, exec, os.system, subprocess shell=True, pickle.loads,
  yaml.load without SafeLoader, yaml.unsafe_load, tempfile.mktemp) — including imported
  and aliased names (e.g. `from subprocess import run as srun`)
- GitHub Actions supply-chain/injection risks (pull_request_target in mapping or inline list,
  unpinned @latest, untrusted github.event.* / github.head_ref expressions interpolated
  inside `run:` commands while allowing safe `env:` bindings)
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

SECRET_PATTERNS = (
    ("GITHUB_CLASSIC_TOKEN", re.compile(r"ghp_[A-Za-z0-9]{20,}")),
    ("GITHUB_FINE_GRAINED_TOKEN", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("OPENAI_LIKE_API_KEY", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("AWS_ACCESS_KEY", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("PRIVATE_KEY_BLOCK", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)

UNTRUSTED_GHA_EXPR = re.compile(
    r"\$\{\{\s*(?:"
    r"github\.head_ref"
    r"|github\.event\.(?:issue|pull_request|comment|review|discussion|head_commit)\."
    r"(?:title|body|head\.ref|head\.label|message)"
    r"|github\.event\.commits\[[^\]]*\]\.message"
    r")\s*\}\}"
)
RE_PULL_REQUEST_TARGET = re.compile(
    r"(?:^\s*pull_request_target\s*:|^\s*on\s*:\s*pull_request_target\b|^\s*on\s*:\s*\[[^\]]*\bpull_request_target\b[^\]]*\]|^\s*-\s*pull_request_target\b)"
)
RE_RUN_KEY = re.compile(r"^(\s*)(?:-\s+)?run\s*:(.*)$")
UNPINNED_LATEST = re.compile(r"(?:npx|npm\s+exec|uses:)[^\n]*@latest\b")
SKIP_DIRS = frozenset({".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"})


def _get_call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _get_call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _build_symbol_alias_map(tree: ast.AST) -> dict[str, str]:
    """Map local imported AND assigned/chained identifiers to canonical dotted symbol paths.

    Static limitation: tracks intraprocedural direct imports and simple name/attribute
    reassignments (e.g. `f = eval; g = f; g(x)` or `s = subprocess.run; s(..., shell=True)`),
    not arbitrary dynamic getattr/metaprogramming or interprocedural dataflow.
    """
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name
                aliases[local] = alias.name
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                aliases[local] = f"{mod}.{alias.name}" if mod else alias.name

    # Collect simple assignments (a = b, a = mod.fn, a: Any = b) and resolve chained aliases iteratively
    raw_assigns: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            rhs_name = _get_call_name(node.value)
            if not rhs_name:
                continue
            for target in node.targets:
                if isinstance(target, ast.Name):
                    raw_assigns.append((target.id, rhs_name))
        elif isinstance(node, ast.AnnAssign) and node.value is not None and isinstance(node.target, ast.Name):
            rhs_name = _get_call_name(node.value)
            if rhs_name:
                raw_assigns.append((node.target.id, rhs_name))

    max_iters = min(max(len(raw_assigns) + 1, 1), 128)
    for _ in range(max_iters):
        changed = False
        for lhs, rhs in raw_assigns:
            resolved = _resolve_call_name(rhs, aliases)
            if resolved and aliases.get(lhs) != resolved:
                aliases[lhs] = resolved
                changed = True
        if not changed:
            break
    return aliases


def _resolve_call_name(raw_name: str, aliases: dict[str, str]) -> str:
    if not raw_name:
        return ""
    if raw_name in aliases:
        return aliases[raw_name]
    parts = raw_name.split(".")
    if parts[0] in aliases:
        return ".".join([aliases[parts[0]], *parts[1:]])
    return raw_name


def _scan_python_ast(path: Path, rel: str, text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        findings.append(
            {
                "severity": "KRITIS",
                "rule": "PY_SYNTAX_ERROR",
                "location": f"{rel}:{exc.lineno or 1}",
                "evidence": str(exc.msg),
                "remediation": "Perbaiki galat sintaks Python sebelum merge.",
            }
        )
        return findings

    aliases = _build_symbol_alias_map(tree)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        raw_name = _get_call_name(node.func)
        cname = _resolve_call_name(raw_name, aliases)
        lineno = getattr(node, "lineno", 1)

        if cname in {"eval", "exec", "builtins.eval", "builtins.exec"}:
            findings.append(
                {
                    "severity": "KRITIS",
                    "rule": "PY_DYNAMIC_EXEC",
                    "location": f"{rel}:{lineno}",
                    "evidence": f"Pemanggilan berbahaya `{cname}()` terdeteksi.",
                    "remediation": "Ganti dengan parser deterministik (mis. ast.literal_eval / json.loads).",
                }
            )
        elif cname in {"os.system", "os.popen"}:
            findings.append(
                {
                    "severity": "KRITIS",
                    "rule": "PY_SHELL_EXEC",
                    "location": f"{rel}:{lineno}",
                    "evidence": f"Pemanggilan shell langsung `{cname}()` rentan command injection.",
                    "remediation": "Gunakan subprocess.run([...], shell=False).",
                }
            )
        elif cname.startswith("subprocess.") and cname.split(".")[-1] in {"run", "Popen", "call", "check_call", "check_output"}:
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    findings.append(
                        {
                            "severity": "KRITIS",
                            "rule": "PY_SUBPROCESS_SHELL_TRUE",
                            "location": f"{rel}:{lineno}",
                            "evidence": f"`{cname}(..., shell=True)` rentan command injection.",
                            "remediation": "Kirim list argumen dengan shell=False.",
                        }
                    )
        elif cname in {"pickle.loads", "pickle.load"}:
            findings.append(
                {
                    "severity": "SEDANG",
                    "rule": "PY_UNSAFE_PICKLE",
                    "location": f"{rel}:{lineno}",
                    "evidence": f"`{cname}()` berisiko eksekusi kode arbitrer pada input tak terpercaya.",
                    "remediation": "Gunakan format data aman seperti JSON.",
                }
            )
        elif cname == "yaml.unsafe_load":
            findings.append(
                {
                    "severity": "KRITIS",
                    "rule": "PY_YAML_UNSAFE_LOAD",
                    "location": f"{rel}:{lineno}",
                    "evidence": "`yaml.unsafe_load()` rentan deserialisasi arbitrer.",
                    "remediation": "Gunakan yaml.safe_load().",
                }
            )
        elif cname == "yaml.load":
            has_safe_loader = any(
                kw.arg == "Loader" and "SafeLoader" in _resolve_call_name(_get_call_name(kw.value), aliases)
                for kw in node.keywords
            )
            if not has_safe_loader:
                findings.append(
                    {
                        "severity": "KRITIS",
                        "rule": "PY_YAML_UNSAFE_LOAD",
                        "location": f"{rel}:{lineno}",
                        "evidence": "`yaml.load()` tanpa SafeLoader rentan deserialisasi arbitrer.",
                        "remediation": "Gunakan yaml.safe_load().",
                    }
                )
        elif cname == "tempfile.mktemp":
            findings.append(
                {
                    "severity": "SEDANG",
                    "rule": "PY_INSECURE_MKTEMP",
                    "location": f"{rel}:{lineno}",
                    "evidence": "`tempfile.mktemp()` rentan race condition TOCTOU.",
                    "remediation": "Gunakan tempfile.NamedTemporaryFile() atau tempfile.TemporaryDirectory().",
                }
            )
    return findings


def _scan_workflow(rel: str, text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    in_run_block = False
    run_key_indent = -1

    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        indent = len(line) - len(stripped)

        if in_run_block:
            if stripped and indent <= run_key_indent:
                in_run_block = False
                run_key_indent = -1

        if not stripped or stripped.startswith("#"):
            continue

        if RE_PULL_REQUEST_TARGET.search(line):
            findings.append(
                {
                    "severity": "KRITIS",
                    "rule": "GHA_PULL_REQUEST_TARGET",
                    "location": f"{rel}:{lineno}",
                    "evidence": "Trigger `pull_request_target` dapat mengekspos secret/write token ke kode PR fork.",
                    "remediation": "Gunakan `pull_request` read-only atau isolasi ke `workflow_dispatch`.",
                }
            )

        if UNPINNED_LATEST.search(line):
            findings.append(
                {
                    "severity": "SEDANG",
                    "rule": "GHA_UNPINNED_LATEST",
                    "location": f"{rel}:{lineno}",
                    "evidence": f"Dependensi tidak di-pin (`@latest`): `{stripped[:90]}`.",
                    "remediation": "Pin ke versi semver atau commit SHA spesifik.",
                }
            )

        run_match = RE_RUN_KEY.match(line)
        if run_match:
            val = run_match.group(2).strip()
            if val.startswith(("|", ">")):
                in_run_block = True
                run_key_indent = indent + (2 if stripped.startswith("- ") else 0)
            elif UNTRUSTED_GHA_EXPR.search(val):
                findings.append(
                    {
                        "severity": "KRITIS",
                        "rule": "GHA_SCRIPT_INJECTION",
                        "location": f"{rel}:{lineno}",
                        "evidence": f"Interpolasi langsung input tak terpercaya di `run:`: `{stripped[:90]}`.",
                        "remediation": "Pindahkan ekspresi ke variabel `env:` lalu kutip aman di shell.",
                    }
                )
        elif in_run_block and UNTRUSTED_GHA_EXPR.search(line):
            findings.append(
                {
                    "severity": "KRITIS",
                    "rule": "GHA_SCRIPT_INJECTION",
                    "location": f"{rel}:{lineno}",
                    "evidence": f"Interpolasi langsung input tak terpercaya di blok `run:`: `{stripped[:90]}`.",
                    "remediation": "Pindahkan ekspresi ke variabel `env:` lalu kutip aman di shell.",
                }
            )
    return findings


def _is_workflow_file(path: Path, rel: str) -> bool:
    if path.suffix.lower() not in {".yml", ".yaml"}:
        return False
    resolved_posix = path.resolve().as_posix()
    return "/.github/workflows/" in resolved_posix or rel.startswith("workflows/") or "/workflows/" in f"/{rel}"


def _run_external_sast(target: Path) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Run allowlisted local SAST/linters (ruff, bandit) if installed, strictly with shell=False."""
    import shutil
    import subprocess

    status: dict[str, str] = {}
    ext_findings: list[dict[str, Any]] = []

    ruff_bin = shutil.which("ruff")
    if ruff_bin:
        try:
            proc = subprocess.run(
                [ruff_bin, "check", "--select", "S", "--output-format", "json", str(target)],
                capture_output=True,
                text=True,
                timeout=30,
                shell=False,
                check=False,
            )
            status["ruff"] = f"ran:{ruff_bin}"
            if proc.stdout.strip():
                for item in json.loads(proc.stdout):
                    loc_file = item.get("filename", str(target))
                    loc_row = item.get("location", {}).get("row", 1)
                    ext_findings.append(
                        {
                            "severity": "SEDANG",
                            "rule": f"RUFF_{item.get('code', 'SEC')}",
                            "location": f"{loc_file}:{loc_row}",
                            "evidence": str(item.get("message", ""))[:140],
                            "remediation": "Tinjau temuan SAST ruff (ruleset flake8-bandit S).",
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            status["ruff"] = f"error:{type(exc).__name__}"
    else:
        status["ruff"] = "not_installed"

    bandit_bin = shutil.which("bandit")
    if bandit_bin:
        try:
            bandit_cmd = [bandit_bin]
            if target.is_dir():
                bandit_cmd.append("-r")
            bandit_cmd.extend(["-f", "json", "-q", str(target)])
            proc = subprocess.run(
                bandit_cmd,
                capture_output=True,
                text=True,
                timeout=30,
                shell=False,
                check=False,
            )
            status["bandit"] = f"ran:{bandit_bin}"
            if proc.stdout.strip():
                data = json.loads(proc.stdout)
                for res in data.get("results", []):
                    sev_raw = str(res.get("issue_severity", "MEDIUM")).upper()
                    sev = "KRITIS" if sev_raw == "HIGH" else ("SEDANG" if sev_raw == "MEDIUM" else "RINGAN")
                    ext_findings.append(
                        {
                            "severity": sev,
                            "rule": f"BANDIT_{res.get('test_id', 'B000')}",
                            "location": f"{res.get('filename', str(target))}:{res.get('line_number', 1)}",
                            "evidence": str(res.get("issue_text", ""))[:140],
                            "remediation": "Tinjau & perbaiki temuan Bandit SAST.",
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            status["bandit"] = f"error:{type(exc).__name__}"
    else:
        status["bandit"] = "not_installed"

    return status, ext_findings


def audit_target(
    target: Path,
    ignore_paths: set[str] | None = None,
    with_external: bool = False,
) -> dict[str, Any]:
    target = target.resolve()
    ignored = ignore_paths or set()
    findings: list[dict[str, Any]] = []
    files_scanned = 0

    candidates = [target] if target.is_file() else sorted(target.rglob("*"))
    root_base = target.parent if target.is_file() else target

    for path in candidates:
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        rel = path.relative_to(root_base).as_posix()
        if rel in ignored:
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".pyc", ".ico", ".zip"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        files_scanned += 1

        # Secret regex scan skips only files that declare regex definitions themselves
        is_secret_pattern_decl = rel in {
            "scripts/verifiers/security_hygiene_audit.py",
            "scripts/validate_brain.py",
            "scripts/validate_workspace.py",
        }
        if not is_secret_pattern_decl:
            for lineno, line in enumerate(text.splitlines(), start=1):
                for rule_name, pattern in SECRET_PATTERNS:
                    if pattern.search(line):
                        findings.append(
                            {
                                "severity": "KRITIS",
                                "rule": f"SECRET_{rule_name}",
                                "location": f"{rel}:{lineno}",
                                "evidence": f"Pola kredensial `{rule_name}` terdeteksi.",
                                "remediation": "Hapus secret dari repo dan rotasi kredensial segera.",
                            }
                        )

        # Python AST security scan runs on ALL .py files without exception (including validators/scanners)
        if path.suffix == ".py":
            findings.extend(_scan_python_ast(path, rel, text))

        # GitHub Actions workflow scan works for both directory roots and single-file targets
        if _is_workflow_file(path, rel):
            findings.extend(_scan_workflow(rel, text))

    external_tools: dict[str, str] = {}
    if with_external:
        external_tools, ext_findings = _run_external_sast(target)
        findings.extend(ext_findings)

    counts = {
        "KRITIS": sum(1 for f in findings if f["severity"] == "KRITIS"),
        "SEDANG": sum(1 for f in findings if f["severity"] == "SEDANG"),
        "RINGAN": sum(1 for f in findings if f["severity"] == "RINGAN"),
    }
    if counts["KRITIS"] > 0:
        verdict = "PERLU REVISI"
    elif counts["SEDANG"] > 0:
        verdict = "PERINGATAN"
    else:
        verdict = "LOLOS"
    return {
        "verifier": "security_hygiene_audit",
        "target": str(target),
        "files_scanned": files_scanned,
        "verdict": verdict,
        "counts": counts,
        "external_tools": external_tools,
        "static_limitations": (
            "Pure-stdlib static baseline (AST import/assignment alias tracking + indentation-aware GHA run-block scan); "
            "pass --with-external to also run installed local SAST tools (ruff/bandit). Does not replace full DAST."
        ),
        "findings": findings,
    }


def _format_human(report: dict[str, Any]) -> str:
    c = report["counts"]
    lines = [
        f"VERIFIER: security_hygiene_audit | Verdict: {report['verdict']} "
        f"(KRITIS: {c['KRITIS']} | SEDANG: {c['SEDANG']} | RINGAN: {c['RINGAN']} | Files: {report['files_scanned']})"
    ]
    if report.get("external_tools"):
        ext_summary = ", ".join(f"{k}={v}" for k, v in sorted(report["external_tools"].items()))
        lines.append(f"- External SAST: {ext_summary}")
    if not report["findings"]:
        lines.append("- Tidak ada temuan keamanan/hygiene statis.")
        return "\n".join(lines)
    for item in report["findings"]:
        lines.append(
            f"- [{item['severity']}] {item['rule']} @ {item['location']}: "
            f"{item['evidence']} -> {item['remediation']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic L3 Static Security & Hygiene Verifier")
    parser.add_argument("--target", type=Path, required=True, help="Directory or file to audit")
    parser.add_argument(
        "--with-external",
        action="store_true",
        help="Also run installed local SAST tools (ruff, bandit) if available on PATH",
    )
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    if not args.target.exists():
        print(f"ERROR: Target path does not exist: {args.target}", file=sys.stderr)
        return 2

    report = audit_target(args.target, with_external=args.with_external)
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_human(report))
    return 0 if report["counts"]["KRITIS"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
