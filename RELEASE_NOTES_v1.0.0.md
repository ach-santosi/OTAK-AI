# Release Notes — OTAK-AI `v1.0.0`

**Tanggal Rilis:** 2027-01-01  
**Tag Publik:** `v1.0.0` (dan tag bergerak `v1`)  
**Arsitektur:** 2 Repositori (*Zero User Data* di `ach-santosi/OTAK-AI` publik; seluruh memori pribadi berada di `<USER>/<repo-proyek>` privat)

---

## Ringkasan Kapabilitas Utama (`v1.0.0`)
1. **3 Pilar Kognitif Inti (`dist/CORE_BUNDLE.md`, `<= 8 KB`):**
   - **Anti-Lupa:** *Knowledge Triage* 5 tipe (`constraints.json` verbatim, `decisions.json`, `facts.json` vs `hypothesis`, `PROFILE.md`/`LESSONS.md`, dan `sessions/archive.md` *append-only* auto-sharding `> 500` baris) + *Delta-Only Writes* + `DASHBOARD.md` (`<= 100` baris).
   - **Anti-Putar:** *No Re-litigation Gate* (`[REJECTED]` butuh `reopen_condition` & `reopen_evidence`) + *Loop Breaker `2/2`* (`ESCALATION_REQUIRED`).
   - **Evidence-Gated Anti-Sycophancy:** Alur wajib `Klaim → Verifikasi → Putusan`, tahan tekanan multi-turn, dan karantina opini (*Anti-MIST*).
2. **Hard-Gate Penulisan & Crash-Safe Merge:**
   - `scripts/emit_delta.py`: validasi skema, penolakan symlink *ancestor* & komponen internal, fail-closed `.ai/config.json`, isolated *dry-run merge*, dan penulisan eksklusif atomik anti-TOCTOU (`O_CREAT|O_EXCL|O_NOFOLLOW` + `os.link`), plus `--print-only` untuk fallback mobile.
   - `scripts/merge_delta.py`: *Write-Ahead Commit Journal* (`.ai/inbox/.merge-txn.json`) dengan allowlist pasca-`resolve()` dan pemeriksaan seluruh komponen symlink.
3. **Hybrid Large-Scale Retrieval (0 Server, 0 API Key):**
   - Indeks statis `.ai/memory/search/{catalog,inverted_index,graph,archive_index}.json` yang dapat dibaca langsung dari mobile + `scripts/query_memory.py` (Okapi BM25 + sinonim bilingual ID↔EN + *fuzzy* 3-gram/`SequenceMatcher` + graf 1–2 hop + validasi integritas lintas indeks).
4. **7/7 Specialist Skills 3-Lapis (*Progressive Disclosure*):**
   - **7 L1 Skill Routers** (`<= 150` baris) dengan aturan `composable_with` & `conflicts_with`.
   - **7 L2 Specialist Playbooks** (`<= 220` baris): `evidence-synthesis`, `unit-economics-strategy`, `prd-mvp-spec`, `architecture-security-debug`, `tier3-adversarial-audit`, `executive-triage-handoff`, dan `evidence-backed-writing`.
   - **4 L3 Deterministic Verifiers (Python stdlib murni):** `unit_economics_calc.py`, `security_hygiene_audit.py` (opsi `--with-external` untuk `ruff`/`bandit` lokal), `evidence_audit.py` (opsi `--verify-urls` berpelindung SSRF dengan IP-pinning, TLS SNI, port `80`/`443`, & validasi tiap hop redirect), dan `claim_citation_linter.py`.
5. **CI/CD & Supply-Chain Hygiene:**
   - Seluruh aksi pihak ketiga (`actions/checkout`, `setup-python`, `setup-node`, `upload-artifact`) di-pin ke **commit SHA 40-karakter penuh**.
   - Reusable Workflows (`rw-memory-sync.yml`, `rw-template-sync.yml`) berjalan tanpa PAT lintas repo.

---

## Batasan Nyata & Pengungkapan Transparan (Wajib Diketahui Pengguna)
1. **Retrieval 0-Server (Bukan Vector DB Penuh):** Mesin pencarian menggunakan Okapi BM25 + kamus sinonim ID↔EN + *fuzzy* + graf 1–2 hop. Ia tidak memakai *dense vector embeddings* berbasis server/API; presisi pencarian bergantung pada disiplin pengisian `tags` dan `links` saat menulis delta.
2. **Kepatuhan Prompt vs Hard Gate Lintas Runtime:** Di lingkungan *repo-mounted shell* (Antigravity/CLI), `scripts/emit_delta.py` menegakkan hard gate sebelum commit. Di konektor GitHub (ChatGPT/Claude web & mobile), kemampuan aktual bergantung pada izin konektor yang aktif: jika `contents: write` aktif, AI dapat menulis & push `.ai/inbox/*.json` (wajib bukti commit SHA sebelum mengklaim tersimpan; izin PR/merge bersifat terpisah dan tidak diasumsikan universal), sedangkan validasi keras tetap ditegakkan di sisi CI (`merge_delta.py`). Tidak ada *runtime interceptor* untuk mencegat teks jawaban chat sebelum tampil; jika konektor hanya *read-only*, gunakan fallback cetak JSON.
3. **Status Karantina `HYP`:** Item `hypothesis` ditandai `quarantined_hypothesis: true` di indeks dan hasil retrieval; model host tetap wajib mematuhi larangan memperlakukan hipotesis sebagai fakta terverifikasi.
4. **Batas L3 Verifiers (Analisis Statis & Heuristik):**
   - `security_hygiene_audit.py` adalah baseline analisis statis (stdlib AST + workflow scanner + opsi lokal `ruff`/`bandit`), **bukan** pengganti DAST, *penetration testing*, atau audit keamanan menyeluruh.
   - `evidence_audit.py` mengklasifikasikan format sumber secara heuristik (`URL_FORMAT_ONLY`, `STRUCTURED_REF`, `UNCLASSIFIED`, `FORBIDDEN`); keberadaan URL atau status HTTP `200` (via `--verify-urls`) tidak otomatis membuktikan kebenaran faktual isi halaman.
   - `claim_citation_linter.py` adalah linter pola Markdown (anti-hype, angka tanpa tag/sumber, kelengkapan PRD, batas `<= 3` P0), bukan pemeriksa fakta semantik.
5. **Evaluasi Perilaku Promptfoo (`brain-eval.yml`):** Hanya berjalan manual via `workflow_dispatch` dan memerlukan API key provider (`OPENAI_API_KEY` / `ANTHROPIC_API_KEY`). Push tag `v1.0.0` tidak otomatis memicu Promptfoo.
6. **Status Pengujian Privat (*Owner-Supplied*):** Pengujian live E2E pada repositori privat (`otak-e2e-test`) dan *blind behavioral evaluation* internal dilaporkan oleh pemilik proyek dan bukan merupakan artefak yang dapat diverifikasi publik secara langsung. Seluruh validasi deterministik publik dapat diverifikasi pada log **Brain CI** di tab GitHub Actions.

---

## Catatan Migrasi (Untuk Pengguna Workspace Lama)
Jika Anda sudah menginisialisasi `repo-proyek` sebelum `v1.0.0`, jalankan 1x upgrade non-destruktif untuk membangun `.ai/memory/search/*.json` dan memperbarui `AGENTS.md`:
```bash
python3 scripts/build_dashboard.py --workspace /path/ke/repo-proyek-anda
```
atau jalankan Reusable Workflow `ach-santosi/OTAK-AI/.github/workflows/rw-template-sync.yml@v1` dengan `mode: upgrade`.
