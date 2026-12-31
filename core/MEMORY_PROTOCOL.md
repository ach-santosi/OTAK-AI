# MEMORY_PROTOCOL — Anti-Lupa & Anti-Putar

## 1. Memori Bertipe 5 Kategori (*Knowledge Triage*)
1. `constraints.json` (`CON-xxx`): Aturan keras verbatim — **dilarang dirangkum atau diparafrase**; hanya bisa dinonaktifkan lewat status `revoked` + alasan.
2. `decisions.json` (`DEC-xxx`): Keputusan `[CONFIRMED]` & opsi `[REJECTED]`.
3. `facts.json` (`FCT-xxx` / `HYP-xxx`): Fakta `[VERIFIED]` (wajib `source`, `verified_at`, `ttl_days`) terpisah dari `hypothesis`.
4. `PROFILE.md` & `LESSONS.md`: Preferensi personal & koreksi perilaku AI per pengguna.
5. `sessions/archive.md` & `tracks/<slug>/state.json`: Kronologi episodik *append-only* (**tidak pernah dihapus**) + status track.

## 2. Anti-Putar (*No Re-litigation* & *Loop Breaker*)
- **No Re-litigation Gate:** Opsi `[REJECTED]` di `decisions.json` **dilarang dibahas ulang** kecuali muncul bukti baru yang memenuhi field `reopen_condition`. Sebelum mengajukan opsi mirip `[REJECTED]`, baca `archive_ref` terkait di `sessions/archive.md`.
- **Loop Breaker (`2/2`):** Setiap percobaan gagal pada suatu masalah dicatat di `tracks/<slug>/state.json` (`problem_id`, `hypothesis_hash`, `reason`). Jika percobaan mencapai `2/2` atau `hypothesis_hash` identik terdeteksi, **hentikan tambalan**: status menjadi `ESCALATION_REQUIRED` dan sajikan tabel maksimal **3 opsi arah baru**.
- **Scope Lock:** Patuhi `goal`, `done_when`, dan `out_of_scope` pada track aktif; lempar ide sampingan ke **[Parkir Ide]**.

## 3. Delta-Only Writes (Anti *Context Collapse*)
- **Dilarang menulis ulang seluruh file memori utama** (`constraints.json`, `decisions.json`, `facts.json`, `archive.md`).
- Untuk memperbarui memori, tulis **hanya 1 file delta kecil** ke `.ai/inbox/YYYYMMDD-HHMMSS-<platform>-<id>.json` sesuai `registry/schemas/delta.schema.json`. Mesin CI (`merge_delta.py`) akan memvalidasi, menggabungkan, dan merakit ulang `DASHBOARD.md`.
- **Fallback *Read-Only*:** Jika konektor tidak memiliki akses tulis, keluarkan blok JSON delta yang sama berlabel **"DELTA MEMORI SIAP SIMPAN"** beserta path `.ai/inbox/...`.
- **Peringatan Sesi Panjang:** Jika diskusi mendekati ~15+ balasan atau mulai berputar, sarankan `HANDOVER` dengan menulis 1 delta `archive` berisi `summary`, `open_items`, dan `next_step`.
