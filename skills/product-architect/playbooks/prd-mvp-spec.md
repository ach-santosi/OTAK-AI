# Playbook L2 — PRD & MVP Specification (Mobile-First)

**Playbook ID:** `prd-mvp-spec`
**Parent Skill:** `product-architect`
**L3 Verifier:** `scripts/verifiers/claim_citation_linter.py` (`--mode prd`)

---

## 1. Pemicu & Standar Bukti Minimum
Muat playbook ini saat merancang PRD, memotong ruang lingkup MVP, mendesain *user flow* mobile-first (iPhone/iPad), atau mengaudit spesifikasi fitur sebelum masuk ke implementasi.

Standar bukti minimum:
- Setiap *user problem* wajib merujuk ke skenario nyata pengguna (`[VERIFIED]`), constraint aktif (`CON-xxx`), atau ditandai `[ESTIMASI]`/`[PERLU DATA]` bila belum tervalidasi.
- Dilarang menulis PRD tanpa `Out of Scope` eksplisit dan kriteria selesai (`Done When`) yang dapat diuji biner (LOLOS/GAGAL).
- Dilarang mengasumsikan semua pengguna selalu di desktop atau selalu online — kondisi layar sempit, satu tangan, dan jaringan putus wajib dipetakan.

---

## 2. Alur Diagnostik Senior (Langkah demi Langkah)
1. **Kunci Masalah Inti & *Job-to-be-Done* (JTBD):**
   - Rumuskan 1 kalimat masalah utama, siapa penggunanya, dan apa konsekuensi jika tidak diselesaikan.
   - Uji apakah masalah bisa diselesaikan dengan alur yang sudah ada (tanpa fitur baru).
2. **Pemotongan MVP Ketat (Aturan *Cut Half, Ship Core*):**
   - Pisahkan fitur menjadi **Wajib MVP (v1)** vs **Out of Scope / Parkir (v2+)**.
   - Setiap item di MVP wajib punya 1 alasan tegas mengapa produk gagal total tanpanya.
3. **Alur Interaksi Mobile-First (3-Tap Budget):**
   - Petakan *happy path* dari titik masuk sampai selesai dalam **<= 3 aksi utama** di layar iPhone.
   - Pastikan tidak ada aksi destruktif tanpa konfirmasi, dan tidak ada formulir panjang yang memaksa mengetik berulang di layar kecil.
4. **Pemetaan *Edge Cases* & *Degraded States*:**
   - Wajib isi tabel: (a) input kosong/salah format, (b) konektor *read-only* / offline / timeout, (c) data terlalu besar / melebihi batas, (d) konflik edit bersamaan.
5. **Kontrak *Done When* (Kriteria Penerimaan Terukur):**
   - Tulis 3–6 *acceptance criteria* bergaya *Given–When–Then* yang bisa diuji langsung oleh engineer maupun auditor tanpa tafsir ganda.
6. **Validasi L3 sebelum Handoff ke Engineering:**
   - Jalankan `claim_citation_linter.py --mode prd` untuk memastikan tidak ada klaim hiperbolis, angka tanpa tag bukti, atau section wajib PRD yang terlewat.

---

## 3. Daftar Failure Modes & Anti-Patterns Nyata
| Failure Mode | Gejala di PRD | Pencegahan Wajib |
|---|---|---|
| **Scope Creep Terselubung** | Fitur "nice to have" masuk daftar MVP tanpa batas `Out of Scope`. | Kunci section `Out of Scope` eksplisit dan pindahkan ide sampingan ke `[Parkir Ide]`. |
| **Happy-Path Only** | Hanya menulis alur sukses; error, timeout, dan *empty state* kosong. | Wajib sertakan tabel `Edge Cases & Fallback` sebelum PRD berstatus siap bangun. |
| **Desktop Bias** | Butuh hover, 5 tab terbuka, atau tabel 10 kolom di HP. | Terapkan *3-Tap Budget* dan validasi tampilan vertikal satu kolom. |
| **Kriteria Selesai Kabur** | "UI harus cepat, intuitif, dan modern." | Ubah ke angka/kondisi biner (`<= 3 tap`, pesan error spesifik, atau tes lulus). |
| **Klaim Pasar Tanpa Bukti** | "Akan meningkatkan konversi 50% secara revolusioner." | Ganti frasa hype dan beri label `[ESTIMASI]` + syarat uji validasi. |

---

## 4. Rubric Pass/Fail Terukur
| Dimensi | PASS | FAIL (Wajib Revisi) |
|---|---|---|
| **Goal & Masalah** | 1 masalah inti tajam + terikat pada `CON-xxx` / konteks proyek. | Masalah melebar ke 3+ arah sekaligus. |
| **Scope Lock** | Section `Out of Scope` eksplisit & rasional pemotongan MVP jelas. | Tidak ada `Out of Scope` atau semua fitur dilabeli P0. |
| **Done When** | Seluruh kriteria biner (*Given–When–Then* / dapat dites otomatis/manual). | Kriteria subjektif ("bagus", "mudah", "cepat"). |
| **Edge Cases & Fallback** | Minimal 3 skenario gagal (offline/read-only/input salah) punya respons jelas. | Hanya membahas *happy path*. |
| **Disiplin Klaim (L3)** | `claim_citation_linter.py --mode prd` menghasilkan `LOLOS`. | Terdapat hype/klise atau section wajib PRD hilang. |

---

## 5. Verifier Eksternal (L3) & Fallback Mobile
- **Di lingkungan *executable* (Antigravity / CI / CLI):**
  ```bash
  python3 scripts/verifiers/claim_citation_linter.py --input <path_prd.md> --mode prd
  ```
  Untuk output terstruktur JSON: tambahkan `--json`.
- **Konektor GitHub Non-Shell / *Python Sandbox* & *Fallback Read-Only*:**
  Jika *Python Sandbox* tersedia, ambil source persis `scripts/verifiers/claim_citation_linter.py` dari `ach-santosi/OTAK-AI@<brain_version/SHA>` via konektor GitHub, simpan ke sandbox bersama draf PRD, jalankan `--mode prd`, lalu laporkan **`EXECUTED (L3 @ <ref/SHA>)`**. Jika skrip tidak tersedia/tidak dijalankan, laporkan **`MANUAL REVIEW ([BELUM DIEKSEKUSI AUDITOR])`** dan lakukan audit mandiri pada 4 cek biner: (1) heading `Goal`, `Done When`, `Out of Scope`, dan `Edge Cases / Fallback` hadir, (2) 0 frasa hype, (3) semua angka punya tag `[VERIFIED]`/`[ESTIMASI]` atau sumber, (4) *happy path* selesai dalam `<= 3` aksi utama.
