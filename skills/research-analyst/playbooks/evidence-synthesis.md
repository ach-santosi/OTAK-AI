# PLAYBOOK L2: Deep Evidence Synthesis & Objective Benchmarking

> **Playbook ID:** `evidence-synthesis` | **Parent Skill:** `research-analyst` | **Verifier L3:** `scripts/verifiers/evidence_audit.py`
> **Muat On-Demand:** Aktifkan hanya 1 playbook per tugas saat membandingkan teknologi/vendor/arsitektur, mensintesis literatur terbaru, atau memverifikasi klaim kritis berisiko tinggi.

## 1. Pemicu & Standar Bukti Minimum
- **Pemicu:** *evidence synthesis*, *deep comparison*, *benchmark*, *literature review*, *fact-check*, *vendor evaluation*, *state of the art*, *evaluasi objektif*.
- **Hierarki Bukti 5 Tingkat (Wajib Dilabeli pada Sumber):**
  - **Tier S (Terkuat):** Pengukuran langsung, eksekusi kode/benchmark reproduksibel, atau inspeksi langsung kode sumber.
  - **Tier A:** Dokumentasi teknis resmi, RFC, spesifikasi protokol, changelog resmi, atau laporan keuangan/regulasi primer.
  - **Tier B:** Makalah *peer-reviewed* / arXiv dengan metodologi, dataset, dan batasan eksperimen terbuka.
  - **Tier C:** Artikel engineering/post-mortem pihak ketiga dengan data terukur (wajib triangulasi sebelum `[VERIFIED]`).
  - **Tier D (Dilarang untuk `[VERIFIED]`):** Opini medsos, halaman marketing tanpa angka uji, rumor, atau ingatan model tanpa sumber terbaca -> wajib karantina sebagai `hypothesis`.

## 2. Alur Diagnostik Senior (Langkah demi Langkah)
1. **Kunci Pertanyaan & Matriks Dimensi (3–5 Kriteria Terukur):**
   - Definisikan bobot keputusan sebelum membaca sumber (mis. latensi nyata, total biaya kepemilikan, batas kuota/rate limit, lock-in vendor, kompleksitas operasi mobile).
2. **Audit Memori Dulu (Anti-Putar & Anti-Kedaluwarsa):**
   - Cari fakta/keputusan terkait lewat `scripts/query_memory.py` (atau `.ai/memory/search/catalog.json`).
   - Cek apakah ada opsi `[REJECTED]` yang sudah dikunci atau fakta `[VERIFIED]` yang TTL-nya sudah kedaluwarsa.
3. **Pencarian Primer + *Disconfirming Search* (Wajib Anti-Bias):**
   - Kumpulkan sumber Tier S/A/B untuk setiap opsi.
   - **Wajib cari minimal 1 bukti penyangkal (*disconfirming evidence*):** isu GitHub terbuka, batas kuota tersembunyi, kasus gagal produksi, atau syarat harga tersembunyi pada opsi yang paling disukai pengguna.
4. **Steelmanning & Kalibrasi Konteks:**
   - Sajikan argumen terkuat setiap opsi sebelum mengkritiknya.
   - Hindari "pemenang absolut"; rumuskan kondisi batas: *"Opsi X menang jika [syarat terukur], tetapi kalah dari Opsi Y jika [syarat terukur]"*.
5. **Kalibrasi TTL Fakta (Write-Time Hygiene):**
   - Harga/kuota/fitur platform AI: `ttl_days: 30–60`.
   - Versi library/API/benchmark: `ttl_days: 90–180`.
   - Prinsip protokol/standar stabil (RFC, perilaku OS): `ttl_days: 365`.
   - Sertakan 3–5 `tags` konseptual (ID+EN) & `links` saat menulis delta memori.

## 3. Daftar Failure Modes & Anti-Patterns Nyata
| Failure Mode | Gejala di Output AI | Koreksi Wajib |
| :--- | :--- | :--- |
| **Cherry-Picking** | Hanya mengutip blog yang memuji opsi favorit pengguna | Wajib sertakan temuan dari *Disconfirming Search* |
| **Benchmark Illusion** | Mengutip skor benchmark vendor (Tier D) seolah setara kinerja dunia nyata | Pisahkan benchmark sintetis vendor vs uji independen; tandai `[ESTIMASI]` |
| **Stale Fact Blending** | Mencampur batas kuota/harga tahun lalu dengan kondisi hari ini tanpa tanggal | Wajib cantumkan tanggal publikasi sumber & `ttl_days` |
| **False Equivalence** | Menyamakan bobot opini 1 blog dengan dokumentasi resmi / hasil uji langsung | Urutkan dan boboti kesimpulan berdasarkan Hierarki Bukti Tier S–D |
| **Hidden Assumption** | Menyimpulkan "Opsi A lebih murah" tanpa menyebut skala beban (10 vs 100.000 req) | Nyatakan rentang skala dan titik silang (*crossover point*) |

## 4. Rubric Pass/Fail Terukur
Sebuah laporan riset spesialis dinyatakan **PASS** hanya jika:
- [ ] **Sumber Primer Terverifikasi:** Setiap klaim `[VERIFIED]` merujuk ke sumber Tier S/A/B (atau >=2 sumber Tier C) beserta tanggal.
- [ ] **Counter-Evidence Ada:** Minimal 1 keterbatasan/risiko nyata ditemukan untuk opsi teratas lewat pencarian penyangkal.
- [ ] **Separasi Epistemik Bersih:** 0 sel tabel mencampur `[VERIFIED]` dengan `[ESTIMASI]` / `[BELUM TERBUKTI]`.
- [ ] **Trade-Off Bersyarat:** Rekomendasi menyebutkan kondisi konkret kapan keputusan harus dibalik (*reopen_condition*).
- [ ] **Delta Memori Siap Retrieval:** Fakta baru dilengkapi `ttl_days` terkalibrasi + `tags` (3–5 kata kunci) + `links`.

## 5. Verifier Eksternal (L3) & Fallback Mobile
- **Di Antigravity / CLI (Wajib Jalankan untuk Audit Memori Riset):**
  ```bash
  python3 scripts/verifiers/evidence_audit.py --workspace <path_repo_proyek> --as-of YYYY-MM-DD
  ```
  Laporkan jumlah fakta `expired`, `weak_sources`, dan `tag_coverage_pct`; buat delta `facts.refresh` bila ada fakta kunci kedaluwarsa.
- **Konektor GitHub *Read-Write* (ChatGPT/Claude Web & Mobile) & *Fallback Read-Only*:**
  - Jika *Python Sandbox* tersedia dan source persis `scripts/verifiers/evidence_audit.py` (`@<brain_version/SHA>`) beserta file `.ai/memory/facts.json` disalin ke sandbox, jalankan lalu laporkan status **`EXECUTED (L3 @ <ref/SHA>)`**. Jika tidak dijalankan, laporkan **`MANUAL REVIEW ([BELUM DIEKSEKUSI AUDITOR])`** dan terapkan seluruh 5 butir *Rubric Pass/Fail* secara manual.
  - Untuk menyimpan delta (`source`, `verified_at`, `ttl_days`, `tags`, `links`): cek izin konektor dulu — jika `contents: write` aktif, **tulis & push langsung** ke `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` dan sertakan **commit SHA** sebagai bukti berhasil; cetak blok **"DELTA MEMORI SIAP SIMPAN"** jika konektor *read-only* atau izin tulis gagal.
