#!/usr/bin/env python3
"""Unit & security regression tests for Hard-Gate emit_delta, upgraded retrieval,
opt-in L3 verifier modes, claim_citation_linter, and full 7/7 L2 playbooks."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
VERIFIERS_DIR = SCRIPTS_DIR / "verifiers"
TEMPLATE_DIR = ROOT / "templates" / "user-workspace"

for p in (str(SCRIPTS_DIR), str(VERIFIERS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_dashboard  # noqa: E402
import claim_citation_linter  # noqa: E402
import emit_delta  # noqa: E402
import evidence_audit  # noqa: E402
import memory_search  # noqa: E402
import merge_delta  # noqa: E402
import security_hygiene_audit  # noqa: E402


def _make_temp_workspace(tmp_root: Path) -> Path:
    ws = tmp_root / "workspace"
    shutil.copytree(TEMPLATE_DIR, ws)
    return ws


class HardGateAndFullSkillsTests(unittest.TestCase):
    def test_emit_delta_blocks_schema_drift_antimist_duplicate_and_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = _make_temp_workspace(Path(td))

            # 1. Wrong key 'data' instead of 'payload' (soft-prompt drift)
            ok, env, msgs = emit_delta.emit_delta(
                ws,
                platform="antigravity",
                track="getting-started",
                session_id="S10",
                operations=[
                    {
                        "target": "decisions",
                        "action": "add",
                        "data": {"id": "DEC-010", "topic": "Salah key"},
                    }
                ],
            )
            self.assertFalse(ok)
            self.assertIsNone(env)
            self.assertTrue(any("SCHEMA GATE BLOCKED" in m for m in msgs))
            self.assertEqual(list((ws / ".ai" / "inbox").glob("*.json")), [])

            # 2. Anti-MIST: verified fact without primary source
            ok2, _, msgs2 = emit_delta.emit_delta(
                ws,
                platform="antigravity",
                track="getting-started",
                session_id="S10",
                operations=[
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-099",
                            "claim": "Opini tanpa sumber",
                            "epistemic_status": "verified",
                            "verified_at": "2026-12-31",
                            "ttl_days": 30,
                        },
                    }
                ],
            )
            self.assertFalse(ok2)
            self.assertTrue(any("GATE BLOCKED" in m for m in msgs2))

            # 3. Valid delta with --print-only does not write to disk
            valid_ops = [
                {
                    "target": "decisions",
                    "action": "add",
                    "payload": {
                        "id": "DEC-010",
                        "track": "getting-started",
                        "status": "CONFIRMED",
                        "topic": "Gunakan hard gate emit_delta",
                        "reason": "Mencegah malformed JSON masuk inbox.",
                        "evidence": ["tests/test_hard_gate_and_full_skills.py"],
                        "archive_ref": "S10",
                        "decided_at": "2026-12-31",
                        "tags": ["hard-gate", "delta", "schema", "keamanan"],
                    },
                }
            ]
            ok_po, env_po, msgs_po = emit_delta.emit_delta(
                ws,
                platform="chatgpt",
                track="getting-started",
                session_id="S10",
                operations=valid_ops,
                delta_id="20261231-120000-chatgpt-po1001",
                created_at="2026-12-31T12:00:00Z",
                reference_date=date(2026, 12, 31),
                print_only=True,
            )
            self.assertTrue(ok_po, f"Unexpected failure: {msgs_po}")
            self.assertIsNotNone(env_po)
            self.assertEqual(list((ws / ".ai" / "inbox").glob("*.json")), [])

            # 4. Valid emit writes atomically and merges cleanly
            ok_w, _, msgs_w = emit_delta.emit_delta(
                ws,
                platform="antigravity",
                track="getting-started",
                session_id="S10",
                operations=valid_ops,
                delta_id="20261231-120001-antigravity-ok1001",
                created_at="2026-12-31T12:00:01Z",
                reference_date=date(2026, 12, 31),
            )
            self.assertTrue(ok_w, f"Unexpected failure: {msgs_w}")
            self.assertTrue((ws / ".ai" / "inbox" / "20261231-120001-antigravity-ok1001.json").is_file())
            merged_ok, _ = merge_delta.merge_inbox(ws, dry_run=False, reference_date=date(2026, 12, 31))
            self.assertTrue(merged_ok)

            # 5. Duplicate DEC-010 blocked at Gate 3 (dry-run merge)
            ok_dup, _, msgs_dup = emit_delta.emit_delta(
                ws,
                platform="antigravity",
                track="getting-started",
                session_id="S11",
                operations=valid_ops,
                delta_id="20261231-120002-antigravity-dup101",
                created_at="2026-12-31T12:00:02Z",
                reference_date=date(2026, 12, 31),
            )
            self.assertFalse(ok_dup)
            self.assertTrue(any("DRY-RUN MERGE GATE BLOCKED" in m for m in msgs_dup))
            self.assertFalse((ws / ".ai" / "inbox" / "20261231-120002-antigravity-dup101.json").exists())

            # 6. Symlink .ai/inbox blocked at Gate 2
            decoy = ws / "decoy_inbox"
            decoy.mkdir()
            shutil.rmtree(ws / ".ai" / "inbox")
            os.symlink(decoy, ws / ".ai" / "inbox")
            ok_sym, _, msgs_sym = emit_delta.emit_delta(
                ws,
                platform="antigravity",
                track="getting-started",
                session_id="S12",
                operations=[
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-011",
                            "track": "getting-started",
                            "status": "CONFIRMED",
                            "topic": "Blocked by symlink",
                            "reason": "Test symlink gate",
                            "evidence": ["test"],
                            "archive_ref": "S12",
                            "decided_at": "2026-12-31",
                        },
                    }
                ],
                delta_id="20261231-120003-antigravity-sym101",
                created_at="2026-12-31T12:00:03Z",
            )
            self.assertFalse(ok_sym)
            self.assertTrue(any("SECURITY GATE BLOCKED" in m for m in msgs_sym))
            self.assertEqual(list(decoy.iterdir()), [])

    def test_memory_search_bilingual_synonym_fuzzy_and_2hop_graph(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = _make_temp_workspace(Path(td))
            mem = ws / ".ai" / "memory"

            (mem / "decisions.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "items": [
                            {
                                "id": "DEC-101",
                                "track": "getting-started",
                                "status": "CONFIRMED",
                                "topic": "Optimasi biaya server nol rupiah",
                                "reason": "Menekan biaya operasional dengan stdlib murni.",
                                "evidence": ["benchmark lokal"],
                                "archive_ref": "S10",
                                "decided_at": "2026-12-20",
                                "tags": ["biaya", "arsitektur"],
                                "links": ["DEC-102"],
                            },
                            {
                                "id": "DEC-102",
                                "track": "getting-started",
                                "status": "CONFIRMED",
                                "topic": "Desain retrieval memori hibrida",
                                "reason": "Pakai BM25 dan graf untuk arsip panjang.",
                                "evidence": ["tests"],
                                "archive_ref": "S11",
                                "decided_at": "2026-12-21",
                                "tags": ["retrieval", "memori"],
                                "links": ["FCT-103"],
                            },
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            (mem / "facts.json").write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "items": [
                            {
                                "id": "FCT-103",
                                "claim": "Indeks statis mudah dibaca konektor mobile.",
                                "epistemic_status": "verified",
                                "source": "https://docs.github.com/en",
                                "verified_at": "2026-12-25",
                                "ttl_days": 90,
                                "tags": ["mobile", "indeks"],
                                "links": [],
                            }
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

            build_dashboard.sync_dashboard(ws, reference_date=date(2026, 12, 31))

            # 1. Bilingual synonym: English 'cost' finds Indonesian 'biaya' (DEC-101)
            res_syn = memory_search.query_workspace(ws, "cost", top_k=3, hops=0, reference_date=date(2026, 12, 31))
            hit_ids_syn = [h["id"] for h in res_syn["hits"]]
            self.assertIn("DEC-101", hit_ids_syn)

            # 2. Char 3-gram fuzzy fallback: typo 'retreival' finds 'retrieval' (DEC-102)
            res_fuz = memory_search.query_workspace(ws, "retreival", top_k=3, hops=0, reference_date=date(2026, 12, 31))
            hit_ids_fuz = [h["id"] for h in res_fuz["hits"]]
            self.assertIn("DEC-102", hit_ids_fuz)

            # 3. 1-hop vs 2-hop graph expansion from DEC-101 -> DEC-102 -> FCT-103
            res_1hop = memory_search.query_workspace(ws, "rupiah", top_k=1, hops=1, reference_date=date(2026, 12, 31))
            ctx_1_ids = [c["id"] for c in res_1hop["linked_context"]]
            self.assertIn("DEC-102", ctx_1_ids)
            self.assertNotIn("FCT-103", ctx_1_ids)

            res_2hop = memory_search.query_workspace(ws, "rupiah", top_k=1, hops=2, reference_date=date(2026, 12, 31))
            ctx_2_map = {c["id"]: c for c in res_2hop["linked_context"]}
            self.assertIn("DEC-102", ctx_2_map)
            self.assertEqual(ctx_2_map["DEC-102"]["hop"], 1)
            self.assertIn("FCT-103", ctx_2_map)
            self.assertEqual(ctx_2_map["FCT-103"]["hop"], 2)

    def test_evidence_audit_ssrf_guard_blocks_loopback_and_private_urls(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = _make_temp_workspace(Path(td))
            facts_path = ws / ".ai" / "memory" / "facts.json"
            facts_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "items": [
                            {
                                "id": "FCT-501",
                                "claim": "Localhost endpoint test",
                                "epistemic_status": "verified",
                                "source": "http://127.0.0.1:8080/internal",
                                "verified_at": "2026-12-30",
                                "ttl_days": 30,
                            },
                            {
                                "id": "FCT-502",
                                "claim": "Private RFC1918 endpoint test",
                                "epistemic_status": "verified",
                                "source": "http://10.0.0.1/metadata",
                                "verified_at": "2026-12-30",
                                "ttl_days": 30,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            rep = evidence_audit.audit_evidence(
                ws,
                reference_date=date(2026, 12, 31),
                verify_urls=True,
            )
            self.assertEqual(len(rep["url_checks"]), 2)
            for chk in rep["url_checks"]:
                self.assertEqual(chk["status"], "BLOCKED_NON_PUBLIC_HOST")
            self.assertEqual(rep["summary"]["urls_checked"], 2)
            self.assertEqual(rep["verdict"], "PERLU REVISI")

    def test_security_hygiene_audit_with_external_on_single_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / "clean.py"
            sample.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
            rep = security_hygiene_audit.audit_target(sample, with_external=True)
            self.assertEqual(rep["verdict"], "LOLOS")
            self.assertIn("external_tools", rep)
            self.assertIn("ruff", rep["external_tools"])
            self.assertIn("bandit", rep["external_tools"])

    def test_claim_citation_linter_general_prd_and_triage_modes(self) -> None:
        bad_doc = (
            "Di era digital yang serba cepat, produk revolusioner ini dijamin aman.\n"
            "Kecepatan naik 300% dan menghemat Rp50 juta per bulan.\n"
        )
        res_bad = claim_citation_linter.lint_markdown(bad_doc, mode="general", source_label="bad.md")
        self.assertEqual(res_bad["verdict"], "PERLU REVISI")
        rules_bad = {f["rule"] for f in res_bad["findings"]}
        self.assertIn("HYPE_REVOLUSIONER", rules_bad)
        self.assertIn("CLICHE_OPENER", rules_bad)
        self.assertIn("UNBACKED_QUANT_CLAIM", rules_bad)

        bad_prd = "# Goal\nBangun fitur X.\n"
        res_prd_bad = claim_citation_linter.lint_markdown(bad_prd, mode="prd", source_label="prd.md")
        self.assertEqual(res_prd_bad["verdict"], "PERLU REVISI")
        prd_rules = {f["rule"] for f in res_prd_bad["findings"]}
        self.assertIn("PRD_MISSING_OUT_OF_SCOPE", prd_rules)
        self.assertIn("PRD_MISSING_DONE_WHEN", prd_rules)

        good_prd = (
            "## Goal\nMempermudah simpan delta memori.\n"
            "## Done When\nLulus 100% unit test [VERIFIED].\n"
            "## Out of Scope\nServer cloud berbayar.\n"
            "## Edge Cases & Fallback\nJika offline, tampilkan JSON siap salin.\n"
        )
        res_prd_ok = claim_citation_linter.lint_markdown(good_prd, mode="prd", source_label="good_prd.md")
        self.assertEqual(res_prd_ok["verdict"], "LOLOS")

        bad_triage = "- P0: Tugas 1\n- P0: Tugas 2\n- P0: Tugas 3\n- P0: Tugas 4\n"
        res_triage_bad = claim_citation_linter.lint_markdown(bad_triage, mode="triage", source_label="triage.md")
        self.assertEqual(res_triage_bad["verdict"], "PERLU REVISI")
        self.assertEqual(res_triage_bad["p0_count"], 4)
        self.assertIn("TRIAGE_TOO_MANY_P0", {f["rule"] for f in res_triage_bad["findings"]})

        good_triage = "- P0: Review PR #12\n- P0: Uji mobile\n- P1: Rapikan catatan\n"
        res_triage_ok = claim_citation_linter.lint_markdown(good_triage, mode="triage", source_label="triage_ok.md")
        self.assertEqual(res_triage_ok["verdict"], "LOLOS")
        self.assertEqual(res_triage_ok["p0_count"], 2)

    def test_all_7_skills_have_l2_playbooks_and_l3_verifiers(self) -> None:
        reg = json.loads((ROOT / "registry" / "skills.json").read_text(encoding="utf-8"))
        skills = reg["skills"]
        self.assertEqual(len(skills), 7)
        for skill in skills:
            playbooks = skill.get("playbooks", [])
            self.assertGreaterEqual(len(playbooks), 1, f"Skill {skill['id']} missing L2 playbook")
            for pb in playbooks:
                self.assertTrue((ROOT / pb["file"]).is_file(), f"Missing playbook file: {pb['file']}")
                self.assertTrue((ROOT / pb["verifier"]).is_file(), f"Missing verifier: {pb['verifier']}")


if __name__ == "__main__":
    unittest.main()
