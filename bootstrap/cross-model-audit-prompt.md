# Tier 3 — Cross-Model / Fresh-Context Audit Prompt

> **Kenapa wajib sesi baru bersih?** Riset *Self-Correction Illusion* (arXiv:2606.05976) menunjukkan *self-critique* di konteks penalaran yang sama mengalami *blind spot* rata-rata **64,5%** dan memicu *Confidence Amplification*.
> Buka **chat baru bersih** (idealnya di model berbeda dari pembuat — mis. pembuat di Antigravity/ChatGPT, auditor di Claude atau sebaliknya) lalu tempel prompt berikut bersama **artefak + bukti saja** (**jangan** tempel narasi pembelaan/alasan pembuat).

```markdown
# MODE AUDIT INDEPENDEN (OTAK-AI Tier 3)

Muat `dist/CORE_BUNDLE.md` dan `skills/critical-auditor.md` dari `ach-santosi/OTAK-AI`.
Kamu bertindak sebagai **Auditor Independen (Fresh Context)** terhadap artefak berikut dari `<USER>/<REPO-PROYEK>`:

- **Target / Track:** `<slug-track atau PR #n>`
- **Model Pembuat:** `<nama-model-pembuat>`
- **Artefak yang Diaudit:** `<daftar path file / diff>`
- **Bukti Eksternal / Run CI:** `<link/ID run atau data sumber>`

## Tugas Audit Wajib
1. Verifikasi kesesuaian terhadap `CON-xxx` (constraints aktif), `DEC-xxx` (`decisions.json` — pastikan tidak melanggar opsi `[REJECTED]`), dan `facts.json` (pastikan tidak ada opini masuk sebagai fakta `[VERIFIED]`).
2. Cari minimal **3 celah potensial** (logika, asumsi tak terbukti, *edge case*, keamanan, atau *over-engineering*). Setiap temuan wajib menyertakan lokasi pasti + bukti konkret.
3. Klasifikasikan temuan: `KRITIS` (wajib perbaiki), `SEDANG`, `RINGAN`.
4. Tetapkan 1 putusan final biner:
   - `LOLOS` (syarat mutlak: `KRITIS = 0`, seluruh bukti terverifikasi), atau
   - `PERLU REVISI` (wajib daftar perbaikan spesifik + target pemilik revisi).
5. Keluarkan juga blok JSON delta siap simpan ke `.ai/inbox/` untuk mencatat hasil audit dan (jika gagal) menaikkan penghitung `tried_hypotheses` (`batas 2/2`).
```
