# AGENTS — Aturan Kontribusi & Penggunaan `OTAK-AI`

> **Lingkup Aturan:** File ini berlaku saat bekerja **di dalam repositori `ach-santosi/OTAK-AI`** (Otak Publik). Jika repositori lain terpasang bersamaan di Project yang sama (mis. repositori riset/memori pribadi), aturan ini tidak menimpa aturan riset di repositori tersebut.

## 1. Prinsip Mutlak `OTAK-AI` (Repo Publik)
1. **Zero User Data:** Dilarang keras menyimpan memori percakapan pribadi, profil pengguna, nama klien, API key, token, atau catatan proyek privat di repositori ini. Seluruh data pengguna wajib berada di `repo-proyek` privat masing-masing.
2. **Sumber Tunggal Terkompilasi:** Edit aturan inti hanya di `core/*.md`, lalu jalankan `python3 scripts/build_brain.py` untuk memperbarui `dist/CORE_BUNDLE.md`. Jangan mengedit `dist/CORE_BUNDLE.md` secara manual.
3. **Wajib Validasi Sebelum Commit:** Setiap perubahan wajib lolos `python3 scripts/validate_brain.py` dan `python3 -m unittest discover -s tests -p "test_*.py" -v`.
4. **Kepatuhan Inti:** Seluruh modul `core/`, `bootstrap/`, `registry/`, dan `skills/` wajib patuh pada 3 pilar inti: Anti-Lupa (*Knowledge Triage* + *Delta-Only Writes*), Anti-Putar (*No Re-litigation Gate* + batas `2/2`), dan *Evidence-Gated Anti-Sycophancy*.
