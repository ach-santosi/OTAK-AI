#!/usr/bin/env python3
"""Regression & differential tests closing all valid findings from Tier 3 Audit of 58fca44:
K-01/K-03 (SSRF redirect + IP pinning), K-02 (fail-closed emit_delta), S-01 (symlink workspace root),
S-02 (TOCTOU exclusive creation), S-03 (differential schema checks), S-04 (cross-index integrity),
S-08 (GHA SHA pinning), S-09 (bootstrap sync), R-01 (hop label), R-02 (PERINGATAN verdict)."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
VERIFIERS_DIR = SCRIPTS_DIR / "verifiers"
TEMPLATE_DIR = ROOT / "templates" / "user-workspace"

for p in (str(SCRIPTS_DIR), str(VERIFIERS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import emit_delta  # noqa: E402
import evidence_audit  # noqa: E402
import merge_delta  # noqa: E402
import query_memory  # noqa: E402
import security_hygiene_audit  # noqa: E402
import validate_workspace  # noqa: E402


def _make_temp_workspace(tmp_root: Path) -> Path:
    ws = tmp_root / "workspace"
    shutil.copytree(TEMPLATE_DIR, ws)
    return ws


def _valid_dec_ops() -> list[dict]:
    return [
        {
            "target": "decisions",
            "action": "add",
            "payload": {
                "id": "DEC-701",
                "track": "getting-started",
                "status": "CONFIRMED",
                "topic": "Fail-closed security test",
                "reason": "Verify strict gate enforcement.",
                "evidence": ["tests/test_audit_58fca44_fixes.py"],
                "archive_ref": "S13",
                "decided_at": "2026-12-31",
                "tags": ["security", "hard-gate"],
            },
        }
    ]


class Audit58fca44FixTests(unittest.TestCase):
    def test_k01_k03_ssrf_redirect_to_loopback_nonstandard_port_and_dualstack_blocked(self) -> None:
        # 1. Dual-stack DNS containing 1 public IP and 1 private/loopback IP must be REJECTED
        fake_dual = [
            (2, 1, 6, "", ("93.184.216.34", 443)),
            (2, 1, 6, "", ("127.0.0.1", 443)),
        ]
        with mock.patch("evidence_audit.socket.getaddrinfo", return_value=fake_dual):
            self.assertEqual(evidence_audit._resolve_public_ips("dual.example", 443), [])

        # 2. Non-standard port blocked before DNS
        res_port = evidence_audit._verify_url_live("https://example.com:8443/secret")
        self.assertEqual(res_port["status"], "BLOCKED_NON_PUBLIC_HOST")

        # 3. Redirect from public host -> http://127.0.0.1/latest/meta-data MUST be blocked at hop 2
        class _FakeResp:
            def __init__(self, status: int, location: str | None = None, body: bytes = b"") -> None:
                self.status = status
                self._loc = location
                self._body = body

            def getheader(self, name: str) -> str | None:
                return self._loc if name.lower() == "location" else None

            def read(self, _n: int = -1) -> bytes:
                return self._body

        opened_targets: list[tuple[str, str, int, str]] = []

        class _FakeConn:
            def __init__(self, scheme: str, host: str, port: int, pinned_ip: str, _timeout: float) -> None:
                opened_targets.append((scheme, host, port, pinned_ip))

            def request(self, _method: str, _path: str, headers: dict | None = None) -> None:
                self._headers = headers or {}

            def getresponse(self) -> _FakeResp:
                return _FakeResp(302, location="http://127.0.0.1/latest/meta-data")

            def close(self) -> None:
                pass

        def _fake_resolve(host: str, port: int) -> list[str]:
            if host == "public.example" and port == 443:
                return ["93.184.216.34"]
            return []

        with (
            mock.patch("evidence_audit._resolve_public_ips", side_effect=_fake_resolve),
            mock.patch("evidence_audit._open_pinned_connection", side_effect=_FakeConn),
        ):
            res_redir = evidence_audit._verify_url_live("https://public.example/start")
            self.assertEqual(res_redir["status"], "BLOCKED_NON_PUBLIC_HOST")
            self.assertEqual(res_redir["blocked_target"], "http://127.0.0.1/latest/meta-data")
            # Only 1 connection opened (to pinned public IP 93.184.216.34); ZERO connection to 127.0.0.1
            self.assertEqual(opened_targets, [("https", "public.example", 443, "93.184.216.34")])

    def test_k02_emit_delta_fail_closed_on_missing_symlink_or_corrupt_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Missing .ai/config.json -> MUST fail closed
            ws_missing = _make_temp_workspace(Path(td) / "m1")
            (ws_missing / ".ai" / "config.json").unlink()
            ok, _, msgs = emit_delta.emit_delta(
                ws_missing,
                platform="antigravity",
                track="getting-started",
                session_id="S13",
                operations=_valid_dec_ops(),
                delta_id="20261231-130000-antigravity-fc0001",
                created_at="2026-12-31T13:00:00Z",
                reference_date=date(2026, 12, 31),
            )
            self.assertFalse(ok)
            self.assertTrue(any("missing mandatory .ai/config.json" in m for m in msgs))
            self.assertEqual(list((ws_missing / ".ai" / "inbox").glob("*.json")), [])

            # Symlinked .ai/config.json -> MUST fail closed
            ws_sym = _make_temp_workspace(Path(td) / "m2")
            outside_cfg = Path(td) / "outside_cfg.json"
            outside_cfg.write_text((ws_sym / ".ai" / "config.json").read_text(encoding="utf-8"), encoding="utf-8")
            (ws_sym / ".ai" / "config.json").unlink()
            os.symlink(outside_cfg, ws_sym / ".ai" / "config.json")
            ok_s, _, msgs_s = emit_delta.emit_delta(
                ws_sym,
                platform="antigravity",
                track="getting-started",
                session_id="S13",
                operations=_valid_dec_ops(),
                delta_id="20261231-130001-antigravity-fc0002",
                created_at="2026-12-31T13:00:01Z",
                reference_date=date(2026, 12, 31),
            )
            self.assertFalse(ok_s)
            self.assertTrue(any("SECURITY GATE BLOCKED" in m for m in msgs_s))

            # Corrupt JSON .ai/config.json -> MUST fail closed
            ws_bad = _make_temp_workspace(Path(td) / "m3")
            (ws_bad / ".ai" / "config.json").write_text("{corrupt json", encoding="utf-8")
            ok_b, _, msgs_b = emit_delta.emit_delta(
                ws_bad,
                platform="antigravity",
                track="getting-started",
                session_id="S13",
                operations=_valid_dec_ops(),
                delta_id="20261231-130002-antigravity-fc0003",
                created_at="2026-12-31T13:00:02Z",
                reference_date=date(2026, 12, 31),
            )
            self.assertFalse(ok_b)
            self.assertTrue(any("invalid .ai/config.json" in m for m in msgs_b))

    def test_s01_s02_symlink_workspace_root_blocked_and_exclusive_create_no_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            real_ws = _make_temp_workspace(Path(td) / "real")
            link_ws = Path(td) / "ws_symlink"
            os.symlink(real_ws, link_ws)

            ok_e, _, msgs_e = emit_delta.emit_delta(
                link_ws,
                platform="antigravity",
                track="getting-started",
                session_id="S13",
                operations=_valid_dec_ops(),
                delta_id="20261231-130010-antigravity-sy0001",
                created_at="2026-12-31T13:00:10Z",
            )
            self.assertFalse(ok_e)
            self.assertTrue(any("symbolic link" in m.lower() for m in msgs_e))

            ok_m, msgs_m = merge_delta.merge_inbox(link_ws, dry_run=True)
            self.assertFalse(ok_m)
            self.assertTrue(any("symbolic link" in m.lower() for m in msgs_m))

            # S-02: exclusive create refuses to overwrite existing inbox file
            target_id = "20261231-130011-antigravity-ex0001"
            ok1, _, _ = emit_delta.emit_delta(
                real_ws,
                platform="antigravity",
                track="getting-started",
                session_id="S13",
                operations=_valid_dec_ops(),
                delta_id=target_id,
                created_at="2026-12-31T13:00:11Z",
                reference_date=date(2026, 12, 31),
            )
            self.assertTrue(ok1)
            ok2, _, msgs2 = emit_delta.emit_delta(
                real_ws,
                platform="antigravity",
                track="getting-started",
                session_id="S13",
                operations=_valid_dec_ops(),
                delta_id=target_id,
                created_at="2026-12-31T13:00:11Z",
                reference_date=date(2026, 12, 31),
            )
            self.assertFalse(ok2)
            self.assertTrue(any("already exists" in m or "DRY-RUN MERGE GATE BLOCKED" in m for m in msgs2))

    def test_s03_differential_schema_required_fields_and_enums(self) -> None:
        schemas_dir = ROOT / "registry" / "schemas"
        cfg_schema = json.loads((schemas_dir / "config.schema.json").read_text(encoding="utf-8"))
        base_cfg = json.loads((TEMPLATE_DIR / ".ai" / "config.json").read_text(encoding="utf-8"))
        for req_key in cfg_schema["required"]:
            sample = dict(base_cfg)
            del sample[req_key]
            errs = validate_workspace.validate_config(sample)
            self.assertTrue(errs, f"validate_config failed to reject missing schema required key '{req_key}'")

        dec_schema = json.loads((schemas_dir / "decisions.schema.json").read_text(encoding="utf-8"))
        dec_req = dec_schema["properties"]["items"]["items"]["required"]
        for req_key in dec_req:
            item = {
                "id": "DEC-001",
                "track": "t1",
                "status": "CONFIRMED",
                "topic": "Valid topic",
                "reason": "Valid reason text",
                "evidence": ["proof"],
                "archive_ref": "S01",
                "decided_at": "2026-12-31",
            }
            del item[req_key]
            errs = validate_workspace.validate_decisions({"schema_version": "1.0", "items": [item]})
            self.assertTrue(errs, f"validate_decisions failed to reject missing required key '{req_key}'")

    def test_s04_cross_index_integrity_detects_unknown_ids(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = _make_temp_workspace(Path(td))
            graph_path = ws / ".ai" / "memory" / "search" / "graph.json"
            gdata = json.loads(graph_path.read_text(encoding="utf-8"))
            gdata.setdefault("adjacency", {})["DEC-9999"] = [{"target": "FCT-8888", "rel": "links"}]
            graph_path.write_text(json.dumps(gdata, indent=2), encoding="utf-8")
            errs = validate_workspace.validate_workspace(ws, check_dashboard=False)
            self.assertTrue(any("missing from catalog" in e for e in errs))
            self.assertTrue(any("points outside catalog" in e for e in errs))

    def test_s08_s09_r01_r02_gha_sha_pin_bootstrap_sync_hop_label_and_verdict(self) -> None:
        # S-08: Every third-party actions/* ref in .github/workflows/*.yml pinned to 40-char hex SHA
        sha_re = re.compile(r"uses:\s+actions/[a-zA-Z0-9_-]+@[0-9a-f]{40}\b")
        any_action_re = re.compile(r"uses:\s+actions/")
        for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
            for lineno, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), start=1):
                if any_action_re.search(line):
                    self.assertRegex(line, sha_re, f"{wf.name}:{lineno} must pin action to 40-char commit SHA")

        # S-09: bootstrap copyable block mentions emit_delta.py and stays <= 1800 chars
        bs_text = (ROOT / "bootstrap" / "project-instruction.md").read_text(encoding="utf-8")
        m = re.search(r"```markdown\n(.*?)\n```", bs_text, re.S)
        self.assertIsNotNone(m)
        copyable = m.group(1) if m else ""
        self.assertIn("emit_delta.py", copyable)
        self.assertLessEqual(len(copyable), 1800)

        # R-01: query_memory human output reflects actual hops count
        fake_res = {
            "query": "test",
            "total_matched": 1,
            "total_indexed": 2,
            "hits": [
                {
                    "id": "DEC-001",
                    "type": "DEC",
                    "status": "CONFIRMED",
                    "track": "t1",
                    "date": "2026-12-31",
                    "score": 1.0,
                    "title": "A",
                    "source_file": ".ai/memory/decisions.json",
                    "matched": ["test"],
                }
            ],
            "linked_context": [
                {
                    "id": "FCT-002",
                    "hop": 2,
                    "type": "FCT",
                    "status": "verified",
                    "track": "t1",
                    "title": "B",
                    "via": ["DEC-001(links)"],
                    "source_file": ".ai/memory/facts.json",
                }
            ],
        }
        human = query_memory._format_human(fake_res, hops=2)
        self.assertIn("[LINKED CONTEXT (hops=2)]", human)
        self.assertIn("[hop=2]", human)

        # R-02: security_hygiene_audit returns PERINGATAN (not LOLOS) on SEDANG > 0
        with tempfile.TemporaryDirectory() as td:
            wf_dir = Path(td) / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "t.yml").write_text(
                "name: t\non: [push]\npermissions:\n  contents: read\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@latest\n",
                encoding="utf-8",
            )
            rep = security_hygiene_audit.audit_target(Path(td))
            self.assertEqual(rep["counts"]["KRITIS"], 0)
            self.assertGreater(rep["counts"]["SEDANG"], 0)
            self.assertEqual(rep["verdict"], "PERINGATAN")

    def test_pr17_sedang01_template_sync_caller_workflow(self) -> None:
        import sync_template
        import validate_brain

        tpl_dir = ROOT / "templates" / "user-workspace"
        ts_tpl = tpl_dir / ".github" / "workflows" / "template-sync.yml"
        self.assertTrue(ts_tpl.is_file(), "template-sync.yml caller workflow must ship in templates/user-workspace")

        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "user-repo"
            ok, msgs = sync_template.sync_workspace(
                template_dir=tpl_dir,
                target_dir=target,
                mode="init",
                owner_handle="tester",
                brain_repo="ach-santosi/OTAK-AI",
                brain_version="97954dbfe4b0b794b41a6dc6df8a9115d69b0169",
                skip_workflows=False,
            )
            self.assertTrue(ok, msgs)
            ts_dst = target / ".github" / "workflows" / "template-sync.yml"
            self.assertTrue(ts_dst.is_file())
            ts_text = ts_dst.read_text(encoding="utf-8")
            self.assertIn("rw-template-sync.yml@97954dbfe4b0b794b41a6dc6df8a9115d69b0169", ts_text)
            self.assertIn("brain_ref: 97954dbfe4b0b794b41a6dc6df8a9115d69b0169", ts_text)
            self.assertIn("workflow_token: ${{ secrets.WORKFLOW_TOKEN }}", ts_text)

            # Upgrade with --skip-workflows must not fail or overwrite workflow files
            ts_dst.write_text("# custom local marker\n", encoding="utf-8")
            ok2, msgs2 = sync_template.sync_workspace(
                template_dir=tpl_dir,
                target_dir=target,
                mode="upgrade",
                skip_workflows=True,
            )
            self.assertTrue(ok2, msgs2)
            self.assertEqual(ts_dst.read_text(encoding="utf-8"), "# custom local marker\n")
            self.assertTrue(any("template-sync.yml" in m and "--skip-workflows" in m for m in msgs2))

        # validate_brain must pass on current repo (includes template-sync.yml check)
        self.assertEqual(validate_brain.validate_brain(ROOT, require_skill_files=True), [])


if __name__ == "__main__":
    unittest.main()
