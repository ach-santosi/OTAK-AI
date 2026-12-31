# OTAK-AI (v1 — Milestone 3)

**Otak publik modular** untuk membangun asisten AI multi-talenta yang **anti-lupa**, **anti-putar**, dan **berani menolak berbasis bukti & data** — dirancang untuk bekerja lintas **ChatGPT, Claude, dan Antigravity** (nyaman dari iPhone/iPad).

> **Arsitektur 2 Repositori:**
> - **`ach-santosi/OTAK-AI` (Publik — repo ini):** Murni aturan kognitif inti, katalog skill, skema JSON, template wajib-salin, skrip utilitas Python, dan *reusable workflows*. **0 data pribadi pengguna.**
> - **`<USER>/<repo-proyek>` (Privat — milik tiap pengguna):** Menyimpan memori bertipe 5 kategori, profil personal, `LESSONS.md`, dan aktivitas masing-masing pengguna.

## 3 Pilar Berbasis Riset
1. **Anti-Lupa (*Knowledge Triage* + *Delta-Only Writes*):** Memisahkan `constraints` (verbatim, dilarang dirangkum), `decisions`, `facts` vs `hypotheses`, `preferences/lessons`, dan `archive` (*append-only*). AI hanya menulis file delta kecil ke `.ai/inbox/` lalu skrip deterministik menggabungkannya dan merakit `DASHBOARD.md`.
2. **Anti-Putar (*No Re-litigation Gate* + *Loop Breaker 2/2*):** Opsi `[REJECTED]` wajib punya bukti & `reopen_condition`; hipotesis gagal dilacak *fingerprint*-nya hingga batas `2/2` → otomatis memicu `ESCALATION_REQUIRED`.
3. **Berani Menolak Berbasis Bukti (*Evidence-Gated Anti-Sycophancy*):** Alur wajib `Klaim → Verifikasi → Putusan`, tahan tekanan multi-turn (*Anti-Flip Under Pressure*), larangan menolak tanpa data, dan karantina opini (*Anti-MIST*).

## Struktur Aktif (Milestone 1–3)
| Path | Fungsi |
| :--- | :--- |
| `core/` | 4 modul aturan sumber: `KERNEL.md`, `TIERS.md`, `EPISTEMIC.md`, `MEMORY_PROTOCOL.md` |
| `dist/CORE_BUNDLE.md` | Gabungan terkompilasi `core/*.md` untuk 1x baca cepat di mobile |
| `bootstrap/` | `project-instruction.md` (<= 1.800 kar. untuk ChatGPT/Claude) & `cross-model-audit-prompt.md` (Tier 3) |
| `registry/skills.json` | Katalog 7 skill inti dengan `triggers`, `composable_with`, & `conflicts_with` |
| `skills/` | 7 modul talenta *on-demand* (<= 150 baris/file): `research-analyst`, `strategy-business`, `product-architect`, `systems-engineer`, `critical-auditor`, `executive-ops`, `writing-comms` |
| `registry/schemas/` | 6 JSON Schema kontrak `repo-proyek` |
| `templates/user-workspace/` | Cetak biru lengkap `repo-proyek` privat (`AGENTS.md`, `DASHBOARD.md`, `.ai/`, `tracks/`, `brain-sync.yml`) |
| `scripts/` & `tests/` | `build_brain.py`, `validate_brain.py`, `merge_delta.py`, `build_dashboard.py`, `validate_workspace.py`, `sync_template.py`, & unit test deterministik |

## Validasi Lokal
```bash
python3 scripts/build_brain.py --check
python3 scripts/validate_brain.py
python3 scripts/validate_workspace.py --workspace templates/user-workspace
python3 -m unittest discover -s tests -p "test_*.py" -v
```