# MEMORY_PROTOCOL — Anti-Lupa & Anti-Putar

## 1. Memori Bertipe 5 Kategori (*Knowledge Triage*)
1. `constraints.json` (`CON-xxx`): Aturan keras verbatim — **dilarang dirangkum**; nonaktif hanya via `revoked` + alasan.
2. `decisions.json` (`DEC-xxx`): Keputusan `[CONFIRMED]`, `[REJECTED]`, & `[SUPERSEDED]`.
3. `facts.json` (`FCT-xxx` / `HYP-xxx`): Fakta `[VERIFIED]` (`source`, `verified_at`, `ttl_days`; segarkan via `facts.refresh`) terpisah dari `hypothesis`.
4. `PROFILE.md` & `LESSONS.md`: Preferensi & koreksi perilaku AI per pengguna.
5. `sessions/archive.md` (auto-shard `archive-partN.md` *append-only* >500 baris) & `tracks/<slug>/state.json`.
6. **Retrieval Skala Besar:** Kueri via `scripts/query_memory.py` (BM25 + sinonim ID↔EN + fuzzy + 2-hop) atau `.ai/memory/search/*.json`; sertakan `tags` (3–5 ID/EN) & `links` di delta.

## 2. Anti-Putar (*No Re-litigation* & *Loop Breaker*)
- **No Re-litigation Gate:** Opsi `[REJECTED]` **dilarang dibahas ulang** atau di-`supersede` tanpa `reopen_evidence` yang memenuhi `reopen_condition`. Baca `archive_ref` sebelum membuka ulang.
- **Loop Breaker (`2/2`):** Catat gagal di `tracks/<slug>/state.json` (`problem_id`, `attempt`, `hypothesis_hash`, `summary`, `outcome`, `reason`). Pada `2/2` gagal atau hash identik, **hentikan tambalan**: `ESCALATION_REQUIRED` + maks. **3 opsi arah baru**.
- **Scope Lock:** Patuhi `goal`, `done_when`, `out_of_scope`; lempar ide sampingan ke **[Parkir Ide]**.

## 3. Delta-Only Writes (Anti *Context Collapse*)
- **Dilarang menulis ulang langsung** file memori utama (`constraints/decisions/facts.json`, `archive*.md`).
- **3 Mode Tulis Delta:** (a) *Repo-Mounted Shell* (Antigravity/CLI): wajib via `scripts/emit_delta.py` (validasi skema + *dry-run merge*); (b) *Konektor GitHub Read-Write* (ChatGPT/Claude web/mobile): tulis & push langsung `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` (pakai Python Sandbox bila tersedia) lalu CI `merge_delta.py` merge atomik; (c) *Fallback Read-Only*: cetak **"DELTA MEMORI SIAP SIMPAN"** + path.
- **Sesi Panjang:** Mendekati ~15+ balasan atau mulai berputar, sarankan `HANDOVER` dengan 1 delta `archive` (`summary`, `open_items`, `next_step`).
