# PLAYBOOK L2: Unit Economics, Pricing & Strategic Stress-Testing

> **Playbook ID:** `unit-economics-strategy` | **Parent Skill:** `strategy-business` | **Verifier L3:** `scripts/verifiers/unit_economics_calc.py`
> **Muat On-Demand:** Aktifkan hanya 1 playbook per tugas saat mengevaluasi model bisnis, penetapan harga, ROI/payback, investasi modal/waktu, atau keputusan ekspansi/pivot.

## 1. Pemicu & Standar Bukti Minimum
- **Pemicu:** *unit economics*, *pricing*, *LTV*, *CAC*, *payback*, *margin*, *break-even*, *sensitivity*, *ROI*, *model bisnis*, *kelayakan finansial*.
- **Standar Bukti Minimum:**
  1. Pisahkan tegas input biaya/harga nyata (`[VERIFIED]` dari tarif gateway, biaya infra/COGS, harga kompetitor) dari asumsi permintaan/konversi/churn (`[ESTIMASI]` / `hypothesis`).
  2. **Larangan Hitung di Kepala:** Di lingkungan *executable*, seluruh angka 3 skenario & tabel sensitivitas **wajib** dihitung lewat `scripts/verifiers/unit_economics_calc.py`.
  3. Wajib sertakan skenario **Konservatif** + **Kill Criteria** terukur sebelum memberi rekomendasi `SETUJU`.

## 2. Alur Diagnostik Senior (Langkah demi Langkah)
1. **Bedah Persamaan Ekonomi per Unit:**
   - Kunci 6 variabel inti: `price` (harga jual), `payment_fee_pct` (fee pembayaran/marketplace/pajak langsung), `cogs` (biaya variabel langsung per pelanggan/unit: API/infra/dukungan/logistik), `cac` (biaya akuisisi penuh termasuk waktu penjualan/iklan), `monthly_churn_pct`, dan `fixed_monthly_cost`.
2. **Audit Biaya Tersembunyi & *Opportunity Cost*:**
   - Perhitungkan biaya yang sering disembunyikan: *support/onboarding time*, *refund/chargeback*, biaya gagal konversi (*free-tier subsidy*), pajak/komisi platform (Apple/Google/Stripe/Midtrans), dan biaya waktu pendiri (*founder hourly opportunity cost*).
3. **Jalankan Stres 3 Skenario + Sensitivitas (`Churn × CAC`):**
   - Uji apakah model tetap bertahan saat harga `-10%`, COGS `+15%`, CAC `+25%`, dan churn `+35%` (skenario Konservatif).
   - Identifikasi 1–2 variabel paling sensitif yang paling cepat mematahkan margin.
4. **Cek Hambatan Distribusi & *Willingness to Pay* (WTP):**
   - Produk bermargin bagus tetap gagal bila saluran distribusi tidak terbukti. Jika WTP belum teruji lewat transaksi/LOI nyata, putusan maksimal adalah **`BELUM TERBUKTI [PERLU UJI]`** dengan desain eksperimen <14 hari berbiaya rendah.
5. **Tetapkan *Kill Criteria* & *Pivot Triggers*:**
   - Contoh terukur: *"Hentikan/pivot jika setelah 30 hari & 50 prospek tertarget, konversi berbayar < 3% atau CAC aktual > 1/3 LTV"*.

## 3. Daftar Failure Modes & Anti-Patterns Nyata
| Failure Mode | Jebakan Umum | Koreksi Wajib |
| :--- | :--- | :--- |
| **1%-of-Huge-Market Fallacy** | *"Pasarnya \$10B, ambil 0,1% saja sudah kaya"* tanpa kanal akuisisi nyata | Ganti dengan perhitungan *bottom-up* (jangkauan kanal × konversi × ARPU) |
| **GMV vs Net Revenue** | Menghitung valuasi/margin dari total transaksi kotor bukan take-rate bersih | Gunakan Net Revenue pasca-fee & diskon sebagai basis seluruh rasio |
| **Zero-CAC Illusion** | Mengasumsikan akuisisi organik = \$0 tanpa menghitung biaya konten/waktu founder | Masukkan *loaded CAC* (iklan + alat + nilai waktu penjualan/konten) |
| **Churn Underestimation** | Memakai asumsi churn 1–2%/bln pada produk SMB/consumer baru tanpa data retensi | Uji skenario konservatif dengan churn 7–12%/bln untuk produk baru |
| **Sunk-Cost Escalation** | Terus menaikkan budget saat payback > 12 bulan tanpa perbaikan retensi | Kunci *Kill Criteria* di `decisions.json` & tegakkan Loop Breaker `2/2` |

## 4. Rubric Pass/Fail Terukur
Sebuah analisis bisnis spesialis dinyatakan **PASS** hanya jika:
- [ ] **Angka Terverifikasi Deterministik:** Output 3 skenario & sensitivitas berasal dari `unit_economics_calc.py` (atau rumus eksplisit langkah-demi-langkah di mobile).
- [ ] **Ambang Kesehatan Jelas:** Rasio `LTV:CAC`, `CAC Payback`, `Gross Margin %`, dan `Break-Even Customers` ditampilkan lengkap.
- [ ] **Skenario Konservatif Dievaluasi:** Keputusan tidak didasarkan pada skenario optimistis semata.
- [ ] **Asumsi WTP Dikarantina:** Proyeksi permintaan tanpa bukti bayar dicatat sebagai `hypothesis` (bukan `verified`).
- [ ] **Kill Criteria Terukur:** Ada batas waktu, metrik, dan ambang berhenti/pivot yang tidak ambigu.

## 5. Verifier Eksternal (L3) & Fallback Mobile
- **Di Antigravity / CLI (Wajib Jalankan):**
  ```bash
  python3 scripts/verifiers/unit_economics_calc.py \
    --price <harga> --cogs <biaya_var> --payment-fee-pct <fee> \
    --cac <cac> --monthly-churn-pct <churn> --fixed-monthly-cost <fixed>
  ```
  Sertakan tabel output & verdict (`PASS_CONSERVATIVE` / `CONDITIONAL_BASE_ONLY` / `FAIL_UNIT_ECONOMICS`) secara verbatim.
- **Konektor GitHub *Read-Write* / *Python Sandbox* (ChatGPT/Claude) & *Fallback Read-Only*:**
  - Jika *Python Sandbox* tersedia: ambil source persis `scripts/verifiers/unit_economics_calc.py` dari `ach-santosi/OTAK-AI` sesuai commit SHA/`brain_version` via konektor GitHub, simpan ke sandbox, jalankan pada parameter angka, lalu laporkan status **`EXECUTED (L3 @ <ref/SHA>)`** (dilarang mengganti dengan skrip karangan sendiri). Setelah itu tulis & push delta ke `.ai/inbox/` bila konektor berizin `contents: write` (+ bukti commit SHA).
  - Jika skrip tidak tersedia/tidak dijalankan: laporkan status **`MANUAL REVIEW ([BELUM DIEKSEKUSI AUDITOR])`**, tulis rumus eksplisit per langkah untuk skenario Konservatif dan Dasar sebagai `[ESTIMASI — PERLU VERIFIKASI KALKULATOR L3]`, dan sertakan perintah `unit_economics_calc.py` siap salin.
