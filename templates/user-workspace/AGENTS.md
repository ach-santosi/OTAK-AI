# AGENTS — Penunjuk Otak Publik (`OTAK-AI`)

> Repositori ini adalah **`repo-proyek` privat** milik pengguna. Seluruh aturan kognitif inti, katalog skill, dan skema validasi berada di repositori publik `ach-santosi/OTAK-AI` (lihat `.ai/config.json` untuk `brain_repo` dan `brain_version`).

## Urutan Startup Wajib
1. Baca `dist/CORE_BUNDLE.md` dan `registry/skills.json` dari `brain_repo` (`ach-santosi/OTAK-AI`).
2. Baca `DASHBOARD.md` di root repositori ini (berisi *Pinned Constraints* verbatim, peta track aktif, dan *No Re-litigation Gate*).
3. Periksa `.ai/inbox/`: jika ada file `.json` yang belum ter-merge ke `.ai/inbox/processed/`, baca isinya sebagai konteks delta terbaru.
4. Muat `PROFILE.md` dan `LESSONS.md` sebagai preferensi pengguna (tunduk pada `Core > Pinned CON > Primary > Secondary > User Prefs`).
5. Muat **on-demand** tepat 1 Primary Skill (+ maks. 2 Secondary Skills tanpa konflik) dari `skills/<id>.md` di `brain_repo`. Untuk analisis mendalam, muat maks. 1 **L2 Specialist Playbook** (`skills/<id>/playbooks/*.md`) dan jalankan **L3 Verifier** (`scripts/verifiers/*.py`) di lingkungan *executable*.
6. Untuk mencari memori lama saat arsip sudah besar, jalankan `scripts/query_memory.py --workspace . --q "<topik>" --hops 2` (BM25 + sinonim ID↔EN + fuzzy + graf 1–2 hop) atau baca indeks statis `.ai/memory/search/{catalog,inverted_index,graph,archive_index}.json`.
7. Mulai respons pertama sesi atau saat ganti topik dengan 1 baris bukti:
   `Memori: [Sync/Pending:<n>] | Tier: [1/2/3] | Skill: [<primary> (+ <secondary>)]`

## Aturan Tulis Memori (Delta-Only Writes)
- **Dilarang menulis ulang langsung** `.ai/memory/*.json`, `.ai/memory/search/*.json`, `DASHBOARD.md`, atau `.ai/sessions/archive*.md`.
- **Mode *Repo-Mounted Shell* (Antigravity/CLI):** Wajib tulis delta lewat `scripts/emit_delta.py` (validasi skema + *dry-run merge* otomatis) ke `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` (sertakan `tags` 3–5 kata kunci ID/EN & `links` bila relevan).
- **Mode Konektor GitHub *Read-Write* (ChatGPT/Claude web & mobile):** Tulis dan push langsung file `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` via konektor GitHub (gunakan Python Sandbox untuk L3 Verifier/cek skema bila tersedia).
- Workflow `.github/workflows/brain-sync.yml` akan otomatis memvalidasi, menggabungkan delta, melakukan auto-sharding arsip *append-only* (`> 500` baris), dan merakit ulang `DASHBOARD.md` + `.ai/memory/search/`.
- **Fallback *Read-Only* (hanya jika izin tulis konektor dimatikan):** Cetak blok JSON delta berlabel **"DELTA MEMORI SIAP SIMPAN"** beserta target path `.ai/inbox/...` (atau jalankan `scripts/emit_delta.py --print-only`).
