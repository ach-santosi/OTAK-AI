#!/usr/bin/env python3
"""Deterministic L3 Specialist Verifier: Static Security, Supply-Chain & Hygiene Auditor.

Uses Python standard library AST + regex analysis to detect concrete, evidence-backed
security and reliability hazards in Python code and GitHub Actions workflows:
- Hardcoded secrets/tokens
- Dangerous Python sinks (eval, exec, os.system, subprocess shell=True, pickle.loads, yaml.load)
- GitHub Actions supply-chain/injection risks (pull_request_target, unpinned @latest, untrusted
  github.event.* expressions interpolated directly inside run: blocks)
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
    r"\$\{\{\s*github\.event\.(?:issue|pull_request|comment|review|discussion|head_commit)\."
    r"(?:title|body|head\.ref|head\.label|message)\s*\}\}"
)
UNPINNED_LATEST = re.compile(r"(?:npx|npm\s+exec|uses:)[^\n]*@latest\b")
SKIP_DIRS = frozenset({".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"})


def _get_call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _get_call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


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

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        cname = _get_call_name(node.func)
        lineno = getattr(node, "lineno", 1)

        if cname in {"eval", "exec"}:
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
        elif cname == "yaml.load":
            has_safe_loader = any(
                kw.arg == "Loader" and "SafeLoader" in _get_call_name(kw.value)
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
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if re.search(r"^\s*pull_request_target\s*:", line):
            findings.append(
                {
                    "severity": "KRITIS",
                    "rule": "GHA_PULL_REQUEST_TARGET",
                    "location": f"{rel}:{lineno}",
                    "evidence": "Trigger `pull_request_target` dapat mengekspos secret/write token ke kode PR fork.",
                    "remediation": "Gunakan `pull_request` read-only atau isolasi ke `workflow_dispatch`.",
                }
            )
        if UNTRUSTED_GHA_EXPR.search(line):
            findings.append(
                {
                    "severity": "KRITIS",
                    "rule": "GHA_SCRIPT_INJECTION",
                    "location": f"{rel}:{lineno}",
                    "evidence": f"Interpolasi langsung input tak terpercaya: `{stripped[:90]}`.",
                    "remediation": "Pindahkan ekspresi ke variabel `env:` lalu kutip aman di shell.",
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
    return findings


def audit_target(target: Path, ignore_paths: set[str] | None = None) -> dict[str, Any]:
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

        # Skip self-regex definitions inside security scanner/validators
        is_scanner_self = rel in {
            "scripts/verifiers/security_hygiene_audit.py",
            "scripts/validate_brain.py",
            "scripts/validate_workspace.py",
        }
        if not is_scanner_self:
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

        if path.suffix == ".py" and not is_scanner_self:
            findings.extend(_scan_python_ast(path, rel, text))

        if (".github/workflows/" in rel or rel.startswith("workflows/")) and path.suffix in {".yml", ".yaml"}:
            findings.extend(_scan_workflow(rel, text))

    counts = {
        "KRITIS": sum(1 for f in findings if f["severity"] == "KRITIS"),
        "SEDANG": sum(1 for f in findings if f["severity"] == "SEDANG"),
        "RINGAN": sum(1 for f in findings if f["severity"] == "RINGAN"),
    }
    verdict = "LOLOS" if counts["KRITIS"] == 0 else "PERLU REVISI"
    return {
        "verifier": "security_hygiene_audit",
        "target": str(target),
        "files_scanned": files_scanned,
        "verdict": verdict,
        "counts": counts,
        "findings": findings,
    }


def _format_human(report: dict[str, Any]) -> str:
    c = report["counts"]
    lines = [
        f"VERIFIER: security_hygiene_audit | Verdict: {report['verdict']} "
        f"(KRITIS: {c['KRITIS']} | SEDANG: {c['SEDANG']} | RINGAN: {c['RINGAN']} | Files: {report['files_scanned']})"
    ]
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
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    if not args.target.exists():
        print(f"ERROR: Target path does not exist: {args.target}", file=sys.stderr)
        return 2

    report = audit_target(args.target)
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_human(report))
    return 0 if report["counts"]["KRITIS"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
