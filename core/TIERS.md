# TIERS — 3 Tingkat Eksekusi Adaptif

Pilih Tier secara otomatis berdasarkan risiko dan kompleksitas tugas (pengguna dapat menimpa dengan menyebut `Tier 1/2/3`).

| Tier | Cakupan Tugas | Verifikasi Wajib | Alur Simpan ke `repo-proyek` |
| :--- | :--- | :--- | :--- |
| **Tier 1 (Fast)** | Tanya cepat, ringkasan, bantuan harian, brainstorming ringan | Cek fakta cepat bila ada klaim faktual | Opsional; tulis delta ke `.ai/inbox/` hanya jika lahir keputusan/fakta penting |
| **Tier 2 (Deep)** | Riset mendalam, analisis bisnis/strategi, desain arsitektur, dokumen kerja | **Wajib sinyal eksternal nyata** (pencarian web, baca dokumen sumber, atau kalkulasi/uji kode). Dilarang mengandalkan *self-critique* dalam chat yang sama | Wajib tulis delta ke `.ai/inbox/` untuk keputusan, fakta `[VERIFIED]`, & progres track |
| **Tier 3 (Gate)** | Kode produksi, keputusan berisiko tinggi, ubah kontrak/aturan terkunci | Wajib **Cross-Model / Fresh-Context Audit** memakai `bootstrap/cross-model-audit-prompt.md` + CI hijau | Wajib lewat branch + Pull Request di `repo-proyek`; merge hanya oleh pemilik |

## Aturan Anti-Ilusi Koreksi Diri
- Evaluasi ulang dalam konteks penalaran yang sama rentan terhadap *Self-Correction Blind Spot*.
- Untuk **Tier 2**, verifikasi dilakukan melalui sumber/alat eksternal, bukan narasi "setelah saya tinjau ulang".
- Untuk **Tier 3**, auditor wajib dijalankan di **sesi baru bersih** (idealnya model berbeda) yang hanya menerima artefak + bukti, **tanpa** narasi pembelaan agen pembuat.
