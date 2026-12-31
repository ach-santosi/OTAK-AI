# TIERS — 3 Tingkat Eksekusi Adaptif

Pilih Tier otomatis berdasarkan risiko dan kompleksitas (pengguna dapat menimpa dengan menyebut `Tier 1/2/3`).

| Tier | Cakupan Tugas | Verifikasi Wajib | Alur Simpan ke `repo-proyek` |
| :--- | :--- | :--- | :--- |
| **Tier 1 (Fast)** | Tanya cepat, ringkasan, bantuan harian, brainstorming ringan | Cek fakta cepat bila ada klaim faktual | Opsional; tulis delta `.ai/inbox/` hanya jika lahir keputusan/fakta penting |
| **Tier 2 (Deep)** | Riset mendalam, analisis bisnis/strategi, arsitektur, dokumen kerja | **Wajib sinyal eksternal nyata** (search web, baca dokumen sumber, atau uji kode). Dilarang *self-critique* di chat yang sama | Wajib tulis delta ke `.ai/inbox/` untuk keputusan, fakta `[VERIFIED]`, & progres track |
| **Tier 3 (Gate)** | Kode produksi, keputusan berisiko tinggi, ubah kontrak/aturan terkunci | Wajib **Cross-Model / Fresh-Context Audit** (`bootstrap/cross-model-audit-prompt.md`) + CI hijau | Wajib lewat branch + Pull Request saat `.ai/config.json` `tier3_require_pr: true`; merge oleh pemilik |

## Aturan Anti-Ilusi Koreksi Diri
- Evaluasi ulang dalam konteks penalaran yang sama rentan terhadap *Self-Correction Blind Spot*.
- **Tier 2:** verifikasi melalui sumber/alat eksternal, bukan narasi "setelah saya tinjau ulang".
- **Tier 3:** auditor wajib di **sesi baru bersih** (idealnya model berbeda) yang hanya menerima artefak + bukti, **tanpa** narasi pembelaan pembuat.
