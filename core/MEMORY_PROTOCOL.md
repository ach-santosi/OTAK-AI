# MEMORY_PROTOCOL — Anti-Lupa & Anti-Putar

## 1. Memori Bertipe 5 Kategori (*Knowledge Triage*)
1. `constraints.json` (`CON-xxx`): Aturan keras verbatim — **dilarang dirangkum/diparafrase**; hanya nonaktif via status `revoked` + alasan.
2. `decisions.json` (`DEC-xxx`): Keputusan `[CONFIRMED]`, `[REJECTED]`, & `[SUPERSEDED]`.
3. `facts.json` (`FCT-xxx` / `HYP-xxx`): Fakta `[VERIFIED]` (wajib `source`, `verified_at`, `ttl_days`; segarkan TTL lewat `facts.refresh`) terpisah dari `hypothesis`.
4. `PROFILE.md` & `LESSONS.md`: Preferensi personal & koreksi perilaku AI per pengguna.
5. `sessions/archive.md` (auto-shard `archive-partN.md` *append-only* >500 baris) & `tracks/<slug>/state.json`.
6. **Retrieval Skala Besar:** Untuk memori besar, kueri lewat `scripts/query_memory.py` (BM25+1-hop) atau baca `.ai/memory/search/{catalog,inverted_index,graph,archive_index}.json`. Sertakan `tags` (3–5 kata kunci ID/EN) & `links` saat menulis delta.

## 2. Anti-Putar (*No Re-litigation* & *Loop Breaker*)
- **No Re-litigation Gate:** Opsi `[REJECTED]` di `decisions.json` **dilarang dibahas ulang** atau di-`supersede` tanpa bukti baru (`reopen_evidence`) yang memenuhi `reopen_condition`. Baca `archive_ref` di `sessions/archive.md` sebelum membuka ulang.
- **Loop Breaker (`2/2`):** Percobaan gagal dicatat di `tracks/<slug>/state.json` (`problem_id`, `attempt`, `hypothesis_hash`, `summary`, `outcome`, `reason`). Pada `2/2` gagal atau `hypothesis_hash` identik, **hentikan tambalan**: status menjadi `ESCALATION_REQUIRED` dan sajikan maks. **3 opsi arah baru**.
- **Scope Lock:** Patuhi `goal`, `done_when`, dan `out_of_scope`; lempar ide sampingan ke **[Parkir Ide]**.

## 3. Delta-Only Writes (Anti *Context Collapse*)
- **Dilarang menulis ulang file memori utama** (`constraints.json`, `decisions.json`, `facts.json`, `archive.md`).
- Tulis **1 file delta kecil** ke `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` sesuai `registry/schemas/delta.schema.json`. Mesin CI (`merge_delta.py`) memvalidasi, menggabungkan secara atomik, & merakit ulang `DASHBOARD.md` + `.ai/memory/search/`.
- **Fallback *Read-Only*:** Cetak blok JSON delta berlabel **"DELTA MEMORI SIAP SIMPAN"** beserta path `.ai/inbox/...`.
- **Sesi Panjang:** Mendekati ~15+ balasan atau mulai berputar, sarankan `HANDOVER` dengan 1 delta `archive` (`summary`, `open_items`, `next_step`).
