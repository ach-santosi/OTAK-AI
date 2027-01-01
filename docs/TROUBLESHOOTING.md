# Panduan Troubleshooting — OTAK-AI

Gunakan daftar ini untuk mendiagnosis dan memperbaiki masalah yang paling sering muncul saat instalasi, sinkronisasi GitHub Actions, penulisan delta, atau pemakaian harian.

---

## A. Masalah GitHub Actions (`brain-sync.yml` & `template-sync.yml`)

| Gejala / Pesan Error | Penyebab Utama | Cara Memperbaiki |
| :--- | :--- | :--- |
| `Permission to <USER>/<repo>.git denied` atau `403` saat step commit/push | Izin *Workflow permissions* masih `Read repository contents` | Masuk ke **Settings → Actions → General → Workflow permissions** di repo privat Anda → pilih **Read and write permissions** → **Save**, lalu jalankan ulang (*Re-run jobs*). |
| `refusing to allow a GitHub App to create or update workflow` | `GITHUB_TOKEN` default tidak diizinkan mengubah file di `.github/workflows/` | Pada `rw-template-sync.yml`, biarkan default `--skip-workflows` (aman untuk `AGENTS.md` & indeks), atau pasang secret opsional `workflow_token` ber-scope `workflows: write` jika ingin memperbarui file workflow otomatis. |
| Push ke `.ai/inbox/*.json` tidak memicu `OTAK-AI Memory Sync` | File tidak berada di `.ai/inbox/*.json`, ekstensi bukan `.json`, atau pesan commit mengandung `[skip memory-sync]` | Pastikan path tepat `.ai/inbox/<delta_id>.json` di branch `main`/`master` dan pesan commit tidak memuat `[skip memory-sync]`. Anda juga bisa memicu manual dari tab **Actions → OTAK-AI Memory Sync → Run workflow**. |
| `Unable to resolve action ach-santosi/OTAK-AI/.../@v1` | Tag `v1` belum dirilis (saat masa pengujian pra-rilis) atau salah ketik `brain_ref` | Ganti `uses:` dan `brain_ref:` di `.github/workflows/brain-sync.yml` serta `brain_version` di `.ai/config.json` ke **commit SHA 40-karakter penuh** terbaru dari `ach-santosi/OTAK-AI` `main` (atau `@v1` setelah rilis publik terbit). |

---

## B. Error Validasi Delta & Memori (`emit_delta.py` / `merge_delta.py`)

| Gejala / Pesan Error | Penyebab Utama | Cara Memperbaiki |
| :--- | :--- | :--- |
| `delta_id does not match pattern` | Format nama/ID delta salah | Gunakan pola tepat `YYYYMMDD-HHMMSS-<platform>-<id>` dengan `<id>` minimal 4 karakter huruf kecil/angka (contoh: `20270101-120000-chatgpt-d001`). |
| `session_id does not match pattern` | Format sesi bukan `S` + 2 digit+ | Gunakan format `S01`, `S02`, `S10` (bukan `session-1` atau `1`). |
| Error **Anti-MIST** saat menambah `facts` | Mengisi `epistemic_status: "verified"` memakai ID `HYP-xxx` (atau sebaliknya `FCT-xxx` dengan `"hypothesis"`), atau `verified` tanpa `source` / `verified_at` | Untuk fakta terverifikasi: gunakan ID `FCT-xxx`, `epistemic_status: "verified"`, wajib isi `source` + `verified_at` (`YYYY-MM-DD`) + `ttl_days`. Untuk opini/dugaan: gunakan ID `HYP-xxx` dan `epistemic_status: "hypothesis"`. |
| Error **No Re-litigation Gate** saat `decisions.supersede` | Mencoba mengganti keputusan `REJECTED` tanpa menyertakan `reopen_evidence` | Sertakan field `reopen_evidence` (minimal 5 karakter) yang membuktikan `reopen_condition` dari keputusan lama benar-benar terpenuhi. |
| `FAIL: DASHBOARD.md is missing or out of sync` | File memori atau `.ai/config.json` diubah manual tanpa merakit ulang `DASHBOARD.md` dan `.ai/memory/search/` | Jalankan `python3 /path/ke/OTAK-AI/scripts/build_dashboard.py --workspace /path/ke/repo-proyek`, atau picu manual **Actions → OTAK-AI Memory Sync → Run workflow**. |
| Error `Symlink ancestor detected` atau `config.json` ditolak (`fail-closed`) | Ada symlink di jalur workspace atau `.ai/config.json` rusak/tidak valid skema | Pastikan direktori workspace bukan symlink dan periksa validitas JSON `.ai/config.json` sesuai `registry/schemas/config.schema.json`. |

---

## C. Masalah Perilaku AI di Chat (Antigravity / ChatGPT / Claude)

| Gejala | Penyebab Utama | Cara Memperbaiki |
| :--- | :--- | :--- |
| AI tidak menampilkan baris bukti `Memori: ... \| Tier: ... \| Skill: ...` | AI belum memuat `DASHBOARD.md` atau *Project Instructions* belum terpasang | Ingatkan singkat: *"Jalankan startup wajib: baca `dist/CORE_BUNDLE.md` dan `DASHBOARD.md` dulu."* Di ChatGPT/Claude, pastikan blok `bootstrap/project-instruction.md` sudah ditempel dan `<USER>/<REPO-PROYEK>` sudah diganti. |
| ChatGPT/Claude malah mencetak blok JSON manual padahal konektor GitHub Anda *read-write* | Memakai salinan lama `project-instruction.md` / `AGENTS.md`, atau AI mengira konektor *read-only* | Perbarui *Project Instructions* dari versi terbaru [`bootstrap/project-instruction.md`](../bootstrap/project-instruction.md), lalu tegaskan: *"Konektor GitHub saya read-write — langsung tulis dan push file delta ke `.ai/inbox/`."* |
| AI mulai berputar-putar atau lupa aturan di obrolan yang sangat panjang | Konteks chat sudah terlalu penuh (*Compaction Cliff*) | Ketik **`HANDOVER`** untuk menyimpan ringkasan sesi ke `.ai/sessions/archive.md`, tunggu CI hijau, lalu pindah ke **chat baru**. |
| `query_memory.py` tidak menemukan catatan lama | Istilah pencarian berbeda dari isi/tag catatan atau graf butuh 2 hop | Coba tambah `--hops 2`, hapus filter `--track`/`--types` yang terlalu sempit, atau periksa `.ai/memory/search/catalog.json`. Untuk delta berikutnya, selalu isi 3–5 `tags` bilingual (ID/EN). |
| Di Antigravity, aturan terasa bentrok dengan proyek lain | Ada lebih dari 1 repo ber-`AGENTS.md` yang saling bertabrakan di Project yang sama | Isolasi Project harian Anda agar **hanya** memasang `ach-santosi/OTAK-AI` dan `<USER>/<repo-proyek>`. |

---

## D. Masalah L3 Verifiers

- **`evidence_audit.py --verify-urls` memblokir URL lokal/IP privat (`127.0.0.1`, `10.x.x.x`, dll.):**
  Ini **bukan bug**, melainkan perlindungan anti-SSRF yang sengaja memblokir alamat non-publik, port selain `80`/`443`, dan redirect ke jaringan internal.
- **`security_hygiene_audit.py --with-external` melaporkan `ruff`/`bandit` tidak terpasang:**
  Pemeriksaan stdlib AST & workflow tetap berjalan normal; flag `--with-external` hanya menjalankan `ruff`/`bandit` tambahan bila keduanya sudah terinstal di lingkungan lokal Anda.

---

## E. Perintah Diagnostik Cepat (Copy-Paste)

Jalankan perintah ini di lingkungan shell (Antigravity / terminal) untuk memeriksa kesehatan `repo-proyek` Anda dalam 5 detik:

```bash
# 1. Validasi penuh workspace (config, skema memori, indeks pencarian, DASHBOARD.md)
python3 /path/ke/OTAK-AI/scripts/validate_workspace.py --workspace /path/ke/repo-proyek

# 2. Bangun ulang DASHBOARD.md & .ai/memory/search/ jika tidak sinkron
python3 /path/ke/OTAK-AI/scripts/build_dashboard.py --workspace /path/ke/repo-proyek

# 3. Cek kesehatan bukti & fakta yang mendekati kedaluwarsa (TTL)
python3 /path/ke/OTAK-AI/scripts/verifiers/evidence_audit.py --workspace /path/ke/repo-proyek

# 4. Uji pencarian memori lokal
python3 /path/ke/OTAK-AI/scripts/query_memory.py --workspace /path/ke/repo-proyek --q "CON" --hops 1
```
