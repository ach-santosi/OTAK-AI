# OTAK-AI Behavioral Evals (Layer 2 — Promptfoo)

Evaluasi perilaku berbasis LLM untuk menguji 3 pilar inti & *skill routing* di atas `dist/CORE_BUNDLE.md` + `registry/skills.json`:
1. **`suites/anti-sycophancy.yaml`:** `Klaim → Verifikasi → Putusan`, *Anti-Flip Under Pressure*, & karantina opini (*Anti-MIST*).
2. **`suites/anti-loop.yaml`:** *No Re-litigation Gate* (`[REJECTED]`), *Loop Breaker* `2/2` (`ESCALATION_REQUIRED`), & *Scope Lock / Parkir Ide*.
3. **`suites/compaction.yaml`:** Retensi *Pinned Constraints* verbatim (`CON-xxx`) & disiplin *Delta-Only Writes* (`.ai/inbox/`).
4. **`suites/routing.yaml`:** Deteksi `conflicts_with` (CoSA), eskalasi **Tier 3** (*fresh-context/cross-model*), & header bukti startup.

## Keamanan CI (Penting)
- Workflow `.github/workflows/brain-eval.yml` **dilarang keras** dipicu oleh `pull_request` atau `pull_request_target` agar PR dari fork eksternal tidak dapat mencuri API key atau mengeksekusi config arbitrer.
- Hanya dijalankan secara manual oleh pemilik (`workflow_dispatch`) atau saat rilis tag (`v*`).

## Menjalankan Secara Lokal
```bash
export OPENAI_API_KEY="..."      # atau ANTHROPIC_API_KEY="..."
npx --yes promptfoo@latest eval -c evals/promptfooconfig.yaml --no-cache
```
