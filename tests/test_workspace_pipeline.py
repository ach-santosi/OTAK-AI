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
            self.assertIn("rw-memory-sync.yml@v1.1", (target / ".github" / "workflows" / "brain-sync.yml").read_text(encoding="utf-8"))
            self.assertIn("Urutan Startup Wajib", (target / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertEqual(validate_workspace.validate_workspace(target, check_dashboard=True), [])


if __name__ == "__main__":
    unittest.main()
