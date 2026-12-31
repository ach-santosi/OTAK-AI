# OTAK-AI (`v1.0.0`)

**Otak publik modular** untuk membangun asisten AI multi-talenta yang **anti-lupa**, **anti-putar**, dan **berani menolak berbasis bukti & data** — dirancang *mobile-first* (nyaman dari iPhone/iPad) lintas **ChatGPT, Claude, dan Antigravity**.

> **Arsitektur 2 Repositori (Zero User Data):**
> - **`ach-santosi/OTAK-AI` (Publik — repo ini):** Aturan kognitif inti, 7 modul skill *on-demand*, 6 JSON Schema, template `repo-proyek`, skrip utilitas Python (stdlib murni), *reusable workflows*, & evaluasi Promptfoo. **0 data pribadi pengguna.**
> - **`<USER>/<repo-proyek>` (Privat — milik tiap pengguna):** Seluruh memori bertipe 5 kategori, profil personal, `LESSONS.md`, dan aktivitas masing-masing pengguna.

---

## Panduan 3 Langkah Plug-and-Play

### Langkah 1 — Buat `repo-proyek` Privat Anda
Buat repositori privat baru di akun GitHub Anda (mis. `<USER>/otak-pribadi`), lalu inisialisasi struktur awal dari `templates/user-workspace/`:
```bash
git clone https://github.com/ach-santosi/OTAK-AI.git /tmp/OTAK-AI
python3 /tmp/OTAK-AI/scripts/sync_template.py \
  --mode init \
  --target /path/ke/repo-proyek-anda \
  --owner <GITHUB_HANDLE_ANDA> \
  --language id \
  --timezone Asia/Jakarta
```
Untuk **upgrade non-destruktif** berikutnya tanpa menyentuh data pribadi Anda, panggil Reusable Workflow `ach-santosi/OTAK-AI/.github/workflows/rw-template-sync.yml@v1` dengan `mode: upgrade` (dengan `GITHUB_TOKEN` default, sistem otomatis memakai `--skip-workflows` agar `AGENTS.md` tetap ter-upgrade tanpa bentrok izin `workflows`; sertakan secret opsional `workflow_token` ber-scope `workflows: write` jika ingin menyinkronkan `.github/workflows/brain-sync.yml` otomatis).

### Langkah 2 — Sambungkan ke Platform Pilihan Anda
- **ChatGPT Projects / Claude Projects (iPhone, iPad, Web):** Salin blok `<= 1.800` karakter dari [`bootstrap/project-instruction.md`](bootstrap/project-instruction.md), ganti `<USER>/<REPO-PROYEK>`, lalu hubungkan konektor/MCP GitHub Anda.
- **Antigravity:** Pasang `ach-santosi/OTAK-AI` dan `<USER>/<repo-proyek>` sebagai Project Resources — `AGENTS.md` akan dimuat otomatis.
- **Audit Tier 3 (*Cross-Model / Fresh-Context*):** Gunakan [`bootstrap/cross-model-audit-prompt.md`](bootstrap/cross-model-audit-prompt.md) di sesi baru bersih (idealnya model berbeda dari pembuat).

### Langkah 3 — Bekerja dengan *Delta-Only Writes*
Saat lahir keputusan, fakta terverifikasi, atau progres track, AI menulis **hanya 1 file delta kecil** ke `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` (atau mencetak blok **"DELTA MEMORI SIAP SIMPAN"** jika konektor *read-only*). Workflow `.github/workflows/brain-sync.yml` di `repo-proyek` Anda otomatis memanggil `rw-memory-sync.yml@v1` untuk:
1. Memvalidasi & menggabungkan delta secara atomik (`merge_delta.py`),
2. Memindahkan delta terproses ke `.ai/inbox/processed/`,
3. Merakit ulang `DASHBOARD.md` (`<= 100` baris) & `.ai/memory/index.json` (`build_dashboard.py`).

---

## 3 Pilar Berbasis Riset
1. **Anti-Lupa (*Knowledge Triage* + *Delta-Only Writes*):** Memisahkan `constraints.json` (*verbatim*, dilarang dirangkum), `decisions.json`, `facts.json` vs `hypotheses`, `PROFILE.md`/`LESSONS.md`, dan `sessions/archive.md` (*append-only*).
2. **Anti-Putar (*No Re-litigation Gate* + *Loop Breaker 2/2*):** Opsi `[REJECTED]` wajib menyertakan bukti & `reopen_condition`; kegagalan `2/2` atau `hypothesis_hash` identik otomatis memicu `ESCALATION_REQUIRED`.
3. **Berani Menolak Berbasis Bukti (*Evidence-Gated Anti-Sycophancy*):** Alur `Klaim → Verifikasi → Putusan`, tahan tekanan multi-turn (*Anti-Flip Under Pressure*), larangan menolak tanpa data, dan karantina opini (*Anti-MIST*).

## Struktur Repositori (`v1.0.0`)
| Path | Fungsi |
| :--- | :--- |
| `core/` | 4 modul aturan sumber: `KERNEL.md`, `TIERS.md`, `EPISTEMIC.md`, `MEMORY_PROTOCOL.md` |
| `dist/CORE_BUNDLE.md` | Gabungan terkompilasi `core/*.md` (`<= 8 KB`) untuk 1x baca cepat di mobile |
| `bootstrap/` | `project-instruction.md` (`<= 1.800` kar.) & `cross-model-audit-prompt.md` (Tier 3) |
| `registry/` | `skills.json` (CoSA `composable_with` & `conflicts_with`) + 6 JSON Schema kontrak |
| `skills/` | 7 modul talenta *on-demand* (`<= 150` baris/file) |
| `templates/user-workspace/` | Cetak biru lengkap `repo-proyek` privat + caller `brain-sync.yml` |
| `scripts/` | `build_brain.py`, `validate_brain.py`, `merge_delta.py`, `build_dashboard.py`, `validate_workspace.py`, `sync_template.py` |
| `.github/workflows/` | `brain-ci.yml` (Layer 1 deterministik), `brain-eval.yml` (Layer 2 Promptfoo terisolasi), `rw-memory-sync.yml`, `rw-template-sync.yml` |
| `evals/` | Konfigurasi Promptfoo + 4 suite perilaku (`anti-sycophancy`, `anti-loop`, `compaction`, `routing`) |
| `tests/` | Unit test Python deterministik (0 dependensi eksternal) |

## Validasi Lokal & Kontribusi
```bash
python3 scripts/build_brain.py --check
python3 scripts/validate_brain.py
python3 scripts/validate_workspace.py --workspace templates/user-workspace
python3 -m unittest discover -s tests -p "test_*.py" -v
```