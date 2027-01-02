# OTAK-AI (`v1.0.0`)

**Otak publik modular** untuk membangun asisten AI multi-talenta yang **anti-lupa**, **anti-putar**, dan **berani menolak berbasis bukti & data** — dirancang *mobile-first* (nyaman dari iPhone/iPad) lintas **ChatGPT, Claude, dan Antigravity**.

> **Arsitektur 2 Repositori (Zero User Data):**
> - **`ach-santosi/OTAK-AI` (Publik — repo ini):** Aturan kognitif inti, 7 modul skill *on-demand*, 6 JSON Schema, template `repo-proyek`, skrip utilitas Python (stdlib murni), *reusable workflows*, & evaluasi Promptfoo. **0 data pribadi pengguna.**
> - **`<USER>/<repo-proyek>` (Privat — milik tiap pengguna):** Seluruh memori bertipe 5 kategori, profil personal, `LESSONS.md`, dan aktivitas masing-masing pengguna.

---

## Panduan Pengguna Rinci (`docs/`)
Baru pertama kali memakai `OTAK-AI`? Ikuti panduan lengkap langkah demi langkah:
1. **[`docs/SETUP_GUIDE.md`](docs/SETUP_GUIDE.md)** — Instalasi dari nol (Antigravity, ChatGPT Web/Mobile, Claude Web/Mobile, & CLI), izin GitHub Actions, personalisasi `PROFILE.md`, hingga *smoke test* 2 menit.
2. **[`docs/DAILY_WORKFLOW.md`](docs/DAILY_WORKFLOW.md)** — Cara pakai harian di HP, perbedaan 3 mode runtime, 3 Tier eksekusi, contoh prompt 7 Skill + L2 Playbook + L3 Verifier, contoh JSON delta, `HANDOVER`, pencarian memori, & upgrade template.
3. **[`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md)** — Solusi cepat error GitHub Actions, validasi delta/Anti-MIST, perilaku chat, & perintah diagnostik.

---

## Ringkasan Cepat 3 Langkah Plug-and-Play

### Langkah 1 — Buat `repo-proyek` Privat Anda
Buat repositori privat baru di akun GitHub Anda (mis. `<USER>/otak-pribadi`), aktifkan **Settings → Actions → General → Read and write permissions**, lalu inisialisasi dari `templates/user-workspace/` (via Antigravity, konektor GitHub *read-write* ChatGPT/Claude, atau CLI):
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
- **Antigravity:** Pasang `ach-santosi/OTAK-AI` dan `<USER>/<repo-proyek>` sebagai Project Resources — `AGENTS.md` dimuat otomatis.
- **ChatGPT Projects / Claude Projects (iPhone, iPad, Web — Free & Berbayar):** Salin blok `<= 1.800` karakter dari [`bootstrap/project-instruction.md`](bootstrap/project-instruction.md), ganti `<USER>/<REPO-PROYEK>`, lalu hubungkan konektor/MCP GitHub (jika izin `contents: write` aktif, AI dapat menulis & push delta langsung dengan bukti commit SHA; izin PR/merge bergantung pada izin konektor/platform yang aktif; jika hanya *read-only*, gunakan fallback cetak blok JSON).
- **Audit Tier 3 (*Cross-Model / Fresh-Context*):** Gunakan [`bootstrap/cross-model-audit-prompt.md`](bootstrap/cross-model-audit-prompt.md) di sesi baru bersih (idealnya model berbeda dari pembuat).

### Langkah 3 — Bekerja dengan *Delta-Only Writes*
Saat lahir keputusan, fakta terverifikasi, atau progres track, AI mengecek kapabilitas runtime terlebih dahulu lalu menulis **hanya 1 file delta kecil** ke `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` melalui:
- `scripts/emit_delta.py` (di lingkungan *repo-mounted shell* seperti Antigravity/CLI),
- tulis & push langsung via **konektor GitHub berizin `contents: write`** (wajib menyertakan bukti commit SHA / hasil operasi GitHub sebelum mengklaim tersimpan; opsional *Python Sandbox* bila skrip disalin persis dari `OTAK-AI`), atau
- cetak blok **"DELTA MEMORI SIAP SIMPAN"** (*fallback* jika konektor *read-only* atau izin tulis gagal).

Workflow `.github/workflows/brain-sync.yml` di `repo-proyek` Anda otomatis memanggil `rw-memory-sync.yml@v1` untuk:
1. Memvalidasi & menggabungkan delta secara atomik (`merge_delta.py`),
2. Memindahkan delta terproses ke `.ai/inbox/processed/`,
3. Merakit ulang `DASHBOARD.md` (`<= 100` baris), `.ai/memory/index.json`, dan `.ai/memory/search/*.json` (`build_dashboard.py`).

---

## 3 Pilar + 2 Lapisan Kedalaman (`v1.0.0`)
1. **Anti-Lupa (*Knowledge Triage* + *Delta-Only Writes*):** Memisahkan `constraints.json` (*verbatim*, dilarang dirangkum), `decisions.json`, `facts.json` vs `hypotheses`, `PROFILE.md`/`LESSONS.md`, dan `sessions/archive.md` (*append-only* dengan auto-sharding `archive-partN.md` saat `> 500` baris). Di lingkungan *repo-mounted shell*, `scripts/emit_delta.py` memvalidasi skema + *dry-run merge* sebelum menulis ke `.ai/inbox/`.
2. **Anti-Putar (*No Re-litigation Gate* + *Loop Breaker 2/2*):** Opsi `[REJECTED]` wajib menyertakan bukti & `reopen_condition`; kegagalan `2/2` atau `hypothesis_hash` identik otomatis memicu `ESCALATION_REQUIRED`.
3. **Berani Menolak Berbasis Bukti (*Evidence-Gated Anti-Sycophancy*):** Alur `Klaim → Verifikasi → Putusan`, tahan tekanan multi-turn (*Anti-Flip Under Pressure*), larangan menolak tanpa data, dan karantina opini (*Anti-MIST*).
4. **Hybrid Large-Scale Memory Retrieval (0 Server, 0 API Key):** *Write-time semantic expansion* (`tags` + `links`) + indeks statis `.ai/memory/search/` (`catalog.json`, `inverted_index.json`, `graph.json`, `archive_index.json`) untuk konektor GitHub + mesin kueri lokal `scripts/query_memory.py` (Okapi BM25 + ekspansi sinonim ID↔EN + *fuzzy char 3-gram* + bobot status & *recency* + ekspansi graf 1–2 hop).
5. **3-Layer Specialist Skills (*Progressive Disclosure* — 7/7 Domain Lengkap):**
   - **L1 — Core Skill Router (`skills/<id>.md`, `<= 150` baris):** 7 talenta *composable* dengan `conflicts_with`.
   - **L2 — Specialist Playbooks (`skills/<id>/playbooks/*.md`, `<= 220` baris, maks. 1 aktif):** 7 playbook senior untuk seluruh 7 skill (`architecture-security-debug`, `evidence-synthesis`, `unit-economics-strategy`, `tier3-adversarial-audit`, `prd-mvp-spec`, `executive-triage-handoff`, `evidence-backed-writing`).
   - **L3 — Deterministic Verifiers (`scripts/verifiers/*.py`):** `unit_economics_calc.py`, `security_hygiene_audit.py` (dengan opsi `--with-external` untuk `ruff`/`bandit` lokal), `evidence_audit.py` (dengan opsi `--verify-urls` berpelindung SSRF), dan `claim_citation_linter.py` (Python stdlib murni).

## Struktur Repositori (`v1.0.0`)
| Path | Fungsi |
| :--- | :--- |
| `docs/` | Panduan pengguna lengkap: `SETUP_GUIDE.md`, `DAILY_WORKFLOW.md`, & `TROUBLESHOOTING.md` |
| `core/` | 4 modul aturan sumber: `KERNEL.md`, `TIERS.md`, `EPISTEMIC.md`, `MEMORY_PROTOCOL.md` |
| `dist/CORE_BUNDLE.md` | Gabungan terkompilasi `core/*.md` (`<= 8 KB`) untuk 1x baca cepat di mobile |
| `bootstrap/` | `project-instruction.md` (`<= 1.800` kar.) & `cross-model-audit-prompt.md` (Tier 3) |
| `registry/` | `skills.json` (CoSA `composable_with`, `conflicts_with`, & 7/7 L2/L3 `playbooks`) + 6 JSON Schema kontrak |
| `skills/` | 7 L1 skill routers (`<= 150` baris) + 7 L2 specialist playbooks (`<= 220` baris) |
| `templates/user-workspace/` | Cetak biru lengkap `repo-proyek` privat + `.ai/memory/search/` + caller `brain-sync.yml` |
| `scripts/` | `build_brain.py`, `validate_brain.py`, `emit_delta.py`, `merge_delta.py`, `build_dashboard.py`, `memory_search.py`, `query_memory.py`, `validate_workspace.py`, `sync_template.py` |
| `scripts/verifiers/` | 4 L3 verifier deterministik: `unit_economics_calc.py`, `security_hygiene_audit.py`, `evidence_audit.py`, `claim_citation_linter.py` |
| `.github/workflows/` | `brain-ci.yml` (Layer 1 deterministik + L3 Security), `brain-eval.yml` (Layer 2 Promptfoo manual `workflow_dispatch`), `rw-memory-sync.yml`, `rw-template-sync.yml` |
| `evals/` | Konfigurasi Promptfoo + 5 suite perilaku (`anti-sycophancy`, `anti-loop`, `compaction`, `routing`, `specialist-depth`) |
| `tests/` | Unit test & stress test Python deterministik (0 dependensi eksternal) |

## Validasi Lokal & Kontribusi
```bash
python3 scripts/build_brain.py --check
python3 scripts/validate_brain.py
python3 scripts/validate_workspace.py --workspace templates/user-workspace
python3 scripts/verifiers/security_hygiene_audit.py --target .
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## Batasan Nyata (Transparansi Arsitektur 0-Server)
- **Retrieval** menggunakan Okapi BM25 + sinonim ID↔EN + *fuzzy char 3-gram* + graf 1–2 hop (bukan *vector embedding* semantik penuh).
- **Hard gate penulisan lintas runtime:** Di lingkungan *repo-mounted shell* (Antigravity/CLI), `emit_delta.py` memvalidasi sebelum push; di konektor GitHub *read-write* (ChatGPT/Claude web & mobile), AI langsung menulis/push `.ai/inbox/*.json` dan validasi keras ditegakkan oleh CI (`merge_delta.py`) saat push (dengan opsi cek L3/JSON via *Python Sandbox* bila tersedia).
- **L3 Verifiers** adalah analisis statis / heuristik format (kecuali `--verify-urls` untuk status HTTP dan `--with-external` untuk SAST lokal), bukan pengganti DAST, *penetration test*, atau verifikasi kebenaran faktual isi halaman eksternal.
- **Evaluasi Promptfoo (`brain-eval.yml`)** dijalankan manual via `workflow_dispatch` dan memerlukan API key provider.