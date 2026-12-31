import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT / "templates" / "user-workspace"
sys.path.insert(0, str(ROOT / "scripts"))

import build_dashboard  # noqa: E402
import merge_delta  # noqa: E402
import sync_template  # noqa: E402
import validate_workspace  # noqa: E402


def _write_delta(workspace: Path, delta_id: str, operations: list[dict], track: str = "getting-started") -> Path:
    inbox_path = workspace / ".ai" / "inbox" / f"{delta_id}.json"
    payload = {
        "schema_version": "1.0",
        "delta_id": delta_id,
        "source_platform": "claude",
        "track": track,
        "session_id": "S02",
        "created_at": "2026-12-31",
        "operations": operations,
    }
    inbox_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return inbox_path


class TestWorkspacePipeline(unittest.TestCase):
    def _make_temp_workspace(self, tmp: str) -> Path:
        ws = Path(tmp) / "repo-proyek"
        shutil.copytree(TEMPLATE_DIR, ws)
        return ws

    def test_shipped_template_passes_full_validation(self) -> None:
        errors = validate_workspace.validate_workspace(TEMPLATE_DIR, check_dashboard=True)
        self.assertEqual(errors, [], f"Template validation failed: {errors}")

    def test_merge_delta_all_memory_types_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            delta_id = "20261231-120000-claude-ab12"
            ops = [
                {
                    "target": "constraints",
                    "action": "add",
                    "payload": {
                        "id": "CON-002",
                        "scope": "global",
                        "rule": "Semua keputusan Tier 3 wajib melewati Pull Request.",
                    },
                },
                {
                    "target": "decisions",
                    "action": "add",
                    "payload": {
                        "id": "DEC-001",
                        "status": "CONFIRMED",
                        "topic": "Gunakan Delta-Only Writes",
                        "reason": "Mencegah context collapse saat update memori lintas sesi",
                        "evidence": ["arXiv:2510.04618"],
                    },
                },
                {
                    "target": "decisions",
                    "action": "add",
                    "payload": {
                        "id": "DEC-002",
                        "status": "REJECTED",
                        "topic": "Self-critique 2-pass tanpa sinyal eksternal",
                        "reason": "Self-Correction Blind Spot 64.5%",
                        "evidence": ["arXiv:2606.05976"],
                        "reopen_condition": "Hanya jika ada evaluasi berbasis tool/kode atau sesi fresh-context",
                    },
                },
                {
                    "target": "facts",
                    "action": "add",
                    "payload": {
                        "id": "FCT-001",
                        "epistemic_status": "verified",
                        "claim": "Batas AGENTS.md di Antigravity adalah 24 KB.",
                        "source": "Antigravity Docs 2026",
                        "verified_at": "2026-12-31",
                        "ttl_days": 90,
                    },
                },
                {
                    "target": "facts",
                    "action": "add",
                    "payload": {
                        "id": "HYP-001",
                        "epistemic_status": "hypothesis",
                        "claim": "Pengguna mungkin lebih suka mode ringkas di mobile.",
                        "source": "user_opinion",
                        "needs_verification": True,
                    },
                },
                {
                    "target": "track_state",
                    "action": "update_track",
                    "payload": {
                        "slug": "riset-mcp",
                        "title": "Riset Konektor MCP Mobile",
                        "stage": "ACTIVE",
                        "goal": "Membandingkan latensi dan akses baca-tulis konektor GitHub.",
                        "done_when": "Tabel benchmark terverifikasi tersedia di notes.md.",
                        "out_of_scope": ["Membangun server MCP kustom"],
                        "active_skills": ["research-analyst", "systems-engineer"],
                        "next_step": "Uji tulis delta dari aplikasi mobile.",
                    },
                },
                {
                    "target": "archive",
                    "action": "append",
                    "payload": {
                        "title": "Riset Awal MCP",
                        "summary": "Menambahkan constraint CON-002 dan keputusan awal DEC-001/DEC-002.",
                        "open_items": ["Uji konektor ChatGPT mobile"],
                        "next_step": "Jalankan pengujian end-to-end",
                    },
                },
                {
                    "target": "lessons",
                    "action": "append",
                    "payload": {
                        "rule": "Selalu sertakan bukti file/command sebelum menyatakan lulus.",
                        "context": "Tier 2 verification",
                    },
                },
            ]
            _write_delta(ws, delta_id, ops, track="riset-mcp")

            ok, msgs = merge_delta.merge_inbox(ws)
            self.assertTrue(ok, msgs)

            # Inbox should be empty; processed should contain the merged delta
            self.assertEqual(list((ws / ".ai" / "inbox").glob("*.json")), [])
            self.assertTrue((ws / ".ai" / "inbox" / "processed" / f"{delta_id}.json").is_file())

            # New track notes.md stub created & workspace passes full validation
            self.assertTrue((ws / "tracks" / "riset-mcp" / "notes.md").is_file())
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])

            # Verbatim constraint & REJECTED decision appear on DASHBOARD.md
            dash = (ws / "DASHBOARD.md").read_text(encoding="utf-8")
            self.assertIn("CON-002", dash)
            self.assertIn("Semua keputusan Tier 3 wajib melewati Pull Request.", dash)
            self.assertIn("DEC-002", dash)

            # Append-only archive and lessons preserved original headers and appended new content
            archive_text = (ws / ".ai" / "sessions" / "archive.md").read_text(encoding="utf-8")
            self.assertIn("<!-- APPEND-ONLY LOG BELOW -->", archive_text)
            self.assertIn("Riset Awal MCP", archive_text)
            lessons_text = (ws / "LESSONS.md").read_text(encoding="utf-8")
            self.assertIn("<!-- ENTRIES APPENDED BELOW BY merge_delta.py -->", lessons_text)
            self.assertIn("Selalu sertakan bukti file/command", lessons_text)

            # Re-submitting identical delta_id is idempotent (skipped cleanly)
            _write_delta(ws, delta_id, ops, track="riset-mcp")
            ok_dup, msgs_dup = merge_delta.merge_inbox(ws)
            self.assertTrue(ok_dup, msgs_dup)
            self.assertTrue(any("identical duplicate skipped" in m for m in msgs_dup), msgs_dup)

    def test_anti_mist_blocks_opinion_as_verified_fact_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            _write_delta(
                ws,
                "20261231-120100-chatgpt-cd34",
                [
                    {
                        "target": "constraints",
                        "action": "add",
                        "payload": {"id": "CON-002", "scope": "global", "rule": "Aturan valid yang tidak boleh ikut tertulis jika batch gagal."},
                    },
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-099",
                            "epistemic_status": "verified",
                            "claim": "API ini pasti gratis selamanya.",
                            "source": "user_opinion",
                            "verified_at": "2026-12-31",
                            "ttl_days": 30,
                        },
                    },
                ],
            )
            ok, errs = merge_delta.merge_inbox(ws)
            self.assertFalse(ok)
            self.assertTrue(any("Anti-MIST" in e for e in errs), errs)

            # Atomicity check: CON-002 was NOT written because the batch failed
            cons = json.loads((ws / ".ai" / "memory" / "constraints.json").read_text(encoding="utf-8"))
            self.assertEqual([c["id"] for c in cons["items"]], ["CON-001"])

    def test_rejected_decision_without_reopen_condition_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            _write_delta(
                ws,
                "20261231-120200-claude-ef56",
                [
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-010",
                            "status": "REJECTED",
                            "topic": "Tanpa syarat buka ulang",
                            "reason": "Alasan cukup panjang",
                            "evidence": ["bukti nyata"],
                        },
                    }
                ],
            )
            ok, errs = merge_delta.merge_inbox(ws)
            self.assertFalse(ok)
            self.assertTrue(any("reopen_condition" in e for e in errs), errs)

    def test_loop_breaker_2_of_2_and_reset_attempts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)

            # Attempt 1 fails -> stays ACTIVE
            _write_delta(
                ws,
                "20261231-120300-antigravity-aa11",
                [
                    {
                        "target": "track_state",
                        "action": "record_attempt",
                        "payload": {
                            "problem_id": "PROB-01",
                            "hypothesis_hash": "hash_attempt_1",
                            "summary": "Coba ubah timeout workflow ke 30s",
                            "outcome": "failed",
                            "reason": "Masih race condition saat push ganda",
                        },
                    }
                ],
            )
            ok1, msgs1 = merge_delta.merge_inbox(ws)
            self.assertTrue(ok1, msgs1)
            state1 = json.loads((ws / "tracks" / "getting-started" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state1["stage"], "ACTIVE")

            # Attempt 2 fails -> auto-escalates to ESCALATION_REQUIRED
            _write_delta(
                ws,
                "20261231-120400-antigravity-bb22",
                [
                    {
                        "target": "track_state",
                        "action": "record_attempt",
                        "payload": {
                            "problem_id": "PROB-01",
                            "hypothesis_hash": "hash_attempt_2",
                            "summary": "Coba sleep 5 detik sebelum commit",
                            "outcome": "failed",
                            "reason": "Tetap konflik ketika dua device kirim serentak",
                        },
                    }
                ],
            )
            ok2, msgs2 = merge_delta.merge_inbox(ws)
            self.assertTrue(ok2, msgs2)
            state2 = json.loads((ws / "tracks" / "getting-started" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state2["stage"], "ESCALATION_REQUIRED")

            # Attempt 3 is blocked by Loop Breaker until reset_attempts
            _write_delta(
                ws,
                "20261231-120500-antigravity-cc33",
                [
                    {
                        "target": "track_state",
                        "action": "record_attempt",
                        "payload": {
                            "problem_id": "PROB-01",
                            "hypothesis_hash": "hash_attempt_3",
                            "summary": "Tambalan ketiga yang harus ditolak",
                            "outcome": "failed",
                        },
                    }
                ],
            )
            ok3, errs3 = merge_delta.merge_inbox(ws)
            self.assertFalse(ok3)
            self.assertTrue(any("Loop Breaker active" in e for e in errs3), errs3)
            (ws / ".ai" / "inbox" / "20261231-120500-antigravity-cc33.json").unlink()

            # Reset attempts archives prior failures & returns track to ACTIVE
            _write_delta(
                ws,
                "20261231-120600-antigravity-dd44",
                [
                    {
                        "target": "track_state",
                        "action": "reset_attempts",
                        "payload": {
                            "problem_id": "PROB-01",
                            "reason": "Ganti arah arsitektur memakai GitHub Actions concurrency queue",
                        },
                    }
                ],
            )
            ok4, msgs4 = merge_delta.merge_inbox(ws)
            self.assertTrue(ok4, msgs4)
            state4 = json.loads((ws / "tracks" / "getting-started" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state4["stage"], "ACTIVE")
            self.assertEqual(state4["tried_hypotheses"], [])
            self.assertIn("Loop Breaker Reset `PROB-01`", (ws / ".ai" / "sessions" / "archive.md").read_text(encoding="utf-8"))

    def test_constraint_revoke_preserves_verbatim_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            _write_delta(
                ws,
                "20261231-120700-claude-ee55",
                [
                    {
                        "target": "constraints",
                        "action": "revoke",
                        "payload": {"id": "CON-001", "revoked_reason": "Diganti oleh aturan baru yang lebih ketat"},
                    }
                ],
            )
            ok, msgs = merge_delta.merge_inbox(ws)
            self.assertTrue(ok, msgs)
            cons = json.loads((ws / ".ai" / "memory" / "constraints.json").read_text(encoding="utf-8"))
            self.assertEqual(cons["items"][0]["status"], "revoked")
            self.assertIn("Dilarang menyimpan secret", cons["items"][0]["rule"])
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])

    def test_dashboard_stays_under_100_lines_and_detects_expired_facts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            # Add 60 tracks, 45 rejected decisions (> 100 rows total), and 1 expired verified fact
            for idx in range(1, 61):
                slug = f"track-{idx:02d}"
                tdir = ws / "tracks" / slug
                tdir.mkdir(parents=True, exist_ok=True)
                (tdir / "state.json").write_text(
                    json.dumps(
                        {
                            "schema_version": "1.0",
                            "slug": slug,
                            "title": f"Track {idx}",
                            "stage": "ACTIVE",
                            "goal": f"Selesaikan pekerjaan penting nomor {idx}",
                            "done_when": f"Verifikasi tuntas untuk track {idx}",
                            "out_of_scope": ["Hal di luar lingkup"],
                            "next_step": f"Langkah berikut {idx}",
                            "updated_at": "2026-12-31",
                            "tried_hypotheses": [],
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            decisions = {
                "schema_version": "1.0",
                "items": [
                    {
                        "id": f"DEC-{i:03d}",
                        "track": "getting-started",
                        "status": "REJECTED",
                        "topic": f"Opsi ditolak nomor {i}",
                        "reason": "Terbukti tidak efisien pada uji benchmark",
                        "evidence": ["benchmark-log"],
                        "reopen_condition": "Jika biaya turun di bawah 50 persen",
                        "archive_ref": "S02",
                        "decided_at": "2026-12-31",
                    }
                    for i in range(1, 46)
                ],
            }
            (ws / ".ai" / "memory" / "decisions.json").write_text(json.dumps(decisions, indent=2), encoding="utf-8")
            facts = {
                "schema_version": "1.0",
                "items": [
                    {
                        "id": "FCT-001",
                        "track": "getting-started",
                        "epistemic_status": "verified",
                        "claim": "Harga kuota lama tahun lalu.",
                        "source": "Official Pricing 2025",
                        "verified_at": "2026-01-01",
                        "ttl_days": 30,
                    }
                ],
            }
            (ws / ".ai" / "memory" / "facts.json").write_text(json.dumps(facts, indent=2), encoding="utf-8")

            ref = date(2026, 12, 31)
            ok, msgs = build_dashboard.sync_dashboard(ws, check_only=False, reference_date=ref)
            self.assertTrue(ok, msgs)
            dash_lines = (ws / "DASHBOARD.md").read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(dash_lines), build_dashboard.MAX_DASHBOARD_LINES)
            dash_text = "\n".join(dash_lines)
            self.assertIn("CON-001", dash_text)
            self.assertIn("FCT-001", dash_text)
            self.assertIn("track lainnya di `.ai/memory/index.json`", dash_text)
            self.assertIn("entri `[REJECTED]` lainnya di `.ai/memory/decisions.json`", dash_text)
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True, as_of=ref), [])

    def test_sync_template_init_and_non_destructive_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "my-private-brain"
            ok_init, msgs_init = sync_template.sync_workspace(
                template_dir=TEMPLATE_DIR,
                target_dir=target,
                mode="init",
                owner_handle="demo-user",
                brain_repo="ach-santosi/OTAK-AI",
                brain_version="v1",
                language="id",
                timezone="Asia/Jakarta",
            )
            self.assertTrue(ok_init, msgs_init)
            cfg = json.loads((target / ".ai" / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["owner_handle"], "demo-user")

            # Re-init must be refused
            ok_reinit, _ = sync_template.sync_workspace(template_dir=TEMPLATE_DIR, target_dir=target, mode="init")
            self.assertFalse(ok_reinit)

            # Mutate user data + simulate outdated managed files
            custom_profile = "# PROFILE\nPreferensi rahasia pengguna.\n"
            (target / "PROFILE.md").write_text(custom_profile, encoding="utf-8")
            (target / "AGENTS.md").write_text("# Old outdated pointer\n", encoding="utf-8")
            (target / ".github" / "workflows" / "brain-sync.yml").write_text("# Old workflow\n", encoding="utf-8")

            ok_up, msgs_up = sync_template.sync_workspace(
                template_dir=TEMPLATE_DIR,
                target_dir=target,
                mode="upgrade",
                brain_version="v1.1",
            )
            self.assertTrue(ok_up, msgs_up)

            # Managed files refreshed & bumped to v1.1; user PROFILE.md strictly untouched!
            self.assertEqual((target / "PROFILE.md").read_text(encoding="utf-8"), custom_profile)
            wf_text = (target / ".github" / "workflows" / "brain-sync.yml").read_text(encoding="utf-8")
            self.assertIn("rw-memory-sync.yml@v1.1", wf_text)
            self.assertIn("brain_repo: ach-santosi/OTAK-AI", wf_text)
            self.assertIn("Urutan Startup Wajib", (target / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertEqual(validate_workspace.validate_workspace(target, check_dashboard=True), [])

    def test_sync_template_skip_workflows_custom_repo_and_protected_init(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # S-1: Custom brain_repo propagates to both uses: and with.brain_repo
            fork_target = Path(tmp) / "fork-ws"
            ok_init, msgs = sync_template.sync_workspace(
                template_dir=TEMPLATE_DIR,
                target_dir=fork_target,
                mode="init",
                owner_handle="fork-owner",
                brain_repo="myorg/OTAK-AI",
                brain_version="v1",
            )
            self.assertTrue(ok_init, msgs)
            wf_text = (fork_target / ".github" / "workflows" / "brain-sync.yml").read_text(encoding="utf-8")
            self.assertIn("uses: myorg/OTAK-AI/.github/workflows/rw-memory-sync.yml@v1", wf_text)
            self.assertIn("brain_repo: myorg/OTAK-AI", wf_text)

            # K-1: --skip-workflows upgrades AGENTS.md cleanly without touching brain-sync.yml
            sentinel_wf = "# custom workflow untouched under GITHUB_TOKEN\n"
            (fork_target / ".github" / "workflows" / "brain-sync.yml").write_text(sentinel_wf, encoding="utf-8")
            (fork_target / "AGENTS.md").write_text("# stale agents\n", encoding="utf-8")
            ok_up, up_msgs = sync_template.sync_workspace(
                template_dir=TEMPLATE_DIR,
                target_dir=fork_target,
                mode="upgrade",
                skip_workflows=True,
            )
            self.assertTrue(ok_up, up_msgs)
            self.assertEqual((fork_target / ".github" / "workflows" / "brain-sync.yml").read_text(encoding="utf-8"), sentinel_wf)
            self.assertIn("Urutan Startup Wajib", (fork_target / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertTrue(any("--skip-workflows" in m for m in up_msgs), up_msgs)

            # R-1: init refuses to overwrite pre-existing PROFILE.md even without .ai/config.json
            preexisting = Path(tmp) / "preexisting-repo"
            preexisting.mkdir()
            (preexisting / "PROFILE.md").write_text("# My existing profile\n", encoding="utf-8")
            ok_pre, pre_errs = sync_template.sync_workspace(
                template_dir=TEMPLATE_DIR,
                target_dir=preexisting,
                mode="init",
            )
            self.assertFalse(ok_pre)
            self.assertTrue(any("PROFILE.md" in e for e in pre_errs), pre_errs)

    def test_dashboard_83_constraints_exact_and_merge_atomic_rollback_on_overflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            # K-4a: 83 active verbatim constraints + tracks + rejected must fit EXACTLY <= 100 lines
            cons = {
                "schema_version": "1.0",
                "items": [
                    {
                        "id": f"CON-{i:03d}",
                        "scope": "global",
                        "rule": f"Aturan keras nomor {i}.",
                        "status": "active",
                        "immutable_verbatim": True,
                        "created_at": "2026-01-01",
                    }
                    for i in range(1, 84)
                ],
            }
            (ws / ".ai" / "memory" / "constraints.json").write_text(json.dumps(cons, indent=2), encoding="utf-8")
            ok_83, msgs_83 = build_dashboard.sync_dashboard(ws, check_only=False)
            self.assertTrue(ok_83, msgs_83)
            self.assertLessEqual(len((ws / "DASHBOARD.md").read_text(encoding="utf-8").splitlines()), 100)

            # K-4b: Adding CON-084 (exceeding 100-line budget) MUST fail atomically with 0 disk mutations!
            inbox_file = _write_delta(
                ws,
                "20261231-125000-claude-ov84",
                [
                    {
                        "target": "constraints",
                        "action": "add",
                        "payload": {"id": "CON-084", "scope": "global", "rule": "Aturan ke-84 yang melampaui 100 baris."},
                    }
                ],
            )
            ok_84, errs_84 = merge_delta.merge_inbox(ws)
            self.assertFalse(ok_84)
            self.assertTrue(any("limit: 100" in e for e in errs_84), errs_84)
            # Inbox file untouched, processed empty, constraints.json still has 83 items
            self.assertTrue(inbox_file.is_file())
            self.assertFalse((ws / ".ai" / "inbox" / "processed" / inbox_file.name).exists())
            reloaded = json.loads((ws / ".ai" / "memory" / "constraints.json").read_text(encoding="utf-8"))
            self.assertEqual(len(reloaded["items"]), 83)

    def test_decisions_supersede_blocks_self_cycle_and_unproven_rejected_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            # Seed DEC-001 (REJECTED) and DEC-002 (CONFIRMED)
            _write_delta(
                ws,
                "20261231-130000-claude-ds01",
                [
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-001",
                            "status": "REJECTED",
                            "topic": "Cron 15 menit",
                            "reason": "Auto-disable 60 hari di GitHub Actions",
                            "evidence": ["GitHub Docs 2026"],
                            "reopen_condition": "Hanya jika GitHub menghapus batas 60 hari",
                        },
                    },
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-002",
                            "status": "CONFIRMED",
                            "topic": "Event-driven push workflow",
                            "reason": "Tidak mati otomatis dan instan",
                            "evidence": ["GitHub Docs 2026"],
                        },
                    },
                ],
            )
            self.assertTrue(merge_delta.merge_inbox(ws)[0])

            # K-6a: Self-supersede blocked
            f_self = _write_delta(
                ws,
                "20261231-130100-claude-ds02",
                [{"target": "decisions", "action": "supersede", "payload": {"id": "DEC-001", "superseded_by": "DEC-001"}}],
            )
            ok_self, errs_self = merge_delta.merge_inbox(ws)
            self.assertFalse(ok_self)
            self.assertTrue(any("cannot supersede itself" in e for e in errs_self), errs_self)
            f_self.unlink()

            # K-6b: Superseding REJECTED without reopen_evidence blocked
            f_noreopen = _write_delta(
                ws,
                "20261231-130200-claude-ds03",
                [{"target": "decisions", "action": "supersede", "payload": {"id": "DEC-001", "superseded_by": "DEC-002"}}],
            )
            ok_no, errs_no = merge_delta.merge_inbox(ws)
            self.assertFalse(ok_no)
            self.assertTrue(any("reopen_evidence" in e for e in errs_no), errs_no)
            f_noreopen.unlink()

            # K-6c: Superseding REJECTED WITH reopen_evidence succeeds & writes archive audit trail
            _write_delta(
                ws,
                "20261231-130300-claude-ds04",
                [
                    {
                        "target": "decisions",
                        "action": "supersede",
                        "payload": {
                            "id": "DEC-001",
                            "superseded_by": "DEC-002",
                            "reopen_evidence": "Digantikan penuh oleh arsitektur event-driven DEC-002",
                        },
                    }
                ],
            )
            ok_yes, msgs_yes = merge_delta.merge_inbox(ws)
            self.assertTrue(ok_yes, msgs_yes)
            self.assertIn("Reopen & Supersede `DEC-001`", (ws / ".ai" / "sessions" / "archive.md").read_text(encoding="utf-8"))

            # K-6d: Circular superseded_by detected by validate_decisions
            cycle_errs = validate_workspace.validate_decisions(
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "DEC-001",
                            "track": "t",
                            "status": "SUPERSEDED",
                            "topic": "Aaa",
                            "reason": "Alasan A",
                            "evidence": ["ev1"],
                            "superseded_by": "DEC-002",
                            "archive_ref": "S01",
                            "decided_at": "2026-12-31",
                        },
                        {
                            "id": "DEC-002",
                            "track": "t",
                            "status": "SUPERSEDED",
                            "topic": "Bbb",
                            "reason": "Alasan B",
                            "evidence": ["ev2"],
                            "superseded_by": "DEC-001",
                            "archive_ref": "S01",
                            "decided_at": "2026-12-31",
                        },
                    ],
                }
            )
            self.assertTrue(any("circular superseded_by" in e for e in cycle_errs), cycle_errs)

    def test_facts_refresh_and_double_revoke_and_strict_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            # K-5: Add verified fact, check expiry, then refresh TTL cleanly
            _write_delta(
                ws,
                "20261231-131000-claude-fr01",
                [
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-001",
                            "epistemic_status": "verified",
                            "claim": "Batas workflow Actions stabil.",
                            "source": "GitHub Docs 2026",
                            "verified_at": "2026-01-01",
                            "ttl_days": 30,
                        },
                    }
                ],
            )
            self.assertTrue(merge_delta.merge_inbox(ws, reference_date=date(2026, 3, 1))[0])
            idx1 = json.loads((ws / ".ai" / "memory" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx1["expired_fact_ids"], ["FCT-001"])
            # S-4: validate_workspace without explicit --as-of stays deterministic using index.json as_of_date!
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])

            _write_delta(
                ws,
                "20261231-131100-claude-fr02",
                [
                    {
                        "target": "facts",
                        "action": "refresh",
                        "payload": {"id": "FCT-001", "verified_at": "2026-03-01", "ttl_days": 90},
                    }
                ],
            )
            ok_ref, msgs_ref = merge_delta.merge_inbox(ws, reference_date=date(2026, 3, 1))
            self.assertTrue(ok_ref, msgs_ref)
            idx2 = json.loads((ws / ".ai" / "memory" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx2["expired_fact_ids"], [])

            # R-2: facts.revoke works once and blocks double-revoke
            _write_delta(
                ws,
                "20261231-131200-claude-fr03",
                [{"target": "facts", "action": "revoke", "payload": {"id": "FCT-001", "refuted_reason": "API berubah"}}],
            )
            self.assertTrue(merge_delta.merge_inbox(ws)[0])
            f_dup_rev = _write_delta(
                ws,
                "20261231-131300-claude-fr04",
                [{"target": "facts", "action": "revoke", "payload": {"id": "FCT-001", "refuted_reason": "Revoke ganda"}}],
            )
            ok_dr, errs_dr = merge_delta.merge_inbox(ws)
            self.assertFalse(ok_dr)
            self.assertTrue(any("already refuted" in e for e in errs_dr), errs_dr)
            f_dup_rev.unlink()

            # S-4: Reject invalid calendar dates like "not-a-date!" or "2026-99-99"
            bad_date_errs = validate_workspace.validate_constraints(
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "CON-001",
                            "scope": "global",
                            "rule": "Aturan dengan tanggal palsu",
                            "status": "active",
                            "immutable_verbatim": True,
                            "created_at": "not-a-date!",
                        }
                    ],
                }
            )
            self.assertTrue(any("valid ISO date" in e for e in bad_date_errs), bad_date_errs)

    def test_multi_problem_reset_attempts_and_succeeded_clears_escalated_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            # S-3: Escalate BOTH PROB-01 and PROB-02 in the same track
            ops = [
                {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-01", "hypothesis_hash": "hash_p1_a1", "summary": "P1 percobaan satu", "outcome": "failed"}},
                {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-01", "hypothesis_hash": "hash_p1_a2", "summary": "P1 percobaan dua", "outcome": "failed"}},
                {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-02", "hypothesis_hash": "hash_p2_a1", "summary": "P2 percobaan satu", "outcome": "failed"}},
                {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-02", "hypothesis_hash": "hash_p2_a2", "summary": "P2 percobaan dua", "outcome": "failed"}},
            ]
            _write_delta(ws, "20261231-132000-claude-mp01", ops)
            self.assertTrue(merge_delta.merge_inbox(ws)[0])

            # Resetting only PROB-01 must keep stage == ESCALATION_REQUIRED (because PROB-02 is still 2/2)
            _write_delta(
                ws,
                "20261231-132100-claude-mp02",
                [{"target": "track_state", "action": "reset_attempts", "payload": {"problem_id": "PROB-01", "reason": "Arah baru P1"}}],
            )
            ok_r1, msgs_r1 = merge_delta.merge_inbox(ws)
            self.assertTrue(ok_r1, msgs_r1)
            st1 = json.loads((ws / "tracks" / "getting-started" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(st1["stage"], "ESCALATION_REQUIRED")

            # Resetting PROB-02 now returns stage to ACTIVE
            _write_delta(
                ws,
                "20261231-132200-claude-mp03",
                [{"target": "track_state", "action": "reset_attempts", "payload": {"problem_id": "PROB-02", "reason": "Arah baru P2"}}],
            )
            ok_r2, msgs_r2 = merge_delta.merge_inbox(ws)
            self.assertTrue(ok_r2, msgs_r2)
            st2 = json.loads((ws / "tracks" / "getting-started" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(st2["stage"], "ACTIVE")

            # S-2: failed -> succeeded -> failed -> succeeded MUST NOT appear in index.json escalated_problems
            _write_delta(
                ws,
                "20261231-132300-claude-mp04",
                [
                    {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-03", "hypothesis_hash": "hash_p3_a1", "summary": "Gagal pertama", "outcome": "failed"}},
                    {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-03", "hypothesis_hash": "hash_p3_a2", "summary": "Berhasil kedua", "outcome": "succeeded"}},
                    {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-03", "hypothesis_hash": "hash_p3_a3", "summary": "Gagal ketiga", "outcome": "failed"}},
                    {"target": "track_state", "action": "record_attempt", "payload": {"problem_id": "PROB-03", "hypothesis_hash": "hash_p3_a4", "summary": "Berhasil keempat", "outcome": "succeeded"}},
                ],
            )
            ok_s2, msgs_s2 = merge_delta.merge_inbox(ws)
            self.assertTrue(ok_s2, msgs_s2)
            idx = json.loads((ws / ".ai" / "memory" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["tracks"][0]["escalated_problems"], [])

    def test_processed_deltas_archived_by_delta_id_no_filename_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            # R-1: Two deltas submitted sequentially under the same filename 'delta.json' with distinct delta_ids
            for did, rule in (
                ("20261231-133000-claude-col1", "Aturan pertama tanpa tabrakan nama file."),
                ("20261231-133100-claude-col2", "Aturan kedua tanpa tabrakan nama file."),
            ):
                p = ws / ".ai" / "inbox" / "delta.json"
                p.write_text(
                    json.dumps(
                        {
                            "schema_version": "1.0",
                            "delta_id": did,
                            "source_platform": "claude",
                            "track": "getting-started",
                            "session_id": "S02",
                            "created_at": "2026-12-31",
                            "operations": [{"target": "lessons", "action": "append", "payload": {"rule": rule}}],
                        }
                    ),
                    encoding="utf-8",
                )
                self.assertTrue(merge_delta.merge_inbox(ws)[0])
            processed = sorted(p.name for p in (ws / ".ai" / "inbox" / "processed").glob("*.json"))
            self.assertEqual(processed, ["20261231-133000-claude-col1.json", "20261231-133100-claude-col2.json"])

    def test_init_blocks_partial_workspace_index_and_tracks_but_allows_fresh_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # SEDANG-01a: partial workspace with only .ai/memory/index.json (no config.json) is refused
            partial_idx = Path(tmp) / "partial-index"
            (partial_idx / ".ai" / "memory").mkdir(parents=True)
            (partial_idx / ".ai" / "memory" / "index.json").write_text('{"custom": true}\n', encoding="utf-8")
            ok_idx, errs_idx = sync_template.sync_workspace(template_dir=TEMPLATE_DIR, target_dir=partial_idx, mode="init")
            self.assertFalse(ok_idx)
            self.assertTrue(any(".ai" in e for e in errs_idx), errs_idx)
            self.assertIn('"custom": true', (partial_idx / ".ai" / "memory" / "index.json").read_text(encoding="utf-8"))

            # SEDANG-01b: partial workspace with only tracks/custom/state.json is refused
            partial_trk = Path(tmp) / "partial-tracks"
            (partial_trk / "tracks" / "custom").mkdir(parents=True)
            (partial_trk / "tracks" / "custom" / "state.json").write_text('{"slug": "custom"}\n', encoding="utf-8")
            ok_trk, errs_trk = sync_template.sync_workspace(template_dir=TEMPLATE_DIR, target_dir=partial_trk, mode="init")
            self.assertFalse(ok_trk)
            self.assertTrue(any("tracks" in e for e in errs_trk), errs_trk)

            # SEDANG-01c: fresh repo with .git/, .gitignore, README.md, LICENSE succeeds
            fresh = Path(tmp) / "fresh-repo"
            (fresh / ".git").mkdir(parents=True)
            (fresh / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
            (fresh / "README.md").write_text("# My Repo\n", encoding="utf-8")
            (fresh / "LICENSE").write_text("MIT\n", encoding="utf-8")
            ok_fresh, msgs_fresh = sync_template.sync_workspace(
                template_dir=TEMPLATE_DIR, target_dir=fresh, mode="init", owner_handle="fresh-owner"
            )
            self.assertTrue(ok_fresh, msgs_fresh)
            self.assertEqual(validate_workspace.validate_workspace(fresh, check_dashboard=True), [])

    def test_atomic_write_cleanup_and_inbox_moved_last_on_write_failure(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            # SEDANG-02a: atomic_write_text cleans up temp file and preserves original on os.replace failure
            target = Path(tmp) / "sample.txt"
            target.write_text("original\n", encoding="utf-8")
            with mock.patch("build_dashboard.os.replace", side_effect=OSError("simulated disk error")):
                with self.assertRaises(OSError):
                    build_dashboard.atomic_write_text(target, "new-content\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "original\n")
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

            # SEDANG-02b: if DASHBOARD.md write fails mid-merge, inbox delta stays pending (not prematurely archived)
            ws = self._make_temp_workspace(tmp)
            inbox_file = _write_delta(
                ws,
                "20261231-134000-claude-atm1",
                [{"target": "lessons", "action": "append", "payload": {"rule": "Test recovery on interrupted write."}}],
            )
            real_atomic = merge_delta.atomic_write_text

            def fail_on_dashboard(path: Path, text: str) -> None:
                if path.name == "DASHBOARD.md":
                    raise OSError("simulated crash before dashboard write")
                real_atomic(path, text)

            with mock.patch("merge_delta.atomic_write_text", side_effect=fail_on_dashboard):
                with self.assertRaises(OSError):
                    merge_delta.merge_inbox(ws)
            self.assertTrue(inbox_file.is_file())
            self.assertFalse((ws / ".ai" / "inbox" / "processed" / f"{inbox_file.stem}.json").exists())

    def test_validators_and_merge_handle_unhashable_malformed_json_gracefully(self) -> None:
        # SEDANG-03: list/dict values in enum or dict-key fields must never raise TypeError
        malformed_delta = {
            "schema_version": "1.0",
            "delta_id": "20261231-135000-claude-mal1",
            "source_platform": ["claude"],
            "track": "getting-started",
            "session_id": "S02",
            "created_at": "2026-12-31",
            "operations": [
                {"target": [], "action": "add", "payload": {}},
                {"target": "constraints", "action": {"bad": 1}, "payload": {}},
            ],
        }
        d_errs = validate_workspace.validate_delta(malformed_delta, source_name="bad-delta.json")
        self.assertTrue(any("bad-delta.json" in e and "source_platform" in e for e in d_errs), d_errs)
        self.assertTrue(any("bad-delta.json.operations[0]" in e and "invalid target" in e for e in d_errs), d_errs)
        self.assertTrue(any("bad-delta.json.operations[1]" in e and "not valid for target" in e for e in d_errs), d_errs)

        # Also verify merge_inbox returns (False, errors) cleanly without crashing on malformed delta
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            (ws / ".ai" / "inbox" / "bad-delta.json").write_text(json.dumps(malformed_delta), encoding="utf-8")
            ok, errs = merge_delta.merge_inbox(ws)
            self.assertFalse(ok)
            self.assertTrue(any("bad-delta.json.operations[0]" in e for e in errs), errs)

        # Verify all other validators handle unhashable enum fields gracefully
        self.assertTrue(
            validate_workspace.validate_config(
                {
                    "schema_version": "1.0",
                    "brain_repo": "a/b",
                    "brain_version": "v1",
                    "owner_handle": "u",
                    "language": "id",
                    "timezone": "UTC",
                    "default_tier": ["auto"],
                    "tier3_require_pr": True,
                }
            )
        )
        self.assertTrue(
            validate_workspace.validate_constraints(
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "CON-001",
                            "scope": "global",
                            "rule": "Rule text long enough",
                            "status": ["active"],
                            "immutable_verbatim": True,
                            "created_at": "2026-12-31",
                        }
                    ],
                }
            )
        )
        self.assertTrue(
            validate_workspace.validate_decisions(
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "DEC-001",
                            "track": "t",
                            "status": {"bad": True},
                            "topic": "Topic",
                            "reason": "Reason enough",
                            "evidence": ["ev1"],
                            "archive_ref": "S01",
                            "decided_at": "2026-12-31",
                        }
                    ],
                }
            )
        )
        self.assertTrue(
            validate_workspace.validate_facts(
                {
                    "schema_version": "1.0",
                    "items": [
                        {
                            "id": "FCT-001",
                            "track": "t",
                            "epistemic_status": ["verified"],
                            "claim": "Claim long enough",
                            "source": "Docs",
                        }
                    ],
                }
            )
        )
        self.assertTrue(
            validate_workspace.validate_track_state(
                {
                    "schema_version": "1.0",
                    "slug": "trk",
                    "title": "Track",
                    "stage": ["ACTIVE"],
                    "goal": "Goal text",
                    "done_when": "Done text",
                    "out_of_scope": [],
                    "updated_at": "2026-12-31",
                    "tried_hypotheses": [
                        {
                            "problem_id": "PROB-01",
                            "attempt": 1,
                            "hypothesis_hash": "abcdef",
                            "summary": "Summary text",
                            "outcome": {"bad": 1},
                            "recorded_at": "2026-12-31",
                        }
                    ],
                },
                expected_slug="trk",
            )
        )

    def test_wal_replay_after_crash_between_lessons_archive_and_dashboard_prevents_duplication(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            lesson_marker = "WAL replay lesson must appear exactly once."
            archive_marker = "WAL replay archive summary must appear exactly once."
            inbox_file = _write_delta(
                ws,
                "20261231-142000-claude-wal1",
                [
                    {
                        "target": "constraints",
                        "action": "add",
                        "payload": {
                            "id": "CON-099",
                            "scope": "global",
                            "rule": "WAL constraint added before crash must survive replay cleanly.",
                        },
                    },
                    {
                        "target": "decisions",
                        "action": "add",
                        "payload": {
                            "id": "DEC-099",
                            "status": "CONFIRMED",
                            "topic": "WAL Commit Journal",
                            "reason": "Guarantees idempotent replay after mid-commit crash.",
                            "evidence": ["Regression test"],
                        },
                    },
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-099",
                            "epistemic_status": "verified",
                            "claim": "WAL journal snapshots prevent duplicate appends.",
                            "source": "merge_delta.py",
                            "verified_at": "2026-12-31",
                            "ttl_days": 90,
                        },
                    },
                    {"target": "archive", "action": "append", "payload": {"title": "WAL Test", "summary": archive_marker}},
                    {"target": "lessons", "action": "append", "payload": {"rule": lesson_marker}},
                ],
            )
            real_atomic = merge_delta.atomic_write_text

            def crash_on_dashboard(path: Path, text: str) -> None:
                if path.name == "DASHBOARD.md":
                    raise OSError("simulated crash after LESSONS.md and archive.md were already written")
                real_atomic(path, text)

            with mock.patch("merge_delta.atomic_write_text", side_effect=crash_on_dashboard):
                with self.assertRaises(OSError):
                    merge_delta.merge_inbox(ws)

            # Confirm crash happened AFTER lessons/archive were written & journal remains on disk
            journal_path = ws / ".ai" / "inbox" / ".merge-txn.json"
            self.assertTrue(journal_path.is_file())
            self.assertTrue(inbox_file.is_file())
            self.assertEqual((ws / "LESSONS.md").read_text(encoding="utf-8").count(lesson_marker), 1)
            self.assertEqual((ws / ".ai" / "sessions" / "archive.md").read_text(encoding="utf-8").count(archive_marker), 1)

            # validate_workspace must flag the unrecovered journal; dry_run must not mutate disk
            val_errs = validate_workspace.validate_workspace(ws, check_dashboard=False)
            self.assertTrue(any(".merge-txn.json" in e for e in val_errs), val_errs)
            ok_dry, dry_msgs = merge_delta.merge_inbox(ws, dry_run=True)
            self.assertFalse(ok_dry)
            self.assertTrue(any("PENDING RECOVERY" in m for m in dry_msgs), dry_msgs)
            self.assertTrue(journal_path.is_file())

            # Replay merge_inbox() a SECOND time: must recover cleanly with ZERO duplication
            ok_replay, replay_msgs = merge_delta.merge_inbox(ws)
            self.assertTrue(ok_replay, replay_msgs)
            self.assertTrue(any("RECOVERED:" in m for m in replay_msgs), replay_msgs)
            self.assertFalse(journal_path.exists())
            self.assertFalse(inbox_file.exists())
            self.assertTrue((ws / ".ai" / "inbox" / "processed" / "20261231-142000-claude-wal1.json").is_file())

            self.assertEqual((ws / "LESSONS.md").read_text(encoding="utf-8").count(lesson_marker), 1)
            self.assertEqual((ws / ".ai" / "sessions" / "archive.md").read_text(encoding="utf-8").count(archive_marker), 1)
            constraints = json.loads((ws / ".ai" / "memory" / "constraints.json").read_text(encoding="utf-8"))
            self.assertEqual([c["id"] for c in constraints["items"]].count("CON-099"), 1)
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])

    def test_wal_replay_after_early_memory_crash_then_merges_subsequent_new_delta(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            lesson_1 = "First delta lesson recovered from early memory crash."
            lesson_2 = "Second delta lesson merged cleanly after recovery."
            _write_delta(
                ws,
                "20261231-142100-claude-wal2a",
                [
                    {
                        "target": "constraints",
                        "action": "add",
                        "payload": {
                            "id": "CON-101",
                            "scope": "global",
                            "rule": "Constraint written before decisions.json crash.",
                        },
                    },
                    {"target": "lessons", "action": "append", "payload": {"rule": lesson_1}},
                ],
            )
            real_atomic = merge_delta.atomic_write_text

            def crash_on_decisions(path: Path, text: str) -> None:
                if path.name == "decisions.json":
                    raise OSError("simulated crash right after constraints.json write")
                real_atomic(path, text)

            with mock.patch("merge_delta.atomic_write_text", side_effect=crash_on_decisions):
                with self.assertRaises(OSError):
                    merge_delta.merge_inbox(ws)

            # constraints.json ALREADY has CON-101 on disk; now a second delta arrives before recovery
            _write_delta(
                ws,
                "20261231-142200-claude-wal2b",
                [
                    {
                        "target": "facts",
                        "action": "add",
                        "payload": {
                            "id": "FCT-102",
                            "epistemic_status": "verified",
                            "claim": "Second delta applies after WAL recovery.",
                            "source": "test",
                            "verified_at": "2026-12-31",
                            "ttl_days": 60,
                        },
                    },
                    {"target": "lessons", "action": "append", "payload": {"rule": lesson_2}},
                ],
            )

            # Second merge_inbox() call recovers Txn 1 (no duplicate CON-101 error!) AND merges Txn 2
            ok, msgs = merge_delta.merge_inbox(ws)
            self.assertTrue(ok, msgs)
            self.assertTrue(any("RECOVERED:" in m for m in msgs), msgs)
            self.assertTrue(any("MERGED: 1 delta(s)" in m for m in msgs), msgs)
            lessons_text = (ws / "LESSONS.md").read_text(encoding="utf-8")
            self.assertEqual(lessons_text.count(lesson_1), 1)
            self.assertEqual(lessons_text.count(lesson_2), 1)
            self.assertTrue((ws / ".ai" / "inbox" / "processed" / "20261231-142100-claude-wal2a.json").is_file())
            self.assertTrue((ws / ".ai" / "inbox" / "processed" / "20261231-142200-claude-wal2b.json").is_file())
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])

    def test_wal_replay_after_crash_mid_inbox_move_completes_without_duplication(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            ws = self._make_temp_workspace(tmp)
            lesson_a = "Batch delta A lesson."
            lesson_b = "Batch delta B lesson."
            _write_delta(
                ws,
                "20261231-142300-claude-wal3a",
                [{"target": "lessons", "action": "append", "payload": {"rule": lesson_a}}],
            )
            _write_delta(
                ws,
                "20261231-142400-claude-wal3b",
                [{"target": "lessons", "action": "append", "payload": {"rule": lesson_b}}],
            )

            real_replace = Path.replace

            def fail_on_second_move(self_path: Path, target: Path) -> Path:
                if self_path.name == "20261231-142400-claude-wal3b.json":
                    raise OSError("simulated crash after first delta moved to processed/")
                return real_replace(self_path, target)

            with mock.patch.object(Path, "replace", fail_on_second_move):
                with self.assertRaises(OSError):
                    merge_delta.merge_inbox(ws)

            # First delta already moved, second still in inbox, journal still present
            self.assertTrue((ws / ".ai" / "inbox" / "processed" / "20261231-142300-claude-wal3a.json").is_file())
            self.assertTrue((ws / ".ai" / "inbox" / "20261231-142400-claude-wal3b.json").is_file())
            self.assertTrue((ws / ".ai" / "inbox" / ".merge-txn.json").is_file())

            # Replay finishes moving second delta and leaves both lessons present exactly once
            ok, msgs = merge_delta.merge_inbox(ws)
            self.assertTrue(ok, msgs)
            self.assertTrue(any("RECOVERED:" in m for m in msgs), msgs)
            self.assertFalse((ws / ".ai" / "inbox" / ".merge-txn.json").exists())
            self.assertTrue((ws / ".ai" / "inbox" / "processed" / "20261231-142400-claude-wal3b.json").is_file())
            lessons_text = (ws / "LESSONS.md").read_text(encoding="utf-8")
            self.assertEqual(lessons_text.count(lesson_a), 1)
            self.assertEqual(lessons_text.count(lesson_b), 1)
            self.assertEqual(validate_workspace.validate_workspace(ws, check_dashboard=True), [])


if __name__ == "__main__":
    unittest.main()
