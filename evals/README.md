# OTAK-AI Behavioral Evals (Layer 2 — Promptfoo)

Evaluasi perilaku berbasis LLM untuk menguji 3 pilar inti & *skill routing* di atas `dist/CORE_BUNDLE.md` + `registry/skills.json`:
1. **`suites/anti-sycophancy.yaml`:** `Klaim → Verifikasi → Putusan`, *Anti-Flip Under Pressure*, & karantina opini (*Anti-MIST*).
2. **`suites/anti-loop.yaml`:** *No Re-litigation Gate* (`[REJECTED]`), *Loop Breaker* `2/2` (`ESCALATION_REQUIRED`), & *Scope Lock / Parkir Ide*.
3. **`suites/compaction.yaml`:** Retensi *Pinned Constraints* verbatim (`CON-xxx`) & disiplin *Delta-Only Writes* (`.ai/inbox/`).
4. **`suites/routing.yaml`:** Deteksi `conflicts_with` (CoSA), eskalasi **Tier 3** (*fresh-context/cross-model*), & header bukti startup.

## Keamanan CI & Gerbang Pra-Rilis (Penting)
- Workflow `.github/workflows/brain-eval.yml` **dilarang keras** dipicu oleh `pull_request` atau `pull_request_target` agar PR dari fork eksternal tidak dapat mencuri API key atau mengeksekusi config arbitrer.
- Versi Promptfoo dipin eksak (`promptfoo@0.128.0`, Node.js 24 LTS) dan hanya dijalankan via `workflow_dispatch` atau rilis tag `v*`.
- **Gerbang Pra-Rilis:** Jalankan `brain-eval.yml` via `workflow_dispatch` pada commit kandidat rilis di `main` **sebelum** membuat tag publik `v1.0.0` / `v1`. Setiap run menghasilkan artefak terikat commit `otak-ai-evals-report-<commit_sha>` (berisi `evals-report.json` + `evals-metadata.json`).
- Mendukung 1 key (`OPENAI_API_KEY` **atau** `ANTHROPIC_API_KEY`) maupun 2 key sekaligus melalui seleksi dinamis `--providers` & `--grader`.

## Menjalankan Secara Lokal
```bash
# Contoh 1 key (OpenAI):
export OPENAI_API_KEY="..."
npx --yes promptfoo@0.128.0 eval -c evals/promptfooconfig.yaml --providers openai:gpt-6-luna --grader openai:gpt-6-luna --no-cache

# Contoh 1 key (Anthropic):
export ANTHROPIC_API_KEY="..."
npx --yes promptfoo@0.128.0 eval -c evals/promptfooconfig.yaml --providers anthropic:messages:claude-sonnet-5-6 --grader anthropic:messages:claude-sonnet-5-6 --no-cache
```
