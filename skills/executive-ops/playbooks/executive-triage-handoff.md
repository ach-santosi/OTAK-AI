# Playbook L2 — Executive Triage, Dictation & Session Handoff

**Playbook ID:** `executive-triage-handoff`
**Parent Skill:** `executive-ops`
**L3 Verifier:** `scripts/verifiers/claim_citation_linter.py` (`--mode triage`)

---

## 1. Pemicu & Standar Bukti Minimum
Muat playbook ini saat pengguna mengirim dikte suara panjang/bercabang, daftar tugas menumpuk, catatan rapat mentah, atau meminta `HANDOVER` lintas sesi / lintas perangkat (iPhone, iPad, Antigravity).

Standar bukti minimum:
- Setiap item prioritas P0 wajib terhubung ke dampak nyata (`CON-xxx`, tenggat, atau *blocker* aktif), bukan sekadar "terdengar mendesak".
- Dilarang menetapkan lebih dari **3 item P0 aktif** dalam satu daftar triase harian (*anti-busywork cap*).
- Setiap keputusan atau tindak lanjut dari dikte/rapat wajib punya **1 pemilik** dan **1 langkah konkret berikutnya**; jika belum jelas, tandai `[PERLU KONFIRMASI]` dan ajukan pilihan cepat (`1A/1B/1C`).

---

## 2. Alur Diagnostik Senior (Langkah demi Langkah)
1. **Ekstraksi Inti dari Input Mentah / Dikte Suara:**
   - Saring *filler*, pengulangan, dan salah transkripsi suara tanpa menghilangkan maksud pengguna.
   - Rangkum inti maksud dalam **1–2 kalimat** di bagian paling atas.
2. **Pemisahan 4 Keranjang Triase (EISENHOWER-LITE):**
   - **P0 (Maks. 3 item):** Menghalangi target utama atau punya tenggat keras hari ini.
   - **P1 (Antrean Berikutnya):** Penting, tetapi bisa menunggu setelah P0 selesai.
   - **Blokir / Tunggu Orang Lain:** Butuh input/persetujuan pihak lain (catat siapa & apa yang ditunggu).
   - **[Parkir Ide]:** Ide bagus tapi di luar fase aktif — tangkap 1 baris agar tidak hilang, tanpa dibahas panjang.
3. **Pengubahan Menjadi Aksi Siap Eksekusi (Mobile-First):**
   - Setiap item P0 wajib berbentuk kata kerja konkret (`Review PR #12`, bukan `Urus GitHub`).
   - Jika pengguna perlu mengambil keputusan, susun maksimal 3 pertanyaan bernomor dengan opsi berkode (`1A / 1B / 1C`).
4. **Protokol `HANDOVER` & Delta Memori:**
   - Saat sesi panjang (~15+ balasan) atau ganti perangkat, ringkas status: (a) yang sudah `[CONFIRMED]`/`[VERIFIED]`, (b) item terbuka (*open items*), dan (c) 1 `next_step` paling konkret.
   - Di *repo-mounted shell* (Antigravity/CLI), tulis delta arsip melalui `scripts/emit_delta.py`. Via konektor GitHub *read-write* (ChatGPT/Claude web/mobile), tulis & push langsung `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json`. Cetak blok **"DELTA MEMORI SIAP SIMPAN"** hanya jika konektor *read-only*.
5. **Validasi L3 sebelum Dikirim:**
   - Jalankan `claim_citation_linter.py --mode triage` untuk memastikan jumlah P0 `<= 3` dan tidak ada klaim waktu/angka tanpa bukti.

---

## 3. Daftar Failure Modes & Anti-Patterns Nyata
| Failure Mode | Gejala di Output | Pencegahan Wajib |
|---|---|---|
| **Inflasi P0** | 6–10 tugas semuanya dilabeli P0 sehingga pengguna kewalahan. | Terapkan batas keras `<= 3` P0; sisanya wajib turun ke P1 atau `[Parkir Ide]`. |
| **Basa-Basi & Tembok Teks** | Pembuka panjang di layar iPhone sebelum daftar aksi muncul. | Langsung tampilkan ringkasan 1–2 kalimat + daftar P0 di layar pertama. |
| **Aksi Kabur Tanpa Pemilik** | "Tindak lanjuti masalah server." | Tulis kata kerja konkret + target + pemilik/alat yang dipakai. |
| **Lupa Menangkap Ide Sampingan** | Ide bercabang dari dikte hilang atau justru membajak topik utama. | Wajib lempar ke blok `[Parkir Ide]` 1 baris per ide. |
| **Handoff Tanpa Bukti State** | Ringkasan sesi hanya opini ("progres lancar") tanpa commit/ID item. | Sertakan ID `DEC/FCT/CON`, status tes, dan 1 `next_step` terukur. |

---

## 4. Rubric Pass/Fail Terukur
| Dimensi | PASS | FAIL (Wajib Revisi) |
|---|---|---|
| **Batas P0 (Anti-Busywork)** | Jumlah item P0 `<= 3` dan tiap item berupa aksi konkret. | Jumlah P0 `> 3` atau berupa topik abstrak. |
| **Ergonomi Mobile** | Dapat dipindai di layar HP dalam `< 20` detik; opsi keputusan berkode `1A/1B/1C`. | Paragraf panjang tanpa struktur poin/tabel. |
| **Pemisahan Parkir Ide** | Ide di luar lingkup diparkir rapi tanpa membajak fokus aktif. | Ide sampingan dibahas panjang atau dibuang begitu saja. |
| **Kelengkapan Handoff** | Ada `summary`, `open_items`, dan `next_step` siap pakai untuk sesi baru. | Sesi baru masih harus menebak langkah selanjutnya. |
| **Disiplin Klaim (L3)** | `claim_citation_linter.py --mode triage` menghasilkan `LOLOS`. | Melanggar batas P0 atau mengandung hype/klaim tanpa tag. |

---

## 5. Verifier Eksternal (L3) & Fallback Mobile
- **Di lingkungan *executable* (Antigravity / CI / CLI):**
  ```bash
  python3 scripts/verifiers/claim_citation_linter.py --input <path_triage.md> --mode triage
  ```
  Untuk menyimpan handoff secara aman (hard gate):
  ```bash
  python3 scripts/emit_delta.py --workspace . --platform antigravity --track <slug> --session S01 --ops-json '[{"target":"archive","action":"append","payload":{"summary":"...","open_items":[],"next_step":"..."}}]'
  ```
- **Konektor GitHub *Read-Write* / *Python Sandbox* & *Fallback Read-Only*:**
  Jika *Python Sandbox* tersedia, ambil source persis `scripts/verifiers/claim_citation_linter.py` dari `ach-santosi/OTAK-AI@<brain_version/SHA>`, jalankan `--mode triage` di sandbox, lalu laporkan **`EXECUTED (L3 @ <ref/SHA>)`**. Jika tidak dijalankan, laporkan **`MANUAL REVIEW ([BELUM DIEKSEKUSI AUDITOR])`**, hitung manual jumlah P0 (`<= 3`), dan pastikan ada `[Parkir Ide]` bila bercabang. Untuk menyimpan delta, cek izin konektor: jika `contents: write` aktif, **tulis & push langsung** `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` + sertakan **commit SHA** sebagai bukti berhasil; cetak **"DELTA MEMORI SIAP SIMPAN"** jika *read-only* atau push gagal.
