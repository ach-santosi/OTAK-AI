import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_brain  # noqa: E402
import validate_brain  # noqa: E402


class TestBrainBuildAndValidation(unittest.TestCase):
    def test_repo_passes_validation(self) -> None:
        errors = validate_brain.validate_brain(ROOT, require_skill_files=True)
        self.assertEqual(errors, [], f"Validation failed: {errors}")

    def test_bundle_is_in_sync_and_under_budget(self) -> None:
        compiled = build_brain.compile_bundle(ROOT)
        self.assertLessEqual(len(compiled.encode("utf-8")), build_brain.MAX_BUNDLE_BYTES)
        bundle_file = ROOT / "dist" / "CORE_BUNDLE.md"
        self.assertTrue(bundle_file.is_file())
        self.assertEqual(bundle_file.read_text(encoding="utf-8"), compiled)

    def test_all_seven_skills_exist_and_under_line_budget(self) -> None:
        reg = json.loads((ROOT / "registry" / "skills.json").read_text(encoding="utf-8"))
        skills = reg["skills"]
        self.assertEqual(len(skills), 7)
        for skill in skills:
            skill_path = ROOT / skill["file"]
            self.assertTrue(skill_path.is_file(), f"Missing {skill['file']}")
            lines = skill_path.read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(
                len(lines),
                validate_brain.MAX_SKILL_LINES,
                f"{skill['file']} exceeds {validate_brain.MAX_SKILL_LINES} lines ({len(lines)})",
            )

    def test_detects_missing_skill_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            (tmp_root / "skills" / "critical-auditor.md").unlink()

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("Missing skill file for 'critical-auditor'" in e for e in errors), errors)

    def test_detects_skill_exceeding_line_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            skill_path = tmp_root / "skills" / "research-analyst.md"
            skill_path.write_text(
                skill_path.read_text(encoding="utf-8") + "\n" + ("extra line\n" * 160),
                encoding="utf-8",
            )

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("limit: 150" in e for e in errors), errors)

    def test_detects_missing_required_skill_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            skill_path = tmp_root / "skills" / "writing-comms.md"
            broken = skill_path.read_text(encoding="utf-8").replace("## 3. Gerbang Anti-Sycophancy & Anti-Putar", "## 3. Gaya")
            skill_path.write_text(broken, encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("missing required section" in e for e in errors), errors)

    def test_detects_unregistered_skill_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            (tmp_root / "skills" / "rogue-skill.md").write_text("# Rogue\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("Unregistered skill file" in e for e in errors), errors)

    def test_detects_asymmetric_skill_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            reg_path = tmp_root / "registry" / "skills.json"
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
            reg["skills"][0]["conflicts_with"] = [reg["skills"][1]["id"]]
            reg_path.write_text(json.dumps(reg, indent=2), encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("Asymmetric conflict" in e for e in errors), errors)

    def test_detects_asymmetric_composability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            reg_path = tmp_root / "registry" / "skills.json"
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
            reg["skills"][0]["composable_with"].remove(reg["skills"][1]["id"])
            reg_path.write_text(json.dumps(reg, indent=2), encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("Asymmetric composability" in e for e in errors), errors)

    def test_detects_out_of_sync_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            (tmp_root / "dist" / "CORE_BUNDLE.md").write_text("# stale\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("out of sync" in e for e in errors), errors)

    def test_detects_secret_in_public_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            fake_token = "ghp" + "_" + "1234567890abcdefghijklmno"
            (tmp_root / "leak.txt").write_text(f"token={fake_token}\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("Potential secret detected" in e for e in errors), errors)

    def test_blocks_pull_request_trigger_in_brain_eval_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            wf = tmp_root / ".github" / "workflows" / "brain-eval.yml"
            wf.write_text("on:\n  pull_request:\n  workflow_dispatch:\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("SECURITY:" in e and "brain-eval.yml" in e for e in errors), errors)

    def test_detects_missing_eval_suite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            (tmp_root / "evals" / "suites" / "anti-sycophancy.yaml").unlink()

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("Missing required eval file: evals/suites/anti-sycophancy.yaml" in e for e in errors), errors)

    def test_blocks_unpinned_promptfoo_latest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            wf = tmp_root / ".github" / "workflows" / "brain-eval.yml"
            wf.write_text("on:\n  workflow_dispatch:\njobs:\n  e:\n    steps:\n      - run: npx promptfoo@latest eval\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("promptfoo@latest" in e or "exact promptfoo semver" in e for e in errors), errors)

    def test_enforces_runner_temp_in_reusable_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            wf = tmp_root / ".github" / "workflows" / "rw-memory-sync.yml"
            wf.write_text("on:\n  workflow_call:\njobs:\n  j:\n    steps:\n      - run: echo inside-workspace\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("runner.temp" in e for e in errors), errors)

    def test_requires_commit_sha_binding_in_brain_eval_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            wf = tmp_root / ".github" / "workflows" / "brain-eval.yml"
            wf.write_text("on:\n  workflow_dispatch:\njobs:\n  e:\n    steps:\n      - run: npx promptfoo@0.128.0 eval\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=True)
            self.assertTrue(any("github.sha" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
