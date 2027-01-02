# PLAYBOOK L2: Tier 3 Adversarial Audit & Release Readiness Gate

> **Playbook ID:** `tier3-adversarial-audit` | **Parent Skill:** `critical-auditor` | **Verifier L3:** `scripts/verifiers/security_hygiene_audit.py`
> **Muat On-Demand:** Aktifkan hanya 1 playbook per tugas saat mengaudit PR kritis, rilis publik/tag, perubahan kontrak skema, atau keputusan berisiko tinggi pada sesi baru bersih (*fresh-context*).

## 1. Pemicu & Standar Bukti Minimum
- **Pemicu:** *tier 3 audit*, *release gate*, *pre-release audit*, *adversarial review*, *red team PR*, *audit rilis*, *sign-off*.
- **Standar Bukti Minimum:**
  1. **Zero-Trust terhadap Klaim Pembuat:** Setiap klaim *"semua test lulus"*, *"aman dari crash"*, atau *"0 data bocor"* dianggap `[BELUM TERBUKTI]` sampai diverifikasi langsung di kode, log CI, atau hasil eksekusi aktual.
  2. **Konteks Bersih:** Jangan membaca narasi pembelaan pembuat sebelum selesai memeriksa artefak & diff aktual.
  3. **Bukti Lokasi Tepat:** Setiap temuan wajib memuat `file:baris` (atau ID entri memori), bukti reproduksi/kode, dampak nyata, dan perbaikan terukur.

## 2. Alur Diagnostik Senior (Langkah demi Langkah)
Jalankan **Audit 6 Dimensi** berikut secara berurutan:
1. **Dimensi 1 — Integritas Kontrak & Skema:**
   - Cocokkan dokumen spesifikasi/JSON Schema vs validator kode vs implementasi runtime. Cari *schema drift* (field diizinkan di skema tapi ditolak validator, atau sebaliknya).
2. **Dimensi 2 — Keamanan Memori & Kepatuhan Guardrails:**
   - Cek kepatuhan terhadap semua `CON-xxx` aktif (verbatim), `DEC-xxx [REJECTED]` (tidak dibuka diam-diam tanpa `reopen_evidence`), dan Anti-MIST (`facts.json` bebas sumber opini).
3. **Dimensi 3 — Concurrency, Atomicity & Crash Recovery:**
   - Simulasikan secara analitis atau lewat test: *apa yang terjadi jika proses mati di tengah operasi? Apa yang terjadi jika 2 job berjalan paralel? Apakah replay 2x menyebabkan duplikasi?*
4. **Dimensi 4 — Keamanan, Secret & Supply Chain:**
   - Jalankan `security_hygiene_audit.py`; cek hak akses token minimum, isolasi fork PR, path traversal, & zero user data di repo publik.
5. **Dimensi 5 — Rekonsiliasi Klaim vs Bukti Uji (*Claim-to-Proof Audit*):**
   - Bandingkan klaim di README / Release Notes / PR description terhadap bukti uji aktual. Klaim yang melampaui ruang lingkup uji (mis. mengklaim *"teruji lintas model"* padahal hanya diuji di 1 platform) minimal berstatus **`SEDANG`** (atau **`KRITIS`** jika menyesatkan keamanan/durabilitas).
6. **Dimensi 6 — Ergonomi Mobile & Beban Pemeliharaan:**
   - Cek anggaran ukuran (`CORE_BUNDLE.md <= 8 KB`, `DASHBOARD.md <= 100 baris`, `project-instruction.md <= 1.800 kar.`, `skills <= 150 baris`, `playbooks <= 220 baris`) serta degradasi mulus di konektor *read-only*.

## 3. Daftar Failure Modes & Anti-Patterns Nyata
| Failure Mode Auditor | Dampak | Aturan Anti-Bias |
| :--- | :--- | :--- |
| **Rubber-Stamping** | Memberi `LOLOS` cepat karena diff rapi / test terlihat hijau | Wajib uji minimal 3 vektor gagal nyata (*adversarial probing*) sebelum `LOLOS` |
| **Nitpick Inflation** | Memblokir rilis (`KRITIS`) hanya karena gaya penulisan / preferensi nama | `KRITIS` khusus bug fungsional, celah keamanan, korup data, atau pelanggaran kontrak |
| **Self-Correction Blind Spot** | Mengaudit karya sendiri di chat yang sama (64,5% bias konfirmasi) | Wajib peringatkan pengguna & minta sesi baru bersih (*fresh-context*) |
| **Unverifiable Overclaim** | Meloloskan Release Notes yang tidak jujur soal celah pengujian | Wajib tuntut pengungkapan keterbatasan eksplisit (kondisi `READY WITH CONDITIONS`) |

## 4. Rubric Pass/Fail Terukur (Putusan Rilis)
- **`LOLOS` (`READY`):** `KRITIS = 0`, `SEDANG = 0` terbuka, seluruh klaim didukung bukti eksekusi nyata, CI & E2E hijau.
- **`LOLOS BERSYARAT` (`READY WITH CONDITIONS`):** `KRITIS = 0`, seluruh `SEDANG` punya mitigasi atau catatan keterbatasan transparan yang wajib dicantumkan di Release Notes / `decisions.json` (waiver pemilik).
- **`PERLU REVISI` (`BLOCKED`):** `KRITIS >= 1`, atau ada pelanggaran `CON-xxx`/`[REJECTED]`, atau bukti uji wajib belum tersedia. Wajib sertakan daftar perbaikan bernomor dan rekam `record_attempt` jika gagal berulang (`batas 2/2`).

## 5. Verifier Eksternal (L3) & Fallback Mobile
- **Di Antigravity / CLI (Wajib Jalankan):**
  ```bash
  python3 scripts/verifiers/security_hygiene_audit.py --target <path_repo>
  python3 scripts/validate_brain.py
  python3 -m unittest discover -s tests -p "test_*.py" -v
  ```
  Sertakan ringkasan hasil aktual (commit SHA, jumlah test lulus, status verifier) sebagai bukti audit.
- **Konektor GitHub Non-Shell (ChatGPT/Claude Web & Mobile) & *Fallback Read-Only*:**
  - Jalankan audit 6 dimensi pada kode/diff/PR yang terbaca melalui `bootstrap/cross-model-audit-prompt.md`, tandai bagian yang belum dapat dieksekusi langsung di shell repo sebagai `[OWNER-SUPPLIED / BELUM DIEKSEKUSI AUDITOR]`, dan tetapkan syarat pengungkapan transparan bila meloloskan bersyarat.
