# Panduan Pemakaian Harian & Fitur Lanjutan — OTAK-AI

Setelah instalasi di [`docs/SETUP_GUIDE.md`](SETUP_GUIDE.md) selesai, panduan ini menjelaskan cara memaksimalkan seluruh fitur `OTAK-AI` dalam kerja harian dari **iPhone/iPad maupun Desktop**.

---

## 1. Alur Kerja Harian (Cepat & Mobile-First)

1. **Mulai Chat Baru per Topik/Sesi:**
   Begitu Anda mengirim pesan pertama, AI otomatis membaca `CORE_BUNDLE.md` + `DASHBOARD.md` + `.ai/inbox/` + `PROFILE.md`/`LESSONS.md`, lalu membalas dengan baris bukti:
   `Memori: Sync | Tier: 1 | Skill: executive-ops`
2. **Jawab Klarifikasi dengan Kode Singkat:**
   Saat AI memberi pilihan bernomor (`1A / 1B / 1C`), Anda cukup membalas `1A` atau `1B, 2A` — sangat cepat di layar HP.
3. **Checkpoint Saat Ada Keputusan Penting:**
   Setiap kali muncul keputusan (`CONFIRMED`/`REJECTED`), fakta terverifikasi (`FCT`), aturan keras (`CON`), atau hipotesis (`HYP`), minta AI menulis **1 file delta** ke `.ai/inbox/`. GitHub Actions (`brain-sync.yml`) akan otomatis menggabungkannya dan memperbarui `DASHBOARD.md`.
4. **Tutup Sesi Panjang dengan `HANDOVER`:**
   Saat chat sudah melewati ~15+ balasan atau mulai terasa melambat, cukup ketik:
   ```text
   HANDOVER
   ```
   AI akan meringkas sesi ke 1 delta `archive` (`summary`, `open_items`, `next_step`) dan menyimpannya ke `.ai/sessions/archive.md`. Setelah `brain-sync.yml` hijau, buka **chat baru** agar konteks tetap segar dan tajam.

---

## 2. Perbandingan 3 Mode Runtime (Berbasis GitHub)

Seluruh platform berbagi **arsitektur memori GitHub yang identik** (`Delta Inbox` → CI `brain-sync.yml` → `DASHBOARD.md` + `.ai/memory/search/`). Sebelum memilih mode tulis, AI **wajib mengecek kapabilitas aktual** konektor/runtime yang aktif (jangan mengasumsikan izin tulis atau izin PR/merge tersedia tanpa verifikasi):

| Mode Runtime | Contoh Platform | Tulis & Push Delta | Validasi Keras | Pencarian Memori & L3 Verifier |
| :--- | :--- | :--- | :--- | :--- |
| **1. *Repo-Mounted Shell*** | Antigravity, CLI lokal, Codex/Claude Code | Wajib lewat `scripts/emit_delta.py` → push (+ bukti commit SHA) | **Pra-push** (`emit_delta.py`) + **Saat push** (CI `merge_delta.py`) | Jalankan `query_memory.py` & seluruh 4 L3 Verifier langsung pada seluruh folder repo |
| **2. Konektor GitHub *Read-Write*** (`contents: write`) | ChatGPT & Claude (Web & Mobile, bila izin tulis aktif) | Tulis & push langsung `.ai/inbox/*.json` via konektor + **wajib sertakan bukti commit SHA / URL file** *(izin buat/merge PR bersifat terpisah & tidak diasumsikan universal)* | **Saat push** oleh CI `merge_delta.py` | Baca indeks statis `.ai/memory/search/*.json` via konektor; jalankan L3 Verifier di *Python Sandbox* hanya jika source skrip persis disalin dari `OTAK-AI` (lihat Bagian 7) |
| **3. *Fallback Read-Only*** | Konektor tanpa izin tulis atau gagal push | AI mencetak blok **`DELTA MEMORI SIAP SIMPAN`** untuk Anda salin ke GitHub | **Saat commit** oleh CI `merge_delta.py` | Baca indeks statis `.ai/memory/search/*.json` |

> **Aturan Bukti Simpan:** AI **dilarang mengklaim** delta sudah tersimpan di GitHub sebelum operasi tulis/push mengembalikan konfirmasi berhasil (commit SHA, URL file, atau URL PR). Jika operasi tulis gagal/ditolak izin, wajib langsung turun ke *Fallback Read-Only*.

---

## 3. Memilih 3 Tier Eksekusi (`Tier 1`, `Tier 2`, `Tier 3`)

AI memilih Tier otomatis, namun Anda dapat menimpanya kapan saja dengan menyebut `Tier 1`, `Tier 2`, atau `Tier 3` di prompt.

| Tier | Kapan Dipakai | Contoh Prompt | Verifikasi Wajib |
| :--- | :--- | :--- | :--- |
| **Tier 1 (Fast)** | Triase tugas harian, dikte suara, ringkas rapat, draft pesan cepat | *"Ini dikte tugas hari ini, pilih maks 3 P0 dan lempar sisanya ke Parkir Ide."* | Cek fakta cepat bila ada klaim |
| **Tier 2 (Deep)** | Riset mendalam, analisis bisnis/pricing, spesifikasi produk/PRD, arsitektur & coding | *"Tier 2: Hitung unit economics paket langganan Rp99rb/bln dengan CAC Rp250rb dan churn 8%."* | **Wajib bukti eksternal / L3 Verifier** (dilarang *self-critique* dalam chat yang sama) |
| **Tier 3 (Gate)** | Kode produksi kritis, perubahan kontrak/aturan terkunci, audit pra-rilis | *"Tier 3: Audit PR #12 dengan zero-trust dan berikan putusan READY / CONDITIONAL / BLOCKED."* | Wajib **Audit *Fresh-Context / Cross-Model*** + CI hijau + PR (bila `tier3_require_pr: true`) |

### Cara Menjalankan Audit Tier 3 (*Cross-Model / Fresh-Context*)
1. Buka **sesi chat baru yang benar-benar bersih** (idealnya di model AI berbeda dari pembuat artefak).
2. Salin prompt dari [`bootstrap/cross-model-audit-prompt.md`](../bootstrap/cross-model-audit-prompt.md).
3. Berikan **hanya** link repo/commit SHA/PR + daftar bukti — **jangan** salin narasi pembelaan dari chat pembuat agar auditor tetap objektif.

---

## 4. Katalog 7 Skill Spesialis (3-Lapis: L1 Router → L2 Playbook → L3 Verifier)

AI otomatis memuat **tepat 1 Primary Skill** (+ maks. 2 Secondary Skills yang tidak bentrok di `conflicts_with`). Untuk analisis mendalam, AI memuat maks. **1 L2 Playbook** dan menjalankan **L3 Verifier**.

| Skill ID | Peran | L2 Playbook Senior | L3 Verifier Deterministik | Bentrok Dengan | Contoh Prompt Pemicu |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `executive-ops` | Produktivitas harian mobile, dikte suara, triase `<= 3` P0, `HANDOVER` | `executive-triage-handoff` | `claim_citation_linter.py --mode triage` | `critical-auditor` | *"Rapikan catatan rapat ini, tentukan 3 P0 hari ini."* |
| `research-analyst` | Riset sumber, perbandingan objektif, *fact-checking*, disconfirming search | `evidence-synthesis` | `evidence_audit.py` | *(tidak ada)* | *"Bandingkan 3 opsi database untuk MVP kami lengkap dengan bukti & risiko."* |
| `strategy-business` | Model bisnis, pricing, unit economics, sensitivitas churn × CAC, ROI | `unit-economics-strategy` | `unit_economics_calc.py` | *(tidak ada)* | *"Analisis harga jual & payback period produk kita, jangan hitung mental."* |
| `product-architect` | PRD, MVP scope cut, user flow mobile (3-tap budget), acceptance criteria | `prd-mvp-spec` | `claim_citation_linter.py --mode prd` | *(tidak ada)* | *"Susun PRD MVP fitur checkout dengan scope lock & edge cases."* |
| `systems-engineer` | Arsitektur sistem, coding, debugging akar masalah, CI/CD, keamanan | `architecture-security-debug` | `security_hygiene_audit.py` | *(tidak ada)* | *"Cari root cause race condition ini dan audit hygiene keamanannya."* |
| `critical-auditor` | Audit Tier 3 *zero-trust*, red-teaming asumsi, putusan *Release Gate* | `tier3-adversarial-audit` | `security_hygiene_audit.py` | `writing-comms`, `executive-ops` | *"Red-team rancangan arsitektur ini dan cari semua celah kritisnya."* |
| `writing-comms` | Penulisan BLUF berbasis bukti, README, pitch, proposal, release notes | `evidence-backed-writing` | `claim_citation_linter.py --mode general` | `critical-auditor` | *"Tulis release notes v1 yang padat, bebas hype, dan jujur soal keterbatasan."* |

---

## 5. Mengelola 5 Kategori Memori (Anti-Lupa & Anti-Putar)

Jangan pernah menyuruh AI mengedit langsung `.ai/memory/*.json` atau `DASHBOARD.md`. Seluruh perubahan masuk lewat **1 file delta JSON** di `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json`.

### Ringkasan 5 Kategori Memori
1. **Aturan Keras (`CON-xxx` — `.ai/memory/constraints.json`):** Disimpan verbatim (tidak pernah dirangkum) dan selalu tampil di bagian atas `DASHBOARD.md`. Dinonaktifkan hanya via aksi `revoke` + alasan.
2. **Keputusan (`DEC-xxx` — `.ai/memory/decisions.json`):** Berstatus `CONFIRMED`, `REJECTED` (wajib punya `reopen_condition`), atau `SUPERSEDED`.
   - *No Re-litigation Gate:* Opsi `[REJECTED]` tidak boleh dibahas ulang atau di-`supersede` kecuali Anda membawa bukti baru (`reopen_evidence`) yang memenuhi `reopen_condition`.
3. **Fakta vs Karantina Opini (`FCT-xxx` / `HYP-xxx` — `.ai/memory/facts.json`):**
   - `FCT-xxx` (`epistemic_status: "verified"`): Wajib punya `source`, `verified_at`, dan `ttl_days` (bisa disegarkan via aksi `refresh`).
   - `HYP-xxx` (`epistemic_status: "hypothesis"`): Opini/asumsi yang belum terbukti dikarantina (*Anti-MIST*) agar tidak meracuni objektivitas sesi berikutnya.
4. **Preferensi & Pelajaran (`PROFILE.md` & `LESSONS.md`):**
   - Jika AI mengulangi gaya/kesalahan tertentu, katakan: *"Catat koreksi ini ke LESSONS.md agar tidak terulang."*
5. **Track Kerja & Arsip Sesi (`tracks/<slug>/state.json` & `.ai/sessions/archive.md`):**
   - Anda bisa punya banyak track paralel (mis. `bisnis-q1`, `aplikasi-ios`, `harian`).
   - *Loop Breaker (`2/2`):* Jika perbaikan masalah yang sama (`PROB-xx`) gagal 2 kali atau mengulang `hypothesis_hash` identik, sistem otomatis masuk ke `ESCALATION_REQUIRED` dan memaksa AI menawarkan maks. 3 arah baru.
   - *Auto-Sharding Arsip:* Saat `archive.md` melewati `500` baris, CI otomatis membekukannya ke `archive-part1.md`, `archive-part2.md`, dst. (**tidak pernah menghapus riwayat lama**).

### Contoh File Delta Valid (`.ai/inbox/20270101-120000-chatgpt-d001.json`)
```json
{
  "schema_version": "1.0",
  "delta_id": "20270101-120000-chatgpt-d001",
  "source_platform": "chatgpt",
  "track": "getting-started",
  "session_id": "S01",
  "created_at": "2027-01-01T12:00:00+07:00",
  "operations": [
    {
      "target": "decisions",
      "action": "add",
      "payload": {
        "id": "DEC-001",
        "status": "CONFIRMED",
        "topic": "Gunakan struktur 2 repo untuk memisahkan otak publik dan memori privat",
        "reason": "Menjaga keamanan data pribadi sambil tetap mendapat pembaruan skill otomatis",
        "evidence": ["docs/SETUP_GUIDE.md"],
        "tags": ["arsitektur", "privasi", "two-repo"],
        "links": ["CON-001"]
      }
    }
  ]
}
```

### Menulis Delta via Hard-Gate CLI (Antigravity / Terminal)
```bash
python3 /path/ke/OTAK-AI/scripts/emit_delta.py \
  --workspace /path/ke/repo-proyek \
  --platform antigravity \
  --track getting-started \
  --session S01 \
  --ops-file /tmp/ops.json
```
*(Gunakan flag `--print-only` jika hanya ingin memvalidasi & mencetak blok **"DELTA MEMORI SIAP SIMPAN"** tanpa menulis ke disk).*

---

## 6. Mencari Memori Lama Skala Besar

Saat memori sudah mencapai puluhan keputusan dan ratusan baris arsip:
- **Di Antigravity / CLI:** Jalankan mesin pencarian hibrida (BM25 + sinonim ID↔EN + *fuzzy* + ekspansi graf 1–2 hop):
  ```bash
  python3 /path/ke/OTAK-AI/scripts/query_memory.py \
    --workspace /path/ke/repo-proyek \
    --q "pricing churn" \
    --hops 2 \
    --include-content
  ```
  Filter tambahan yang tersedia: `--track <slug>`, `--tag <tag>`, `--types CON,DEC,FCT,HYP,SESSION`, `--top 8`, `--json`.
- **Di ChatGPT / Claude (Konektor GitHub):** AI cukup membaca indeks statis ringan di `.ai/memory/search/` (`catalog.json`, `inverted_index.json`, `graph.json`, `archive_index.json`) lalu mengambil detail hanya untuk ID yang cocok.

> **Tips Presisi Pencarian:** Biasakan menyertakan **3–5 `tags` bilingual (ID/EN)** dan **`links`** antar ID (mis. `["DEC-001", "CON-001"]`) pada setiap delta baru.

---

## 7. Menjalankan 4 L3 Verifier Secara Langsung & Prosedur *Python Sandbox*

Keempat skrip L3 Verifier ditulis dengan **Python 3 stdlib murni (0 `pip install`)**.

### A. Di Lingkungan *Repo-Mounted Shell* (Antigravity / CLI)
Jalankan langsung dari direktori `OTAK-AI`:
```bash
# 1. Kalkulator Unit Economics & Sensitivitas (Strategy)
python3 scripts/verifiers/unit_economics_calc.py \
  --price 99000 --cogs 15000 --payment-fee-pct 2.5 \
  --cac 250000 --monthly-churn-pct 8 --fixed-monthly-cost 3000000

# 2. Audit Kebersihan Bukti & TTL Fakta (Research; tambah --verify-urls untuk cek HTTP SSRF-guarded)
python3 scripts/verifiers/evidence_audit.py --workspace /path/ke/repo-proyek

# 3. Audit Keamanan Statis & Hygiene Workflow (Systems / Auditor; tambah --with-external untuk ruff/bandit lokal)
python3 scripts/verifiers/security_hygiene_audit.py --target /path/ke/repo-target

# 4. Linter Klaim, Anti-Hype, PRD, & Batas P0 (Product / Writing / Executive Ops)
python3 scripts/verifiers/claim_citation_linter.py --input /path/ke/dokumen.md --mode prd
```

### B. Prosedur Wajib di *Python Sandbox* (ChatGPT / Non-Shell)
Karena *Python Sandbox* berjalan di container terisolasi dan **tidak otomatis memiliki checkout repositori GitHub**, ikuti 3 langkah wajib ini agar tetap patuh pada *Zero-Trust*:
1. **Ambil Source Persis dari Commit Terpin:** Baca isi file `scripts/verifiers/<nama_skrip>.py` dari `ach-santosi/OTAK-AI` sesuai `brain_version` / commit SHA aktif lewat konektor GitHub, lalu simpan utuh ke container sandbox (**dilarang** menulis ulang/mengarang skrip pengganti sendiri).
2. **Sediakan Input Sesuai Kebutuhan Skrip:**
   - **Skrip mandiri (cukup 1 file + input):** `unit_economics_calc.py` (cukup argumen angka/JSON) dan `claim_citation_linter.py` (cukup file draf Markdown).
   - **Skrip berbasis direktori workspace/repo:** `evidence_audit.py` (membutuhkan `.ai/memory/facts.json` & struktur workspace) dan `security_hygiene_audit.py` (membutuhkan file/folder kode & workflow target ikut disalin ke sandbox).
3. **Pisahkan Status Output Secara Tegas:**
   - Jika skrip persis dari `OTAK-AI` benar-benar dieksekusi di sandbox: cantumkan **`EXECUTED (L3 @ <ref/SHA>)`** beserta keluaran aktualnya.
   - Jika skrip tidak tersedia atau tidak dieksekusi: cantumkan **`MANUAL REVIEW ([BELUM DIEKSEKUSI AUDITOR])`** — **dilarang** mengklaim L3 Verifier telah dijalankan.

---

## 8. Upgrade `repo-proyek` Tanpa Menghapus Data Pribadi

Saat `ach-santosi/OTAK-AI` merilis pembaruan `AGENTS.md`, skema indeks, atau template:
1. **Via GitHub Actions (Tanpa Laptop):**
   Template standar sudah menyertakan caller workflow **`.github/workflows/template-sync.yml`** (`OTAK-AI Template Upgrade`). Buka tab **Actions** di repo privat Anda → pilih **`OTAK-AI Template Upgrade`** → klik **Run workflow** (`mode: upgrade`).
   - Dengan `GITHUB_TOKEN` bawaan, sistem otomatis memakai `--skip-workflows` agar `AGENTS.md` dan indeks tetap ter-upgrade aman tanpa bentrok izin GitHub App.
   - Jika ingin `.github/workflows/brain-sync.yml` & `.github/workflows/template-sync.yml` ikut diperbarui otomatis, tambahkan repository secret opsional bernama **`WORKFLOW_TOKEN`** (PAT/App token ber-scope `contents: write` dan `workflows: write`), yang otomatis diteruskan ke `workflow_token`.
2. **Via CLI:**
   ```bash
   python3 /path/ke/OTAK-AI/scripts/sync_template.py \
     --mode upgrade \
     --target /path/ke/repo-proyek
   ```
   Mode `upgrade` **tidak pernah menimpa** `PROFILE.md`, `LESSONS.md`, `.ai/memory/*.json`, `tracks/`, atau `.ai/sessions/archive*.md` milik Anda.
