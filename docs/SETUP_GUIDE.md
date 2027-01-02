# Panduan Instalasi Lengkap — OTAK-AI

Panduan langkah demi langkah ini membawa Anda dari **nol sampai siap dipakai harian** di **Antigravity**, **ChatGPT (Web & Mobile)**, dan **Claude (Web & Mobile)** tanpa server tambahan dan tanpa API key berbayar.

> **Kunci Arsitektur 2 Repositori (Wajib Dipahami dalam 30 Detik):**
> 1. **`ach-santosi/OTAK-AI` (Publik — Baca Saja):** Berisi aturan inti, 7 skill spesialis, 7 playbook senior, 4 verifier Python, dan workflow otomatis. **Tidak menyimpan data pribadi siapa pun.**
> 2. **`<USER>/<repo-proyek>` (Privat — Milik Anda):** Repositori pribadi tempat seluruh memori, keputusan, profil, pelajaran AI, dan track kerja Anda tersimpan.

---

## Prasyarat

- Akun **GitHub** (gratis sudah cukup).
- Minimal satu platform AI pilihan Anda:
  - **Antigravity** (Web / Mobile / Desktop) dengan plugin GitHub terhubung, **atau**
  - **ChatGPT** (Web / iPhone / iPad — Free maupun Plus/Pro) dengan konektor GitHub aktif, **atau**
  - **Claude** (Web / iPhone / iPad — Free maupun Pro/Max) dengan konektor/MCP GitHub aktif.

---

## Langkah 1 — Buat `repo-proyek` Privat & Atur Izin GitHub Actions

1. Buka GitHub → klik **New Repository**.
2. Isi nama repositori, misalnya: `otak-pribadi` (bebas).
3. Pilih visibilitas: **Private** *(wajib privat agar data Anda aman)*.
4. Centang **Add a README file** agar cabang `main` langsung terbentuk, lalu klik **Create repository**.
5. **Wajib — Aktifkan Izin Tulis GitHub Actions:**
   - Masuk ke repositori baru Anda → tab **Settings** → **Actions** → **General**.
   - Gulir ke bagian **Workflow permissions**.
   - Pilih **Read and write permissions** → klik **Save**.
   *(Tanpa langkah ini, workflow `brain-sync.yml` tidak bisa meng-commit hasil penggabungan memori & `DASHBOARD.md` otomatis).*

---

## Langkah 2 — Inisialisasi Struktur `repo-proyek`

Pilih **salah satu** dari 3 jalur di bawah sesuai perangkat Anda:

### Jalur A — Lewat Antigravity (Paling Praktis, Tanpa Laptop)
1. Buat **Project** baru di Antigravity (mis. `Asisten Pribadi`).
2. Pasang **2 GitHub Repository** sebagai Project Resources:
   - `ach-santosi/OTAK-AI`
   - `<USER>/<repo-proyek>` *(repo privat yang baru Anda buat)*
3. Buka chat baru di Project tersebut lalu kirim prompt ini *(ganti `<GITHUB_HANDLE_ANDA>` dan `<repo-proyek>`)*:
   ```text
   Inisialisasi repositori privat saya <GITHUB_HANDLE_ANDA>/<repo-proyek> memakai
   scripts/sync_template.py dari ach-santosi/OTAK-AI dengan mode init,
   owner <GITHUB_HANDLE_ANDA>, language id, timezone Asia/Jakarta.
   Setelah selesai, jalankan validate_workspace.py, lalu commit dan push ke main.
   ```
4. Tunggu beberapa detik hingga commit masuk ke GitHub.

### Jalur B — Lewat ChatGPT atau Claude dengan Konektor GitHub *Read-Write* (HP / Web)
Jika konektor GitHub pada akun & perangkat Anda memiliki izin tulis (`contents: write`) ke `<USER>/<repo-proyek>`, Anda bisa menginisialisasi langsung tanpa terminal:
1. Hubungkan konektor GitHub ke akun Anda, lalu pastikan konektor aktif dan memiliki izin **`contents: write`** ke `<USER>/<repo-proyek>` *(ketersediaan izin tulis dan izin PR/merge bergantung pada konfigurasi konektor/platform yang aktif; jika ternyata hanya read-only, gunakan Jalur A atau Jalur C)*.
2. Kirim prompt ini di chat *(ganti `<GITHUB_HANDLE_ANDA>` dan `<repo-proyek>`)*:
   ```text
   Periksa dulu kemampuan aktual konektor GitHub saya pada <GITHUB_HANDLE_ANDA>/<repo-proyek>.
   Jika memiliki izin tulis (contents: write), baca seluruh struktur folder templates/user-workspace/
   dari repo publik ach-santosi/OTAK-AI, lalu salin ke root <GITHUB_HANDLE_ANDA>/<repo-proyek> di branch main.
   Ubah "owner_handle" di .ai/config.json menjadi "<GITHUB_HANDLE_ANDA>", pastikan .github/workflows/brain-sync.yml
   dan .github/workflows/template-sync.yml ikut tersalin, lalu sertakan commit SHA sebagai bukti push berhasil.
   ```
3. Cek tab **Actions** di GitHub untuk memastikan workflow `OTAK-AI Memory Sync` dan `OTAK-AI Template Upgrade` sudah terdaftar.

### Jalur C — Lewat Terminal / Laptop (CLI)
```bash
git clone https://github.com/ach-santosi/OTAK-AI.git /tmp/OTAK-AI
git clone https://github.com/<USER>/<repo-proyek>.git ~/otak-pribadi

python3 /tmp/OTAK-AI/scripts/sync_template.py \
  --mode init \
  --target ~/otak-pribadi \
  --owner <GITHUB_HANDLE_ANDA> \
  --language id \
  --timezone Asia/Jakarta

python3 /tmp/OTAK-AI/scripts/validate_workspace.py --workspace ~/otak-pribadi

cd ~/otak-pribadi
git add -A
git commit -m "chore: initialize OTAK-AI workspace"
git push origin main
```

> **Catatan Pin Versi (`brain_version`):**
> - Untuk pemakaian stabil setelah rilis publik `v1.0.0`, biarkan nilai default `"v1"` di `.ai/config.json`, `.github/workflows/brain-sync.yml`, dan `.github/workflows/template-sync.yml`.
> - Jika Anda menguji versi pra-rilis (*dogfooding* sebelum tag `v1` terbit), pin ketiganya ke **commit SHA 40-karakter penuh** dari branch `main` `ach-santosi/OTAK-AI`.

---

## Langkah 3 — Sambungkan ke Platform AI Pilihan Anda

Anda bebas memakai **satu platform saja** atau **ketiganya sekaligus** — semuanya berbagi memori yang sama di `<USER>/<repo-proyek>`.

### Opsi 1 — Antigravity (Rekomendasi Utama untuk Kerja Teknis & Harian)
1. Buka **Project** yang memasang **tepat 2 repo**:
   - `ach-santosi/OTAK-AI`
   - `<USER>/<repo-proyek>`
2. **Selesai.** Anda tidak perlu menyalin *Project Instructions* karena Antigravity otomatis memuat `AGENTS.md` dari root `<USER>/<repo-proyek>`.
3. *Tips:* Hindari memasang repo lain yang juga memiliki `AGENTS.md` berbeda ke dalam Project yang sama agar aturan tidak saling tumpang tindih.

### Opsi 2 — ChatGPT Projects (Web, iPhone, iPad — Free & Berbayar)
1. Buat **Project** baru di ChatGPT (mis. `OTAK-AI`).
2. Buka [`bootstrap/project-instruction.md`](../bootstrap/project-instruction.md) dan salin seluruh isi blok ` ```markdown ... ``` ` (`<= 1.800` karakter).
3. Tempel ke kolom **Project Instructions**, lalu ganti `<USER>/<REPO-PROYEK>` dengan nama repo privat Anda (contoh: `budi/otak-pribadi`).
4. Aktifkan **konektor GitHub** pada sesi/Project tersebut.
5. **Pemeriksaan Kemampuan & Cara Kerja:** Di sesi pertama, AI wajib mengecek izin aktual konektor sebelum memilih mode tulis:
   - Jika izin **`contents: write`** aktif: AI langsung menulis & push file `.ai/inbox/*.json` ke GitHub lalu wajib menyertakan **commit SHA / URL file** sebagai bukti penyimpanan berhasil.
   - Izin **buat/merge PR** bersifat terpisah dari `contents: write` (bergantung pada konfigurasi konektor/platform aktif); jika izin PR/merge tidak tersedia, lakukan merge PR Tier 3 langsung di aplikasi GitHub mobile/web.
   - Jika konektor ternyata hanya **read-only**, AI otomatis turun ke *Fallback Read-Only* dan mencetak blok **"DELTA MEMORI SIAP SIMPAN"**.

### Opsi 3 — Claude Projects (Web, iPhone, iPad — Free & Berbayar)
1. Buat **Project** baru di Claude (mis. `OTAK-AI`).
2. Salin isi blok ` ```markdown ... ``` ` dari [`bootstrap/project-instruction.md`](../bootstrap/project-instruction.md) ke **Project Instructions**, lalu ganti `<USER>/<REPO-PROYEK>` dengan repo privat Anda.
3. Hubungkan **konektor/MCP GitHub** dengan izin baca & tulis (`contents: write`) ke repo privat Anda.
4. **Pemeriksaan Kemampuan & Cara Kerja:** Sama seperti Opsi 2 — Claude mengecek izin aktual konektor terlebih dahulu, menulis & push `.ai/inbox/*.json` beserta bukti commit SHA bila `contents: write` aktif (PR/merge hanya bila izin PR tersedia), atau turun ke *Fallback Read-Only* bila izin tulis tidak aktif.

---

## Langkah 4 — Personalisasi Awal (`PROFILE.md` & Aturan Tetap)

Sebelum mulai kerja berat, buka file `PROFILE.md` di `<USER>/<repo-proyek>` (bisa langsung diedit di aplikasi GitHub mobile/web) dan isi:
- **Nama / Panggilan:** cara Anda ingin disapa.
- **Bahasa Utama:** mis. Indonesia (istilah teknis Inggris dipertahankan).
- **Perangkat Dominan:** mis. iPhone/iPad + sesekali laptop.
- **Gaya Respons:** mis. padat, tabel ringkas, pilihan bernomor `1A / 1B / 1C`.
- **Fokus Domain Utama:** mis. operasional bisnis, riset pasar, dan arsitektur aplikasi.

> **Penting:** Preferensi di `PROFILE.md` berada di prioritas terbawah. Jika Anda punya **aturan keras yang tidak boleh dilanggar atau dirangkum AI** (contoh: *"Jangan pernah rekomendasikan layanan berbayar di atas \$20/bulan"*), mintalah AI menyimpannya sebagai **`CON-xxx`** (`constraints.json`), bukan di `PROFILE.md`.

---

## Langkah 5 — *Smoke Test* (Uji Instalasi 2 Menit)

Buka **chat baru** di Project yang baru Anda siapkan, lalu kirim pesan ini:

```text
Halo, lakukan startup wajib. Cek status memori workspace saya, lalu simpan
1 aturan tetap baru CON-002 (scope: global): "Selalu tampilkan estimasi biaya
bulanan sebelum merekomendasikan tools baru." Setelah itu push delta ke repo.
```

### Checklist 4 Tanda Instalasi Berhasil (`[VERIFIED]`)
1. **Baris Bukti Startup Muncul:** Baris pertama jawaban AI berformat:
   `Memori: Sync | Tier: 1 | Skill: executive-ops` *(atau skill relevan lain)*.
2. **File Delta Masuk ke `.ai/inbox/`:** AI membuat 1 file baru `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` dan meng-push-nya (di Antigravity lewat `emit_delta.py`; di ChatGPT/Claude langsung via konektor GitHub *read-write*).
3. **GitHub Actions Hijau:** Buka tab **Actions** di `<USER>/<repo-proyek>` → workflow **OTAK-AI Memory Sync** selesai hijau (`success`) dalam ~10–20 detik.
4. **Dashboard Otomatis Terbarui:**
   - File delta berpindah otomatis ke `.ai/inbox/processed/`.
   - `DASHBOARD.md` kini menampilkan **`CON-002`** secara verbatim di bagian *Pinned Constraints*.

Jika salah satu dari 4 tanda di atas gagal, lihat [`docs/TROUBLESHOOTING.md`](TROUBLESHOOTING.md).

---

## Langkah Berikutnya
Lanjutkan ke [`docs/DAILY_WORKFLOW.md`](DAILY_WORKFLOW.md) untuk mempelajari contoh prompt harian, 7 skill spesialis, cara kerja `HANDOVER`, pencarian memori skala besar, dan upgrade template otomatis.
