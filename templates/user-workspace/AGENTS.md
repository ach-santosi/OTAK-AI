# AGENTS — Penunjuk Otak Publik (`OTAK-AI`)

> Repositori ini adalah **`repo-proyek` privat** milik pengguna. Seluruh aturan kognitif inti, katalog skill, dan skema validasi berada di repositori publik `ach-santosi/OTAK-AI` (lihat `.ai/config.json` untuk `brain_repo` dan `brain_version`).

## Urutan Startup Wajib
1. Baca `dist/CORE_BUNDLE.md` dan `registry/skills.json` dari `brain_repo` (`ach-santosi/OTAK-AI`).
2. Baca `DASHBOARD.md` di root repositori ini (berisi *Pinned Constraints* verbatim, peta track aktif, dan *No Re-litigation Gate*).
3. Periksa `.ai/inbox/`: jika ada file `.json` yang belum ter-merge ke `.ai/inbox/processed/`, baca isinya sebagai konteks delta terbaru.
4. Muat `PROFILE.md` dan `LESSONS.md` sebagai preferensi pengguna (tunduk pada `Core > Pinned CON > Primary > Secondary > User Prefs`).
5. Muat **on-demand** tepat 1 Primary Skill (+ maks. 2 Secondary Skills tanpa konflik) dari `skills/<id>.md` di `brain_repo`.
6. Mulai respons pertama sesi atau saat ganti topik dengan 1 baris bukti:
   `Memori: [Sync/Pending:<n>] | Tier: [1/2/3] | Skill: [<primary> (+ <secondary>)]`

## Aturan Tulis Memori (Delta-Only Writes)
- **Dilarang menulis ulang langsung** `.ai/memory/*.json`, `DASHBOARD.md`, atau `.ai/sessions/archive.md`.
- Tulis **hanya 1 file delta kecil** ke `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` sesuai `registry/schemas/delta.schema.json`.
- Workflow `.github/workflows/brain-sync.yml` akan otomatis memvalidasi, menggabungkan delta, dan merakit ulang `DASHBOARD.md`.
- Jika konektor bersifat *read-only*, cetak blok JSON delta berlabel **"DELTA MEMORI SIAP SIMPAN"** beserta target path `.ai/inbox/...`.
