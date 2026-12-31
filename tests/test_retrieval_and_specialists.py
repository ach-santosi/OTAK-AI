"""Deterministic unit, negative, and 1,500-item scale tests for retrieval & 3-layer specialist skills."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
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
import evidence_audit  # noqa: E402
import memory_search  # noqa: E402
import merge_delta  # noqa: E402
import security_hygiene_audit  # noqa: E402
import unit_economics_calc  # noqa: E402
import validate_brain  # noqa: E402
import validate_workspace  # noqa: E402


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


class TestLargeScaleRetrievalAndSpecialists(unittest.TestCase):
    def _make_workspace(self, tmpdir: str) -> Path:
        ws = Path(tmpdir) / "user-repo"
        shutil.copytree(TEMPLATE_DIR, ws)
        return ws

    def test_tags_and_links_validation_blocks_invalid_and_indexes_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_workspace(tmp)

            bad_delta = {
                "schema_version": "1.0",
                "delta_id": "20261231-080000-antigravity-bad1",
                "source_platform": "antigravity",
                "track": "retrieval-test",
                "session_id": "S01",
                "created_at": "2026-12-31T08:00:00Z",
                "operations": [
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-010",
                            "epistemic_status": "verified",
                            "claim": "BM25 index runs without external database",
                            "source": "scripts/memory_search.py",
                            "verified_at": "2026-12-31",
                            "ttl_days": 90,
                            "tags": ["bm25", "BM25"],
                            "links": ["INVALID-99"],
                        },
                    }
                ],
            }
            errs = validate_workspace.validate_delta(bad_delta, "bad.json")
            self.assertTrue(any("duplicate tag" in e for e in errs), errs)
            self.assertTrue(any("invalid link id" in e for e in errs), errs)

            good_delta = {
                "schema_version": "1.0",
                "delta_id": "20261231-080100-antigravity-ok01",
                "source_platform": "antigravity",
                "track": "retrieval-test",
                "session_id": "S01",
                "created_at": "2026-12-31T08:01:00Z",
                "operations": [
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-010",
                            "epistemic_status": "verified",
                            "claim": "Okapi BM25 static index runs with zero API keys",
                            "source": "scripts/memory_search.py",
                            "verified_at": "2026-12-31",
                            "ttl_days": 180,
                            "tags": ["retrieval", "bm25", "pencarian-skala-besar"],
                            "links": ["DEC-010", "S01"],
                        },
                    },
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-010",
                            "status": "CONFIRMED",
                            "topic": "Gunakan hybrid static JSON index dan BM25 lokal",
                            "reason": "Kompatibel lintas platform mobile dan Antigravity dengan biaya nol",
                            "evidence": ["FCT-010", "stress test 1500 item"],
                            "tags": ["retrieval", "arsitektur", "zero-server"],
                            "links": ["FCT-010"],
                        },
                    },
                    {
                        "target": "archive",
                        "action": "append",
                        "payload": {
                            "title": "Kunci desain retrieval skala besar",
                            "summary": "Disepakati memakai indeks statis JSON dan query_memory.py (BM25 + 1-hop graph).",
                            "tags": ["retrieval", "bm25"],
                            "links": ["DEC-010", "FCT-010"],
                        },
                    },
                ],
            }
            _write_json(ws / ".ai" / "inbox" / "20261231-080100-antigravity-ok01.json", good_delta)
            ok, msgs = merge_delta.merge_inbox(ws, reference_date=date(2026, 12, 31))
            self.assertTrue(ok, msgs)
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])

            # Query via BM25 + 1-hop graph expansion
            res = memory_search.query_workspace(
                ws,
                query="pencarian-skala-besar zero-server",
                top_k=3,
                hops=1,
                include_content=True,
                reference_date=date(2026, 12, 31),
            )
            hit_ids = [h["id"] for h in res["hits"]]
            self.assertIn("DEC-010", hit_ids)
            self.assertIn("FCT-010", hit_ids)

            # Query specifically for DEC-010 with top_k=1 -> FCT-010 & archive session must appear in 1-hop linked_context
            res_hop = memory_search.query_workspace(
                ws,
                query="DEC-010",
                top_k=1,
                hops=1,
                include_content=True,
                reference_date=date(2026, 12, 31),
            )
            self.assertEqual(res_hop["hits"][0]["id"], "DEC-010")
            linked_ids = {x["id"] for x in res_hop["linked_context"]}
            self.assertIn("FCT-010", linked_ids)
            self.assertTrue(any(lid.startswith("SES-S01-") for lid in linked_ids), linked_ids)

    def test_archive_auto_sharding_append_only_preserves_all_history_and_queries_old_shards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_workspace(tmp)

            # Append 6 sessions with low max_archive_lines=16 to force multi-shard rotation
            for idx in range(1, 7):
                delta = {
                    "schema_version": "1.0",
                    "delta_id": f"20261231-090{idx}00-antigravity-sh{idx:02d}",
                    "source_platform": "antigravity",
                    "track": "archive-shard-test",
                    "session_id": f"S{idx:02d}",
                    "created_at": f"2026-12-{10 + idx:02d}T09:00:00Z",
                    "operations": [
                        {
                            "target": "archive",
                            "action": "append",
                            "payload": {
                                "title": f"Sesi migrasi shard unik ke-{idx} kodealpha{idx}",
                                "summary": f"Catatan panjang permanen sesi {idx} dengan penanda unik tokenunik{idx}.",
                                "open_items": [f"Item terbuka {idx}A", f"Item terbuka {idx}B"],
                                "next_step": f"Lanjut ke langkah {idx + 1}",
                                "tags": [f"shard-tag-{idx}", "append-only"],
                            },
                        }
                    ],
                }
                _write_json(ws / ".ai" / "inbox" / f"20261231-090{idx}00-antigravity-sh{idx:02d}.json", delta)
                ok, msgs = merge_delta.merge_inbox(
                    ws,
                    reference_date=date(2026, 12, 31),
                    max_archive_lines=16,
                )
                self.assertTrue(ok, msgs)

            sessions_dir = ws / ".ai" / "sessions"
            part_files = sorted(sessions_dir.glob("archive-part*.md"))
            self.assertGreaterEqual(len(part_files), 2, "Expected >= 2 frozen archive shards")

            archive_index = json.loads((ws / ".ai" / "memory" / "search" / "archive_index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(archive_index["sessions"]), 6, "All 6 sessions must be preserved across shards")

            # Verify oldest session (S01 in archive-part1.md) is still searchable with exact snippet extraction
            res = memory_search.query_workspace(
                ws,
                query="tokenunik1",
                top_k=3,
                include_content=True,
                reference_date=date(2026, 12, 31),
            )
            self.assertGreaterEqual(len(res["hits"]), 1)
            top = res["hits"][0]
            self.assertEqual(top["session_id"] if "session_id" in top else top["id"][:7], "SES-S01")
            self.assertIn("archive-part1.md", top["source_file"])
            self.assertIn("tokenunik1", top["content"])
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])

    def test_large_scale_1500_items_bm25_precision_and_latency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_workspace(tmp)

            facts_items = []
            for i in range(1, 1001):
                facts_items.append(
                    {
                        "id": f"FCT-{i:04d}",
                        "track": f"track-{i % 15:02d}",
                        "epistemic_status": "verified",
                        "claim": f"Benchmark operasional modul ke-{i} untuk layanan internal nomor {i}",
                        "source": f"https://docs.example.test/spec/{i}",
                        "verified_at": "2026-12-20",
                        "ttl_days": 180,
                        "tags": [f"domain-{i % 20}", "telemetry"],
                    }
                )
            # Inject a specific needle fact + quarantined hypothesis + linked decision
            facts_items.append(
                {
                    "id": "FCT-9999",
                    "track": "payments",
                    "epistemic_status": "verified",
                    "claim": "Biaya settlement QRIS dinamis terverifikasi 0.7 persen per transaksi",
                    "source": "https://bi.go.id/spec/qris-2026",
                    "verified_at": "2026-12-30",
                    "ttl_days": 90,
                    "tags": ["qris", "payment-gateway", "settlement-fee"],
                    "links": ["DEC-9999"],
                }
            )
            facts_items.append(
                {
                    "id": "HYP-9998",
                    "track": "payments",
                    "epistemic_status": "hypothesis",
                    "claim": "Dugaan rumor biaya QRIS akan turun menjadi 0 persen tahun depan",
                    "source": "user_opinion",
                    "tags": ["qris", "payment-gateway"],
                }
            )
            _write_json(ws / ".ai" / "memory" / "facts.json", {"schema_version": "1.0", "items": facts_items})

            decisions_items = []
            for i in range(1, 401):
                decisions_items.append(
                    {
                        "id": f"DEC-{i:04d}",
                        "track": f"track-{i % 15:02d}",
                        "status": "CONFIRMED",
                        "topic": f"Keputusan arsitektur subsistem nomor {i}",
                        "reason": f"Memenuhi target latensi dan keandalan modul {i}",
                        "evidence": [f"FCT-{i:04d}"],
                        "archive_ref": "S01",
                        "decided_at": "2026-12-15",
                        "tags": [f"subsys-{i % 10}"],
                    }
                )
            decisions_items.append(
                {
                    "id": "DEC-9999",
                    "track": "payments",
                    "status": "CONFIRMED",
                    "topic": "Gunakan QRIS dinamis sebagai kanal pembayaran utama UMKM",
                    "reason": "Fee settlement paling rendah dibanding kartu kredit",
                    "evidence": ["FCT-9999"],
                    "archive_ref": "S05",
                    "decided_at": "2026-12-30",
                    "tags": ["qris", "pricing", "payments"],
                    "links": ["FCT-9999"],
                }
            )
            _write_json(ws / ".ai" / "memory" / "decisions.json", {"schema_version": "1.0", "items": decisions_items})

            # Add 100 archive sessions
            archive_chunks = ["# Session Archive (Append-Only)\n"]
            for s in range(1, 101):
                archive_chunks.append(
                    f"\n## `[S{s:02d}]` 2026-12-01 — Ringkasan sesi operasional {s} (`track-{s % 10:02d}`)\n"
                    f"- **Delta ID:** `20261201-000000-antigravity-s{s:03d}` (`antigravity`)\n"
                    f"- **Ringkasan:** Diskusi rutin iterasi {s} mengenai performa layanan.\n"
                )
            (ws / ".ai" / "sessions" / "archive.md").write_text("".join(archive_chunks), encoding="utf-8")

            ok, msgs = build_dashboard.sync_dashboard(ws, check_only=False, reference_date=date(2026, 12, 31))
            self.assertTrue(ok, msgs)

            # Verify DASHBOARD.md stays <= 100 lines even with 1,500+ items
            dash_lines = (ws / "DASHBOARD.md").read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(dash_lines), 100)

            t0 = time.perf_counter()
            res = memory_search.query_workspace(
                ws,
                query="biaya settlement qris payment-gateway",
                top_k=5,
                hops=1,
                reference_date=date(2026, 12, 31),
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            self.assertGreaterEqual(res["total_indexed"], 1500)
            self.assertLess(elapsed_ms, 500.0, f"Query took too long: {elapsed_ms:.1f}ms")
            top_ids = [h["id"] for h in res["hits"][:3]]
            self.assertIn("FCT-9999", top_ids)
            self.assertIn("DEC-9999", top_ids)
            # Verified fact must outrank quarantined hypothesis on the same topic
            rank_map = {h["id"]: idx for idx, h in enumerate(res["hits"])}
            if "HYP-9998" in rank_map:
                self.assertLess(rank_map["FCT-9999"], rank_map["HYP-9998"])
                hyp_entry = res["hits"][rank_map["HYP-9998"]]
                self.assertTrue(hyp_entry["quarantined_hypothesis"])

    def test_validate_brain_catches_playbook_and_verifier_violations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_root = Path(tmp) / "OTAK-AI"
            shutil.copytree(ROOT, copy_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))

            # 1. Unregistered playbook file
            rogue = copy_root / "skills" / "systems-engineer" / "playbooks" / "rogue.md"
            rogue.write_text("# Rogue\n", encoding="utf-8")
            errs = validate_brain.validate_brain(copy_root)
            self.assertTrue(any("Unregistered playbook file" in e for e in errs), errs)
            rogue.unlink()

            # 2. Playbook exceeding 220 lines & missing section
            pb_path = copy_root / "skills" / "systems-engineer" / "playbooks" / "architecture-security-debug.md"
            pb_path.write_text(
                "# Bad\n> **Playbook ID:** `architecture-security-debug` | **Parent Skill:** `systems-engineer`\n"
                + ("line\n" * 225),
                encoding="utf-8",
            )
            errs2 = validate_brain.validate_brain(copy_root)
            self.assertTrue(any("limit: 220" in e for e in errs2), errs2)
            self.assertTrue(any("missing required section" in e for e in errs2), errs2)

            # 3. Missing L3 verifier script
            (copy_root / "scripts" / "verifiers" / "evidence_audit.py").unlink()
            errs3 = validate_brain.validate_brain(copy_root)
            self.assertTrue(any("missing L3 verifier script" in e for e in errs3), errs3)

    def test_l3_unit_economics_verifier_scenarios_and_kill_criteria(self) -> None:
        healthy = unit_economics_calc.evaluate_unit_economics(
            {
                "price": 100.0,
                "cogs": 15.0,
                "payment_fee_pct": 3.0,
                "cac": 120.0,
                "monthly_churn_pct": 4.0,
                "fixed_monthly_cost": 2000.0,
            }
        )
        self.assertEqual(healthy["verdict"], "PASS_CONSERVATIVE")
        self.assertEqual(len(healthy["sensitivity_grid"]), 9)
        self.assertEqual(healthy["scenarios"]["base"]["metrics"]["contribution_margin"], 82.0)

        broken = unit_economics_calc.evaluate_unit_economics(
            {
                "price": 50.0,
                "cogs": 52.0,
                "payment_fee_pct": 3.0,
                "cac": 200.0,
                "monthly_churn_pct": 12.0,
                "fixed_monthly_cost": 1000.0,
            }
        )
        self.assertEqual(broken["verdict"], "FAIL_UNIT_ECONOMICS")
        self.assertFalse(broken["scenarios"]["base"]["viable"])
        self.assertTrue(any("KILL_CRITERIA" in w for w in broken["scenarios"]["base"]["warnings"]))

    def test_l3_security_hygiene_audit_detects_real_hazards_and_passes_clean_repo(self) -> None:
        # Clean repo must pass
        clean = security_hygiene_audit.audit_target(ROOT)
        self.assertEqual(clean["verdict"], "LOLOS", clean["findings"])
        self.assertEqual(clean["counts"]["KRITIS"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            bad_dir = Path(tmp) / "bad_repo"
            (bad_dir / ".github" / "workflows").mkdir(parents=True)
            fake_aws = "AKIA" + "1234567890ABCDEF"
            (bad_dir / "app.py").write_text(
                "import os, subprocess, yaml\n"
                f"TOKEN = '{fake_aws}'\n"
                "eval('1+1')\n"
                "subprocess.run('ls', shell=True)\n"
                "yaml.load('a: 1')\n",
                encoding="utf-8",
            )
            (bad_dir / ".github" / "workflows" / "ci.yml").write_text(
                "on:\n  pull_request_target:\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n"
                "      - run: echo ${{ github.event.issue.body }}\n"
                "      - run: npx promptfoo@latest eval\n",
                encoding="utf-8",
            )
            report = security_hygiene_audit.audit_target(bad_dir)
            self.assertEqual(report["verdict"], "PERLU REVISI")
            rules = {f["rule"] for f in report["findings"]}
            self.assertTrue(
                {
                    "SECRET_AWS_ACCESS_KEY",
                    "PY_DYNAMIC_EXEC",
                    "PY_SUBPROCESS_SHELL_TRUE",
                    "PY_YAML_UNSAFE_LOAD",
                    "GHA_PULL_REQUEST_TARGET",
                    "GHA_SCRIPT_INJECTION",
                    "GHA_UNPINNED_LATEST",
                }.issubset(rules),
                rules,
            )

    def test_l3_evidence_audit_and_query_memory_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_workspace(tmp)
            _write_json(
                ws / ".ai" / "memory" / "facts.json",
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "FCT-001",
                            "track": "research",
                            "epistemic_status": "verified",
                            "claim": "Fakta kedaluwarsa perlu refresh",
                            "source": "https://example.org/spec",
                            "verified_at": "2026-01-01",
                            "ttl_days": 30,
                            "tags": ["research"],
                        },
                        {
                            "id": "FCT-002",
                            "track": "research",
                            "epistemic_status": "verified",
                            "claim": "Fakta dengan sumber rumor lemah",
                            "source": "katanya",
                            "verified_at": "2026-12-25",
                            "ttl_days": 30,
                        },
                    ],
                },
            )
            report = evidence_audit.audit_evidence(ws, reference_date=date(2026, 12, 31))
            self.assertEqual(report["verdict"], "PERLU REVISI")
            self.assertEqual(report["expired_ids"], ["FCT-001"])
            self.assertEqual(len(report["weak_sources"]), 1)
            self.assertEqual(report["weak_sources"][0]["id"], "FCT-002")

            # Also verify query_memory.py CLI returns valid JSON on clean template
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "query_memory.py"),
                    "--workspace",
                    str(TEMPLATE_DIR),
                    "--q",
                    "secret token",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            cli_out = json.loads(proc.stdout)
            self.assertGreaterEqual(len(cli_out["hits"]), 1)
            self.assertEqual(cli_out["hits"][0]["id"], "CON-001")

    def test_kritis01_session_path_traversal_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            secret_outside = base / "outside_secret.txt"
            secret_outside.write_text("TOP_SECRET_OUTSIDE_WORKSPACE\n", encoding="utf-8")
            ws = self._make_workspace(tmp)

            # Tamper catalog.json with both relative traversal and absolute path SESSION entries
            cat_path = ws / ".ai" / "memory" / "search" / "catalog.json"
            cat = json.loads(cat_path.read_text(encoding="utf-8"))
            cat["items"].extend(
                [
                    {
                        "id": "SES-S98-01",
                        "type": "SESSION",
                        "session_id": "S98",
                        "track": "evil",
                        "status": "archived",
                        "date": "2026-12-31",
                        "title": "Traversal probe relative",
                        "tags": ["traversalprobe"],
                        "links": [],
                        "source_file": "../outside_secret.txt",
                        "line_start": 1,
                        "line_end": 1,
                    },
                    {
                        "id": "SES-S99-01",
                        "type": "SESSION",
                        "session_id": "S99",
                        "track": "evil",
                        "status": "archived",
                        "date": "2026-12-31",
                        "title": "Traversal probe absolute",
                        "tags": ["traversalprobe"],
                        "links": [],
                        "source_file": str(secret_outside.resolve()),
                        "line_start": 1,
                        "line_end": 1,
                    },
                ]
            )
            _write_json(cat_path, cat)

            inv_path = ws / ".ai" / "memory" / "search" / "inverted_index.json"
            inv = json.loads(inv_path.read_text(encoding="utf-8"))
            inv["postings"]["traversalprobe"] = {"SES-S98-01": 4, "SES-S99-01": 4}
            inv["df"]["traversalprobe"] = 2
            inv["doc_lengths"]["SES-S98-01"] = 4
            inv["doc_lengths"]["SES-S99-01"] = 4
            _write_json(inv_path, inv)

            res = memory_search.query_workspace(ws, query="traversalprobe", top_k=5, include_content=True)
            self.assertEqual(len(res["hits"]), 2)
            for hit in res["hits"]:
                self.assertEqual(hit["content"], "", f"Leaked outside file content: {hit}")

    def test_kritis02_security_audit_single_workflow_env_safe_and_ast_aliasing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sec_repo"
            wf_dir = repo / ".github" / "workflows"
            wf_dir.mkdir(parents=True)

            # Single-file workflow with inline pull_request_target and github.head_ref inside run:
            evil_wf = wf_dir / "evil.yml"
            evil_wf.write_text(
                "on: [push, pull_request_target]\n"
                "jobs:\n"
                "  j:\n"
                "    runs-on: ubuntu-latest\n"
                "    steps:\n"
                "      - run: |\n"
                "          echo ${{ github.head_ref }}\n",
                encoding="utf-8",
            )
            rep_single = security_hygiene_audit.audit_target(evil_wf)
            rules_single = {f["rule"] for f in rep_single["findings"]}
            self.assertEqual(rep_single["verdict"], "PERLU REVISI")
            self.assertIn("GHA_PULL_REQUEST_TARGET", rules_single)
            self.assertIn("GHA_SCRIPT_INJECTION", rules_single)

            scalar_wf = wf_dir / "scalar.yml"
            scalar_wf.write_text("on: pull_request_target\njobs: {}\n", encoding="utf-8")
            rep_scalar = security_hygiene_audit.audit_target(scalar_wf)
            self.assertEqual(rep_scalar["verdict"], "PERLU REVISI")
            self.assertIn("GHA_PULL_REQUEST_TARGET", {f["rule"] for f in rep_scalar["findings"]})

            # Safe env: binding must NOT trigger false positive GHA_SCRIPT_INJECTION
            safe_wf = wf_dir / "safe.yml"
            safe_wf.write_text(
                "on: [pull_request]\n"
                "jobs:\n"
                "  j:\n"
                "    runs-on: ubuntu-latest\n"
                "    steps:\n"
                "      - env:\n"
                "          PR_TITLE: ${{ github.event.pull_request.title }}\n"
                "        run: echo \"$PR_TITLE\"\n",
                encoding="utf-8",
            )
            rep_safe = security_hygiene_audit.audit_target(safe_wf)
            self.assertEqual(rep_safe["verdict"], "LOLOS", rep_safe["findings"])
            self.assertEqual(rep_safe["counts"]["KRITIS"], 0)

            # Aliased / direct Python imports must be caught by AST scanner
            alias_py = repo / "aliased.py"
            alias_py.write_text(
                "from subprocess import run as srun\n"
                "from os import system\n"
                "from yaml import unsafe_load\n"
                "from pickle import loads as ploads\n"
                "srun('id', shell=True)\n"
                "system('whoami')\n"
                "unsafe_load('a: 1')\n"
                "ploads(b'x')\n",
                encoding="utf-8",
            )
            rep_alias = security_hygiene_audit.audit_target(alias_py)
            rules_alias = {f["rule"] for f in rep_alias["findings"]}
            self.assertTrue(
                {"PY_SUBPROCESS_SHELL_TRUE", "PY_SHELL_EXEC", "PY_YAML_UNSAFE_LOAD", "PY_UNSAFE_PICKLE"}.issubset(
                    rules_alias
                ),
                rules_alias,
            )

    def test_sedang01_02_03_04_05_and_ringan01_02_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_workspace(tmp)

            # SEDANG-05: delta enum enforcement & tag maxLength=40 + backtick/newline rejection
            bad_enum_delta = {
                "schema_version": "1.0",
                "delta_id": "20261231-100000-antigravity-en01",
                "source_platform": "antigravity",
                "track": "t1",
                "session_id": "S01",
                "created_at": "2026-12-31T10:00:00Z",
                "operations": [
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-050",
                            "status": "SUPERSEDED",
                            "topic": "Bad direct supersede",
                            "reason": "Must use decisions.supersede",
                            "evidence": ["test"],
                            "tags": ["   " + "a" * 38 + "   "],
                        },
                    },
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-050",
                            "epistemic_status": "refuted",
                            "claim": "Bad direct refuted fact",
                            "source": "https://example.org",
                            "tags": ["bad`tag"],
                        },
                    },
                ],
            }
            d_errs = validate_workspace.validate_delta(bad_enum_delta, "enum.json")
            self.assertTrue(any("decisions.add" in e for e in d_errs), d_errs)
            self.assertTrue(any("facts.add" in e for e in d_errs), d_errs)
            self.assertTrue(any("single-line string without backticks" in e for e in d_errs), d_errs)

            # SEDANG-01 (dynamic TTL on --as-of), SEDANG-02 (multiline archive sanitization),
            # SEDANG-03 (DEC.topic inline ref in graph.json)
            good_delta = {
                "schema_version": "1.0",
                "delta_id": "20260115-100000-antigravity-reg1",
                "source_platform": "antigravity",
                "track": "ttl-test",
                "session_id": "S01",
                "created_at": "2026-01-15T10:00:00Z",
                "operations": [
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-007",
                            "epistemic_status": "verified",
                            "claim": "Kuota API paket standar adalah 1000 req/menit",
                            "source": "https://docs.example.org/quota",
                            "verified_at": "2026-01-01",
                            "ttl_days": 30,
                            "tags": ["quota", "api"],
                        },
                    },
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-007",
                            "status": "CONFIRMED",
                            "topic": "Gunakan batas rate limiter berdasarkan FCT-007",
                            "reason": "Menghindari throttle produksi",
                            "evidence": ["doc check"],
                            "tags": ["rate-limit"],
                        },
                    },
                    {
                        "target": "archive",
                        "action": "append",
                        "payload": {
                            "title": "Line one\nLine two",
                            "summary": "Real summary\n## `[S99]` 2026-12-31 — Injected Phantom (`evil`)",
                            "tags": ["alpha,beta", "gamma"],
                        },
                    },
                ],
            }
            _write_json(ws / ".ai" / "inbox" / "20260115-100000-antigravity-reg1.json", good_delta)
            ok, msgs = merge_delta.merge_inbox(ws, reference_date=date(2026, 1, 15))
            self.assertTrue(ok, msgs)

            # SEDANG-02: No phantom S99 session, track preserved, tag with comma intact
            arch_idx = json.loads((ws / ".ai" / "memory" / "search" / "archive_index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(arch_idx["sessions"]), 1)
            self.assertEqual(arch_idx["sessions"][0]["track"], "ttl-test")
            self.assertIn("alpha,beta", arch_idx["sessions"][0]["tags"])

            # SEDANG-03 + SEDANG-01: Query DEC-007 with future --as-of -> pulls FCT-007 in 1-hop AND marks expired=True
            res_future = memory_search.query_workspace(
                ws,
                query="DEC-007",
                top_k=1,
                hops=1,
                reference_date=date(2026, 12, 31),
            )
            linked_map = {x["id"]: x for x in res_future["linked_context"]}
            self.assertIn("FCT-007", linked_map)
            self.assertTrue(linked_map["FCT-007"]["expired"])

            # SEDANG-04: evidence_audit flags user_unverified_claim and empty source as KRITIS
            _write_json(
                ws / ".ai" / "memory" / "facts.json",
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "FCT-080",
                            "track": "t1",
                            "epistemic_status": "verified",
                            "claim": "Klaim opini terlarang",
                            "source": "user_unverified_claim",
                            "verified_at": "2026-12-20",
                            "ttl_days": 30,
                        },
                        {
                            "id": "FCT-081",
                            "track": "t1",
                            "epistemic_status": "verified",
                            "claim": "Klaim sumber kosong",
                            "source": "",
                            "verified_at": "2026-12-20",
                            "ttl_days": 30,
                        },
                    ],
                },
            )
            ev_rep = evidence_audit.audit_evidence(ws, reference_date=date(2026, 12, 31), warn_days=7)
            self.assertEqual(ev_rep["verdict"], "PERLU REVISI")
            self.assertEqual(ev_rep["counts"]["KRITIS"], 2)
            self.assertEqual(ev_rep["warn_days"], 7)

            # RINGAN-02: unit_economics_calc rejects NaN and keeps optimistic churn < base churn
            with self.assertRaises(ValueError):
                unit_economics_calc.evaluate_unit_economics({"price": float("nan")})
            low_churn = unit_economics_calc.evaluate_unit_economics(
                {"price": 100.0, "cogs": 10.0, "cac": 50.0, "monthly_churn_pct": 0.05}
            )
            self.assertLess(
                low_churn["scenarios"]["optimistic"]["inputs"]["monthly_churn_pct"],
                low_churn["scenarios"]["base"]["inputs"]["monthly_churn_pct"],
            )

    def test_chatgpt_audit_k01_s01_s02_s03_s04_r01_r02_and_wal_allowlist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / "outside_secret.md"
            outside.write_text("## `[S77]` 2026-12-31 — Leaked Secret (`evil`)\n- **Ringkasan:** TOP_SECRET\n", encoding="utf-8")

            # K-01a: Symlink archive shard inside .ai/sessions pointing outside workspace must raise ValueError
            ws = self._make_workspace(tmp)
            bad_shard = ws / ".ai" / "sessions" / "archive-part1.md"
            bad_shard.symlink_to(outside)
            with self.assertRaises(ValueError):
                memory_search.parse_archive_shards(ws)
            bad_shard.unlink()

            # K-01b: Symlinked .ai/sessions directory pointing outside workspace must fail both index & _load_item_content
            outside_dir = base / "outside_sessions"
            outside_dir.mkdir()
            (outside_dir / "archive.md").write_text("SECRET_FROM_SYMLINK_DIR\n", encoding="utf-8")
            ws_dir_sym = Path(tmp) / "ws-dir-sym"
            shutil.copytree(TEMPLATE_DIR, ws_dir_sym)
            shutil.rmtree(ws_dir_sym / ".ai" / "sessions")
            (ws_dir_sym / ".ai" / "sessions").symlink_to(outside_dir)
            with self.assertRaises(ValueError):
                memory_search.parse_archive_shards(ws_dir_sym)
            leaked = memory_search._load_item_content(
                ws_dir_sym,
                {"type": "SESSION", "id": "SES-S01-01", "source_file": ".ai/sessions/archive.md", "line_start": 1, "line_end": 1},
                {},
            )
            self.assertEqual(leaked, "")

            # R-02: Duplicate archive shard number (archive-part1.md & archive-part01.md) must raise ValueError
            (ws / ".ai" / "sessions" / "archive-part1.md").write_text("# Part 1\n", encoding="utf-8")
            (ws / ".ai" / "sessions" / "archive-part01.md").write_text("# Part 01\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                memory_search.parse_archive_shards(ws)
            (ws / ".ai" / "sessions" / "archive-part1.md").unlink()
            (ws / ".ai" / "sessions" / "archive-part01.md").unlink()

            # S-02: Graph excludes orphan nodes & reports dangling_refs explicitly
            artifacts = memory_search.build_search_artifacts(
                workspace=ws,
                constraints=[],
                decisions=[
                    {
                        "id": "DEC-001",
                        "track": "t1",
                        "status": "CONFIRMED",
                        "topic": "Keputusan terkait DEC-999 yang belum ada",
                        "reason": "Menguji deteksi dangling graph ref",
                        "evidence": ["test"],
                        "archive_ref": "S01",
                        "decided_at": "2026-12-31",
                        "links": ["DEC-999"],
                    }
                ],
                facts=[],
                reference_date=date(2026, 12, 31),
            )
            graph = artifacts["graph.json"]
            self.assertEqual(graph["node_count"], 0)
            self.assertGreaterEqual(graph["dangling_count"], 1)
            self.assertTrue(any(r["target"] == "DEC-999" for r in graph["dangling_refs"]), graph["dangling_refs"])

            # S-03: Chained assignment aliases in Python AST are detected
            py_chain = base / "chained_alias.py"
            py_chain.write_text(
                "import os, subprocess\n"
                "d1 = eval\n"
                "d2 = d1\n"
                "d2('1+1')\n"
                "runner = subprocess.run\n"
                "runner('ls', shell=True)\n"
                "mod = os\n"
                "mod.system('whoami')\n",
                encoding="utf-8",
            )
            sec_rep = security_hygiene_audit.audit_target(py_chain)
            sec_rules = {f["rule"] for f in sec_rep["findings"]}
            self.assertTrue(
                {"PY_DYNAMIC_EXEC", "PY_SUBPROCESS_SHELL_TRUE", "PY_SHELL_EXEC"}.issubset(sec_rules),
                sec_rules,
            )

            # S-04 & R-01: Evidence audit heuristic source classification & inclusive TTL boundary
            _write_json(
                ws / ".ai" / "memory" / "facts.json",
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "FCT-090",
                            "track": "t1",
                            "epistemic_status": "verified",
                            "claim": "Fakta tepat di batas hari TTL inklusif",
                            "source": "https://docs.example.org/spec",
                            "verified_at": "2026-12-01",
                            "ttl_days": 30,
                            "tags": ["ttl"],
                        },
                        {
                            "id": "FCT-091",
                            "track": "t1",
                            "epistemic_status": "verified",
                            "claim": "Fakta dengan URL rusak tanpa host",
                            "source": "https://",
                            "verified_at": "2026-12-01",
                            "ttl_days": 30,
                            "tags": ["url"],
                        },
                    ],
                },
            )
            # On exact expiry date (2026-12-01 + 30d = 2026-12-31): NOT expired (inclusive)
            ev_on = evidence_audit.audit_evidence(ws, reference_date=date(2026, 12, 31))
            self.assertEqual(ev_on["expired_ids"], [])
            self.assertEqual(ev_on["source_classifications"]["FCT-090"], "URL_FORMAT_ONLY")
            self.assertEqual(ev_on["source_classifications"]["FCT-091"], "UNCLASSIFIED")
            # Next day (2027-01-01): expired
            ev_after = evidence_audit.audit_evidence(ws, reference_date=date(2027, 1, 1))
            self.assertEqual(ev_after["expired_ids"], ["FCT-090", "FCT-091"])

            # S-01: brain-eval.yml does not auto-trigger on tag pushes
            eval_wf = (ROOT / ".github" / "workflows" / "brain-eval.yml").read_text(encoding="utf-8")
            self.assertNotIn("tags:", eval_wf)

            # WAL target allowlist blocks writes outside permitted memory/session/track paths
            bad_journal = ws / ".ai" / "inbox" / ".merge-txn.json"
            _write_json(
                bad_journal,
                {
                    "schema_version": "1.0",
                    "status": "COMMITTING",
                    "delta_ids": ["x"],
                    "writes": {".github/workflows/pwn.yml": "evil"},
                    "moves": [],
                    "unlinks": [],
                },
            )
            with self.assertRaises(ValueError):
                merge_delta._apply_commit_journal(ws, bad_journal)
            bad_journal.unlink()

    def test_s05_wal_traversal_moves_unlinks_allowlist_and_r03_deep_ast_chain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_workspace(tmp)
            orig_dashboard = (ws / "DASHBOARD.md").read_text(encoding="utf-8")
            journal = ws / ".ai" / "inbox" / ".merge-txn.json"

            # S-05a: Prefix traversal bypasses (tracks/../.github/workflows/evil.yml, backslash, dot segments)
            disallowed_writes = [
                "tracks/../.github/workflows/evil.yml",
                ".ai/memory/../../.github/workflows/evil.yml",
                "tracks\\..\\.github\\workflows\\evil.yml",
                "./DASHBOARD.md",
                ".ai/config.json",
            ]
            for bad_target in disallowed_writes:
                _write_json(
                    journal,
                    {
                        "schema_version": "1.0",
                        "status": "COMMITTING",
                        "delta_ids": ["x"],
                        "writes": {bad_target: "pwned"},
                        "moves": [],
                        "unlinks": [],
                    },
                )
                with self.assertRaises(ValueError, msg=f"Expected ValueError for write target {bad_target}"):
                    merge_delta._apply_commit_journal(ws, journal)
                self.assertFalse((ws / ".github" / "workflows" / "evil.yml").exists())

            # S-05b: moves src outside .ai/inbox/*.json or dest outside .ai/inbox/processed/*.json must fail
            bad_moves = [
                {"src": "DASHBOARD.md", "dest": ".ai/inbox/processed/d1.json"},
                {"src": ".ai/inbox/../config.json", "dest": ".ai/inbox/processed/d1.json"},
                {"src": ".ai/inbox/.merge-txn.json", "dest": ".ai/inbox/processed/d1.json"},
                {"src": ".ai/inbox/ok.json", "dest": ".ai/inbox/processed/../evil.json"},
                {"src": ".ai/inbox/ok.json", "dest": ".ai/memory/facts.json"},
            ]
            for bm in bad_moves:
                _write_json(
                    journal,
                    {
                        "schema_version": "1.0",
                        "status": "COMMITTING",
                        "delta_ids": ["x"],
                        "writes": {"DASHBOARD.md": "# Should NOT be written due to up-front fail-fast\n"},
                        "moves": [bm],
                        "unlinks": [],
                    },
                )
                with self.assertRaises(ValueError, msg=f"Expected ValueError for move {bm}"):
                    merge_delta._apply_commit_journal(ws, journal)
                # Verify fail-fast: DASHBOARD.md remained untouched
                self.assertEqual((ws / "DASHBOARD.md").read_text(encoding="utf-8"), orig_dashboard)

            # S-05c: unlinks outside .ai/inbox/*.json (including hidden files / traversal) must fail up-front
            bad_unlinks = [
                "DASHBOARD.md",
                ".ai/inbox/../memory/constraints.json",
                ".ai/inbox/.gitkeep",
                ".ai/inbox/.merge-txn.json",
                ".ai/inbox/processed/old.json",
            ]
            for bu in bad_unlinks:
                _write_json(
                    journal,
                    {
                        "schema_version": "1.0",
                        "status": "COMMITTING",
                        "delta_ids": ["x"],
                        "writes": {"DASHBOARD.md": "# Should NOT be written\n"},
                        "moves": [],
                        "unlinks": [bu],
                    },
                )
                with self.assertRaises(ValueError, msg=f"Expected ValueError for unlink {bu}"):
                    merge_delta._apply_commit_journal(ws, journal)
                self.assertEqual((ws / "DASHBOARD.md").read_text(encoding="utf-8"), orig_dashboard)
            journal.unlink(missing_ok=True)

            # R-03: Deep 7-hop chained AST alias (exceeding old 4-iteration cap) + circular alias terminates safely
            deep_py = Path(tmp) / "deep_chain.py"
            deep_py.write_text(
                "x = y\n"
                "y = x\n"
                "a7 = a6\n"
                "a6 = a5\n"
                "a5 = a4\n"
                "a4 = a3\n"
                "a3 = a2\n"
                "a2 = a1\n"
                "a1 = eval\n"
                "a7('1+1')\n",
                encoding="utf-8",
            )
            rep = security_hygiene_audit.audit_target(deep_py)
            self.assertEqual(rep["verdict"], "PERLU REVISI")
            self.assertIn("PY_DYNAMIC_EXEC", {f["rule"] for f in rep["findings"]})

    def test_s05_parent_symlink_redirection_in_workspace_blocked_for_writes_moves_unlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_workspace(tmp)
            orig_dashboard = (ws / "DASHBOARD.md").read_text(encoding="utf-8")

            # Redirect .ai to another directory INSIDE the workspace (in-workspace parent symlink attack)
            redirected = ws / "redirected_ai"
            (redirected / "memory").mkdir(parents=True)
            (redirected / "inbox" / "processed").mkdir(parents=True)
            (redirected / "inbox" / "d1.json").write_text("{\"keep\": true}\n", encoding="utf-8")
            (redirected / "inbox" / "dup.json").write_text("{\"keep\": true}\n", encoding="utf-8")

            shutil.rmtree(ws / ".ai")
            (ws / ".ai").symlink_to(redirected)

            journal = Path(tmp) / "external-journal.json"

            # 1. writes through symlinked parent .ai -> must fail up-front and write nothing
            _write_json(
                journal,
                {
                    "schema_version": "1.0",
                    "status": "COMMITTING",
                    "delta_ids": ["d1"],
                    "writes": {
                        "DASHBOARD.md": "# Should NOT be modified\n",
                        ".ai/memory/facts.json": "{\"pwned\": true}\n",
                    },
                    "moves": [],
                    "unlinks": [],
                },
            )
            with self.assertRaises(ValueError):
                merge_delta._apply_commit_journal(ws, journal)
            self.assertFalse((redirected / "memory" / "facts.json").exists())
            self.assertEqual((ws / "DASHBOARD.md").read_text(encoding="utf-8"), orig_dashboard)

            # 2. moves through symlinked parent .ai -> must fail up-front and move nothing
            _write_json(
                journal,
                {
                    "schema_version": "1.0",
                    "status": "COMMITTING",
                    "delta_ids": ["d1"],
                    "writes": {"DASHBOARD.md": "# Should NOT be modified\n"},
                    "moves": [{"src": ".ai/inbox/d1.json", "dest": ".ai/inbox/processed/d1.json"}],
                    "unlinks": [],
                },
            )
            with self.assertRaises(ValueError):
                merge_delta._apply_commit_journal(ws, journal)
            self.assertTrue((redirected / "inbox" / "d1.json").is_file())
            self.assertFalse((redirected / "inbox" / "processed" / "d1.json").exists())
            self.assertEqual((ws / "DASHBOARD.md").read_text(encoding="utf-8"), orig_dashboard)

            # 3. unlinks through symlinked parent .ai -> must fail up-front and unlink nothing
            _write_json(
                journal,
                {
                    "schema_version": "1.0",
                    "status": "COMMITTING",
                    "delta_ids": ["d1"],
                    "writes": {"DASHBOARD.md": "# Should NOT be modified\n"},
                    "moves": [],
                    "unlinks": [".ai/inbox/dup.json"],
                },
            )
            with self.assertRaises(ValueError):
                merge_delta._apply_commit_journal(ws, journal)
            self.assertTrue((redirected / "inbox" / "dup.json").is_file())
            self.assertEqual((ws / "DASHBOARD.md").read_text(encoding="utf-8"), orig_dashboard)

            # 4. symlinked tracks parent inside workspace -> must fail up-front
            ws2 = Path(tmp) / "ws-tracks-sym"
            shutil.copytree(TEMPLATE_DIR, ws2)
            evil_tracks_target = ws2 / ".github" / "workflows"
            shutil.rmtree(ws2 / "tracks")
            (ws2 / "tracks").symlink_to(evil_tracks_target)
            _write_json(
                journal,
                {
                    "schema_version": "1.0",
                    "status": "COMMITTING",
                    "delta_ids": ["d2"],
                    "writes": {"tracks/evil.yml": "pwned"},
                    "moves": [],
                    "unlinks": [],
                },
            )
            with self.assertRaises(ValueError):
                merge_delta._apply_commit_journal(ws2, journal)
            self.assertFalse((evil_tracks_target / "evil.yml").exists())


if __name__ == "__main__":
    unittest.main()
