# Playbook L2 — Evidence-Backed Writing & Technical Communications

**Playbook ID:** `evidence-backed-writing`
**Parent Skill:** `writing-comms`
**L3 Verifier:** `scripts/verifiers/claim_citation_linter.py` (`--mode general`)

---

## 1. Pemicu & Standar Bukti Minimum
Muat playbook ini saat menyusun *release notes*, README publik, proposal/pitch eksekutif, memo keputusan, dokumentasi arsitektur, atau artikel teknis yang membawa angka, perbandingan, atau klaim kapabilitas.

Standar bukti minimum:
- Setiap angka, persentase, metrik performa, atau klaim keunggulan wajib memiliki sumber primer (`URL`, ID `FCT-xxx`/`DEC-xxx`, atau bukti uji lokal) **atau** diberi label eksplisit `[ESTIMASI]`/`[OWNER-SUPPLIED]`/`[BELUM TERBUKTI]`.
- Dilarang menggunakan frasa hype kosong (`revolusioner`, `pasti laku`, `dijamin aman`, `gratis selamanya`, `tanpa batasan`) dan pembuka klise AI (`di era digital yang serba cepat`).
- Keterbatasan sistem (*known limitations*) wajib ditulis sejajar dengan keunggulannya — tidak disembunyikan di catatan kaki.

---

## 2. Alur Diagnostik Senior (Langkah demi Langkah)
1. **Kunci Audiens, Tujuan, & Format Sebelum Menulis:**
   - Tentukan siapa pembacanya (pengambil keputusan non-teknis, engineer, atau pengguna publik) dan aksi apa yang diharapkan setelah membaca.
   - Pilih struktur **Pyramid Principle (BLUF — Bottom Line Up Front)**: taruh kesimpulan/nilai inti di paragraf pertama.
2. **Inventarisasi Klaim & Sumber (Peta Bukti):**
   - Sebelum merangkai kalimat persuasif, daftarkan seluruh klaim terukur yang akan dipakai dan pasangkan tiap klaim dengan statusnya (`[VERIFIED]`, `[OWNER-SUPPLIED]`, `[ESTIMASI]`).
   - Klaim yang tidak punya bukti wajib diturunkan bahasanya atau dihapus.
3. **Penyusunan Draf Berbasis Kontras Konkret:**
   - Ganti kata sifat kosong ("sangat cepat", "super canggih") dengan fakta spesifik ("mendukung 49/49 unit test lokal dan 0-server stdlib").
   - Gunakan kalimat aktif, paragraf pendek (`<= 4` baris untuk kenyamanan baca di HP), dan tabel perbandingan saat menjelaskan trade-off.
4. **Pengungkapan Batasan Secara Jujur (*Honest Disclosure*):**
   - Sertakan 1 bagian khusus untuk batasan nyata dan hal yang *tidak* dilakukan sistem (mis. keterbatasan analisis statis atau fitur opsional yang butuh API key).
5. **Audit L3 Anti-Hype & Anti-Klaim Kosong:**
   - Jalankan `claim_citation_linter.py --mode general` pada draf akhir dan perbaiki seluruh temuan `SEDANG` (hype/klise) serta tinjau temuan `RINGAN` (angka tanpa tag/sumber).

---

## 3. Daftar Failure Modes & Anti-Patterns Nyata
| Failure Mode | Gejala di Draf | Pencegahan Wajib |
|---|---|---|
| **Hype & Overclaiming** | "Sistem revolusioner 100% aman tanpa celah." | Hapus hiperbola; sebutkan kontrol spesifik + batasannya. |
| **Angka Yatim (*Orphan Metrics*)** | "Menghemat waktu 70% dan biaya Rp50 juta." tanpa sumber. | Tambahkan sumber uji/referensi atau tandai `[ESTIMASI]` + asumsi. |
| **Menyamarkan Status Bukti** | Pengujian internal pemilik ditulis seolah audit independen publik. | Bedakan tegas `[VERIFIED]` (publik/reproducible) vs `[OWNER-SUPPLIED]`. |
| **Klise Pembuka AI** | "Di era digital yang serba cepat, AI menjadi sangat penting..." | Hapus paragraf pembuka; mulai langsung dari masalah/kesimpulan inti. |
| **Dinding Teks** | Paragraf 10+ baris tanpa subjudul atau poin. | Pecah ke paragraf `<= 4` baris, daftar bernomor, atau tabel ringkas. |

---

## 4. Rubric Pass/Fail Terukur
| Dimensi | PASS | FAIL (Wajib Revisi) |
|---|---|---|
| **BLUF & Struktur** | Pesan inti terbaca di 3 baris pertama; struktur sesuai audiens. | Inti pesan baru muncul di akhir tulisan. |
| **Integritas Klaim** | 100% angka/metrik memiliki sumber atau label `[ESTIMASI]`/`[OWNER-SUPPLIED]`. | Ada metrik meyakinkan tanpa sumber maupun label ketidakpastian. |
| **Anti-Hype & Klise** | 0 temuan `SEDANG` pada `claim_citation_linter.py`. | Mengandung frasa hiperbolis atau pembuka klise. |
| **Kejujuran Batasan** | Keterbatasan utama sistem diungkapkan eksplisit & proporsional. | Hanya menampilkan keunggulan dan menyembunyikan batasan. |
| **Keterbacaan Mobile** | Paragraf ringkas, kontras konkret, bebas jargon tak perlu. | Tembok teks panjang atau jargon tanpa penjelasan. |

---

## 5. Verifier Eksternal (L3) & Fallback Mobile
- **Di lingkungan *executable* (Antigravity / CI / CLI):**
  ```bash
  python3 scripts/verifiers/claim_citation_linter.py --input <path_doc.md> --mode general
  ```
  Untuk keluaran mesin: tambahkan `--json`.
- **Konektor GitHub Non-Shell / *Python Sandbox* & *Fallback Read-Only*:**
  Jika *Python Sandbox* tersedia, ambil source persis `scripts/verifiers/claim_citation_linter.py` dari `ach-santosi/OTAK-AI@<brain_version/SHA>` via konektor GitHub, simpan ke sandbox bersama draf dokumen, jalankan `--mode general`, lalu laporkan **`EXECUTED (L3 @ <ref/SHA>)`**. Jika skrip tidak tersedia/tidak dijalankan, laporkan **`MANUAL REVIEW ([BELUM DIEKSEKUSI AUDITOR])`** dan lakukan sapuan cepat 3 langkah: (1) hapus kata hiperbolis (`revolusioner`, `dijamin`, `pasti`, `100%`), (2) periksa setiap angka/persen/rupiah apakah punya sumber atau tag `[ESTIMASI]`, (3) pastikan ada bagian singkat "Batasan Nyata" pada dokumen rilis/proposal.
