# PLAYBOOK L2: Architecture, Security & Root-Cause Debugging

> **Playbook ID:** `architecture-security-debug` | **Parent Skill:** `systems-engineer` | **Verifier L3:** `scripts/verifiers/security_hygiene_audit.py`
> **Muat On-Demand:** Aktifkan hanya 1 playbook per tugas saat menangani debugging non-trivial, desain arsitektur/skema, concurrency/crash recovery, atau audit keamanan kode & CI.

## 1. Pemicu & Standar Bukti Minimum
- **Pemicu:** *root cause*, *race condition*, *atomicity*, *WAL*, *security*, *injection*, *migration*, *schema design*, *CI failure*, *refactor berisiko*, *concurrency*.
- **Standar Bukti Minimum:**
  1. Reproduksi deterministik (perintah + error aktual/traceback atau kasus gagal terisolasi) sebelum menulis tambalan.
  2. Lokasi pasti (`file:baris`) dan invarian sistem yang dilanggar.
  3. Hasil eksekusi nyata pasca-perbaikan (unit test baru yang gagal sebelum fix & lulus setelah fix + output `security_hygiene_audit.py`).

## 2. Alur Diagnostik Senior (Langkah demi Langkah)
1. **Kunci Kontrak & Invarian State:**
   - Identifikasi sumber kebenaran (*source of truth*), batas atomisitas (1 file vs multi-file), idempotensi, dan urutan eksekusi konkuren (*read-modify-write* race).
2. **Isolasi Akar Masalah (*Binary Search Hypothesis*):**
   - Formulasi maksimal 1 hipotesis teruji per iterasi; rekam `hypothesis_hash` di `tried_hypotheses`.
   - Pisahkan gejala permukaan (mis. *file corrupt*) dari mekanisme penyebab (mis. *non-atomic write* + crash antara 2 rename).
3. **Analisis Permukaan Ancaman (Mini-STRIDE + Supply Chain):**
   - **Input & Injection:** Cek *path traversal* (`relative_to`), *command injection* (`shell=False`), *prompt injection* (data pasif), & interpolasi `${{ github.event.* }}` di GitHub Actions `run:`.
   - **AuthZ & Secret Hygiene:** *Least privilege* token (`permissions:`), isolasi PR fork (`pull_request_target` dilarang), 0 secret mentah.
   - **Dependensi:** Pin versi semver/SHA (dilarang `@latest` pada workflow).
4. **Rancang Perbaikan Minimal & *Reversible*:**
   - Utamakan desain deterministik stdlib/tanpa dependensi baru bila cukup.
   - Siapkan jalur *rollback* konkret (git revert / feature flag / migrasi backward-compatible).
5. **Buktikan dengan Regression Test + Verifier L3:**
   - Tulis test negatif (kasus gagal/crash/input jahat), bukan hanya *happy path*.

## 3. Daftar Failure Modes & Anti-Patterns Nyata
| Kategori | Failure Mode Nyata | Mitigasi Wajib |
| :--- | :--- | :--- |
| **Atomisitas** | Menulis multi-file langsung; crash di tengah menyisakan state korup atau duplikasi append | Gunakan temp file + `fsync` + `os.replace` + Write-Ahead Commit Journal idempoten |
| **Concurrency** | Dua workflow/proses push bersamaan menimpa data (*lost update*) | `concurrency: cancel-in-progress: false` + retry loop `fetch/reset` atau lock eksplisit |
| **Path & Shell** | `Path(base) / untrusted` lolos via `../` atau `subprocess(..., shell=True)` | Validasi `resolved.relative_to(root)` & selalu kirim list argumen (`shell=False`) |
| **Silent Fallback** | `except Exception: pass` atau mengembalikan data kosong diam-diam saat JSON rusak | Fail-fast dengan pesan error eksplisit + jangan modifikasi disk saat validasi gagal |
| **Over-Engineering** | Menambah database/service/framework berat saat file statis + stdlib cukup untuk skala 10x | Uji kelayakan solusi paling sederhana + ukur latensi nyata pada beban target |
| **Loop Tambalan** | Mengubah 1 baris berulang kali tanpa memahami akar masalah (`2/2` gagal) | Hentikan patching -> `ESCALATION_REQUIRED` -> sajikan maks. 3 opsi arsitektur baru |

## 4. Rubric Pass/Fail Terukur
Sebuah solusi teknis dinyatakan **PASS** hanya jika seluruh butir berikut terpenuhi:
- [ ] **Akar Masalah Terbukti:** Ada bukti reproduksi atau kode aktual (`file:baris`), bukan tebakan.
- [ ] **Invarian Terjaga:** Idempoten saat diulang, aman dari crash/concurrency, dan *backward-compatible* (atau migrasi terdokumentasi).
- [ ] **Keamanan Bersih:** `KRITIS = 0` pada `security_hygiene_audit.py` dan 0 secret bocor.
- [ ] **Uji Negatif Ada:** Minimal 1 regression test yang menargetkan tepat kondisi gagal/edge case.
- [ ] **Rollback Jelas:** Cara membatalkan perubahan tertulis dalam 1–2 langkah.

## 5. Verifier Eksternal (L3) & Fallback Mobile
- **Di Antigravity / CLI (Wajib Jalankan):**
  ```bash
  python3 scripts/verifiers/security_hygiene_audit.py --target <path_repo_atau_file>
  ```
  Sertakan jumlah file terpindai, status `KRITIS/SEDANG/RINGAN`, dan hasil unit test aktual di respons.
- **Konektor GitHub Non-Shell (ChatGPT/Claude Web & Mobile) & *Fallback Read-Only*:**
  - Jika *Python Sandbox* tersedia dan source persis `scripts/verifiers/security_hygiene_audit.py` (`@<brain_version/SHA>`) beserta file target disalin ke sandbox, jalankan lalu laporkan **`EXECUTED (L3 @ <ref/SHA>)`**.
  - Jika skrip tidak dieksekusi: laporkan **`MANUAL REVIEW ([BELUM DIEKSEKUSI AUDITOR])`**, periksa manual seluruh 6 kategori tabel *Failure Modes* pada potongan kode/diff yang terbaca, tandai bagian belum teruji sebagai `[BELUM TERBUKTI — PERLU UJI EKSEKUSI]`, dan berikan perintah CLI siap salin untuk pemilik.
