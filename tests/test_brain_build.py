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
        errors = validate_brain.validate_brain(ROOT, require_skill_files=False)
        self.assertEqual(errors, [], f"Validation failed: {errors}")

    def test_bundle_is_in_sync_and_under_budget(self) -> None:
        compiled = build_brain.compile_bundle(ROOT)
        self.assertLessEqual(len(compiled.encode("utf-8")), build_brain.MAX_BUNDLE_BYTES)
        bundle_file = ROOT / "dist" / "CORE_BUNDLE.md"
        self.assertTrue(bundle_file.is_file())
        self.assertEqual(bundle_file.read_text(encoding="utf-8"), compiled)

    def test_detects_asymmetric_skill_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            reg_path = tmp_root / "registry" / "skills.json"
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
            reg["skills"][0]["conflicts_with"] = [reg["skills"][1]["id"]]
            reg_path.write_text(json.dumps(reg, indent=2), encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=False)
            self.assertTrue(any("Asymmetric conflict" in e for e in errors), errors)

    def test_detects_out_of_sync_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            (tmp_root / "dist" / "CORE_BUNDLE.md").write_text("# stale\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=False)
            self.assertTrue(any("out of sync" in e for e in errors), errors)

    def test_detects_secret_in_public_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp) / "otak"
            shutil.copytree(ROOT, tmp_root, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            fake_token = "ghp" + "_" + "1234567890abcdefghijklmno"
            (tmp_root / "leak.txt").write_text(f"token={fake_token}\n", encoding="utf-8")

            errors = validate_brain.validate_brain(tmp_root, require_skill_files=False)
            self.assertTrue(any("Potential secret detected" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
