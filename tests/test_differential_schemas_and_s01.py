#!/usr/bin/env python3
"""Closing regression & differential test suite for Tier 3 Audit of 2df1e49:
- S-01: Full ancestor symlink rejection (direct root, parent symlink, multi-level ancestor symlink)
- S-02: Direct collision & 8-thread concurrent race test on _atomic_create_exclusive()
- S-03: Full 6/6 JSON Schema Draft 2020-12 differential test suite vs Python validators
        (config, constraints, decisions, facts, delta, track-state).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
SCHEMAS_DIR = ROOT / "registry" / "schemas"
TEMPLATE_DIR = ROOT / "templates" / "user-workspace"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import emit_delta  # noqa: E402
import merge_delta  # noqa: E402
import validate_workspace  # noqa: E402


META_SCHEMA_KEYWORDS = frozenset({"$schema", "title", "description"})
SUPPORTED_SCHEMA_KEYWORDS = frozenset(
    {
        "additionalProperties",
        "allOf",
        "const",
        "enum",
        "if",
        "items",
        "maxItems",
        "maxLength",
        "maximum",
        "minItems",
        "minLength",
        "minimum",
        "not",
        "pattern",
        "properties",
        "required",
        "then",
        "type",
        "uniqueItems",
    }
)


def _collect_schema_keywords(schema_obj: Any, out: set[str]) -> None:
    """Recursively collect every non-metadata JSON Schema keyword used by a schema document."""
    if isinstance(schema_obj, dict):
        for k, v in schema_obj.items():
            if k not in META_SCHEMA_KEYWORDS:
                out.add(k)
            if k == "properties" and isinstance(v, dict):
                for prop_schema in v.values():
                    _collect_schema_keywords(prop_schema, out)
            else:
                _collect_schema_keywords(v, out)
    elif isinstance(schema_obj, list):
        for item in schema_obj:
            _collect_schema_keywords(item, out)


def _eval_json_schema(schema: dict[str, Any], value: Any, path: str = "$") -> list[str]:
    """Pure-stdlib JSON Schema Draft 2020-12 evaluator (fail-closed on any unsupported keyword)."""
    unknown = set(schema.keys()) - META_SCHEMA_KEYWORDS - SUPPORTED_SCHEMA_KEYWORDS
    if unknown:
        raise ValueError(f"{path}: unsupported JSON Schema keyword(s): {sorted(unknown)}")

    errs: list[str] = []

    expected_type = schema.get("type")
    if expected_type is not None:
        type_ok = False
        if expected_type == "object":
            type_ok = isinstance(value, dict)
        elif expected_type == "array":
            type_ok = isinstance(value, list)
        elif expected_type == "string":
            type_ok = isinstance(value, str)
        elif expected_type == "integer":
            type_ok = isinstance(value, int) and not isinstance(value, bool)
        elif expected_type == "boolean":
            type_ok = isinstance(value, bool)
        if not type_ok:
            errs.append(f"{path}: expected type {expected_type}, got {type(value).__name__}")
            return errs

    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: expected const {schema['const']!r}, got {value!r}")

    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: value {value!r} not in enum {schema['enum']!r}")

    if "not" in schema:
        if not _eval_json_schema(schema["not"], value, path):
            errs.append(f"{path}: value {value!r} violated 'not' schema constraint")

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append(f"{path}: length {len(value)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append(f"{path}: length {len(value)} > maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            errs.append(f"{path}: {value!r} does not match pattern {schema['pattern']!r}")

    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errs.append(f"{path}: {value} > maximum {schema['maximum']}")

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errs.append(f"{path}: len {len(value)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errs.append(f"{path}: len {len(value)} > maxItems {schema['maxItems']}")
        if schema.get("uniqueItems"):
            seen: list[Any] = []
            for item in value:
                if item in seen:
                    errs.append(f"{path}: duplicate item {item!r} violates uniqueItems")
                    break
                seen.append(item)
        if "items" in schema and isinstance(schema["items"], dict):
            for idx, item in enumerate(value):
                errs.extend(_eval_json_schema(schema["items"], item, f"{path}[{idx}]"))

    if isinstance(value, dict):
        for req in schema.get("required", []):
            if req not in value:
                errs.append(f"{path}: missing required key {req!r}")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for k in value:
                if k not in props:
                    errs.append(f"{path}: unexpected additionalProperty {k!r}")
        for k, sub_schema in props.items():
            if k in value and isinstance(sub_schema, dict):
                errs.extend(_eval_json_schema(sub_schema, value[k], f"{path}.{k}"))

    if "if" in schema and "then" in schema:
        if not _eval_json_schema(schema["if"], value, path):
            errs.extend(_eval_json_schema(schema["then"], value, path))

    for sub in schema.get("allOf", []):
        if "if" in sub and "then" in sub:
            if not _eval_json_schema(sub["if"], value, path):
                errs.extend(_eval_json_schema(sub["then"], value, path))
        else:
            errs.extend(_eval_json_schema(sub, value, path))

    return errs


def _make_temp_workspace(target: Path) -> Path:
    shutil.copytree(TEMPLATE_DIR, target)
    return target


def _sample_ops() -> list[dict[str, Any]]:
    return [
        {
            "target": "decisions",
            "action": "add",
            "payload": {
                "id": "DEC-801",
                "track": "getting-started",
                "status": "CONFIRMED",
                "topic": "Ancestor symlink test",
                "reason": "Verify multi-level ancestor rejection.",
                "evidence": ["tests/test_differential_schemas_and_s01.py"],
                "archive_ref": "S14",
                "decided_at": "2026-12-31",
            },
        }
    ]


class ClosingS01S02S03Tests(unittest.TestCase):
    def test_s01_direct_parent_and_multilevel_ancestor_symlinks_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            real_parent = base / "real_parent" / "nested"
            real_ws = _make_temp_workspace(real_parent / "ws")

            # 1. Direct root symlink: base/direct_ws -> real_ws
            direct_link = base / "direct_ws"
            os.symlink(real_ws, direct_link)

            # 2. Parent symlink: base/parent_link -> real_parent; path = base/parent_link/ws
            parent_link = base / "parent_link"
            os.symlink(real_parent, parent_link)
            via_parent = parent_link / "ws"

            # 3. Multi-level ancestor symlink: base/a/mid_link -> base/real_parent; path = base/a/mid_link/nested/ws
            (base / "a").mkdir()
            mid_link = base / "a" / "mid_link"
            os.symlink(base / "real_parent", mid_link)
            via_multilevel = mid_link / "nested" / "ws"

            for label, bad_ws in (
                ("direct_root", direct_link),
                ("parent_symlink", via_parent),
                ("multilevel_ancestor", via_multilevel),
            ):
                ok_e, _, msgs_e = emit_delta.emit_delta(
                    bad_ws,
                    platform="antigravity",
                    track="getting-started",
                    session_id="S14",
                    operations=_sample_ops(),
                    delta_id="20261231-160000-antigravity-anc001",
                    created_at="2026-12-31T16:00:00Z",
                    reference_date=date(2026, 12, 31),
                )
                self.assertFalse(ok_e, f"emit_delta must block {label}")
                self.assertTrue(
                    any("Symbolic link ancestor" in m for m in msgs_e),
                    f"Expected ancestor symlink error for {label}, got {msgs_e}",
                )

                ok_m, msgs_m = merge_delta.merge_inbox(bad_ws, dry_run=True)
                self.assertFalse(ok_m, f"merge_inbox must block {label}")
                self.assertTrue(
                    any("Symbolic link ancestor" in m for m in msgs_m),
                    f"Expected merge_inbox ancestor symlink error for {label}, got {msgs_m}",
                )

            # Control: real non-symlink workspace succeeds
            ok_real, _, msgs_real = emit_delta.emit_delta(
                real_ws,
                platform="antigravity",
                track="getting-started",
                session_id="S14",
                operations=_sample_ops(),
                delta_id="20261231-160001-antigravity-anc002",
                created_at="2026-12-31T16:00:01Z",
                reference_date=date(2026, 12, 31),
                print_only=True,
            )
            self.assertTrue(ok_real, f"Control real_ws failed: {msgs_real}")

    def test_s02_atomic_create_exclusive_direct_collision_and_8thread_race(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            inbox = Path(td) / "inbox"
            inbox.mkdir()
            target = inbox / "20261231-160000-antigravity-race01.json"

            # Direct collision test: existing file is NEVER overwritten
            target.write_text('{"original": true}\n', encoding="utf-8")
            with self.assertRaises(FileExistsError):
                emit_delta._atomic_create_exclusive(target, '{"overwritten": true}\n')
            self.assertEqual(target.read_text(encoding="utf-8"), '{"original": true}\n')

            # Concurrent 8-thread race test on identical target path
            race_target = inbox / "20261231-160000-antigravity-race02.json"
            n_threads = 8
            barrier = threading.Barrier(n_threads)

            def _worker(idx: int) -> str:
                barrier.wait()
                try:
                    emit_delta._atomic_create_exclusive(race_target, f'{{"winner": {idx}}}\n')
                    return "WON"
                except FileExistsError:
                    return "EXISTS"

            with ThreadPoolExecutor(max_workers=n_threads) as pool:
                results = list(pool.map(_worker, range(n_threads)))

            self.assertEqual(results.count("WON"), 1)
            self.assertEqual(results.count("EXISTS"), n_threads - 1)
            self.assertTrue(race_target.is_file())
            self.assertEqual(list(inbox.glob("*.tmp")), [])

    def test_s03_differential_all_6_schemas_match_python_validators(self) -> None:
        def _load(name: str) -> dict[str, Any]:
            return json.loads((SCHEMAS_DIR / name).read_text(encoding="utf-8"))

        def _assert_agree(schema_name: str, validator_fn: Any, cases: list[tuple[str, Any, bool]]) -> None:
            schema = _load(schema_name)
            for label, doc, expected_valid in cases:
                s_errs = _eval_json_schema(schema, doc)
                p_errs = validator_fn(doc)
                self.assertEqual(
                    len(s_errs) == 0,
                    expected_valid,
                    f"[{schema_name}::{label}] schema evaluator expected={expected_valid}, errs={s_errs}",
                )
                self.assertEqual(
                    len(p_errs) == 0,
                    expected_valid,
                    f"[{schema_name}::{label}] Python validator expected={expected_valid}, errs={p_errs}",
                )
                self.assertEqual(
                    len(s_errs) == 0,
                    len(p_errs) == 0,
                    f"[{schema_name}::{label}] DRIFT between schema ({s_errs}) and Python ({p_errs})",
                )

        # 1. config.schema.json
        base_cfg = json.loads((TEMPLATE_DIR / ".ai" / "config.json").read_text(encoding="utf-8"))
        _assert_agree(
            "config.schema.json",
            validate_workspace.validate_config,
            [
                ("valid_template", base_cfg, True),
                ("bad_version", {**base_cfg, "schema_version": "2.0"}, False),
                ("bad_lang_enum", {**base_cfg, "default_language": "fr"}, False),
                ("bad_brain_repo_pattern", {**base_cfg, "brain_repo": "not-a-repo"}, False),
                ("missing_timezone", {k: v for k, v in base_cfg.items() if k != "timezone"}, False),
            ],
        )

        # 2. constraints.schema.json
        valid_con = {
            "schema_version": "1.0",
            "items": [
                {
                    "id": "CON-001",
                    "scope": "global",
                    "status": "active",
                    "rule": "Dilarang menyimpan data pribadi di repo publik.",
                    "immutable_verbatim": True,
                    "created_at": "2026-12-31",
                    "tags": ["privacy", "keamanan"],
                    "links": ["DEC-001"],
                }
            ],
        }
        _assert_agree(
            "constraints.schema.json",
            validate_workspace.validate_constraints,
            [
                ("valid_active", valid_con, True),
                ("bad_id_pattern", {"schema_version": "1.0", "items": [{**valid_con["items"][0], "id": "BAD-1"}]}, False),
                ("bad_status_enum", {"schema_version": "1.0", "items": [{**valid_con["items"][0], "status": "deleted"}]}, False),
                ("revoked_missing_reason", {"schema_version": "1.0", "items": [{**valid_con["items"][0], "status": "revoked"}]}, False),
                ("revoked_valid", {"schema_version": "1.0", "items": [{**valid_con["items"][0], "status": "revoked", "revoked_reason": "Diganti CON-002", "revoked_at": "2026-12-31"}]}, True),
                ("bad_tag_backtick", {"schema_version": "1.0", "items": [{**valid_con["items"][0], "tags": ["bad`tag"]}]}, False),
                ("duplicate_tags", {"schema_version": "1.0", "items": [{**valid_con["items"][0], "tags": ["dup", "dup"]}]}, False),
            ],
        )

        # 3. decisions.schema.json
        valid_dec = {
            "schema_version": "1.0",
            "items": [
                {
                    "id": "DEC-001",
                    "track": "core",
                    "status": "CONFIRMED",
                    "topic": "Gunakan Python stdlib",
                    "reason": "Menghindari dependensi eksternal.",
                    "evidence": ["benchmark"],
                    "archive_ref": "S01",
                    "decided_at": "2026-12-31",
                    "tags": ["stdlib", "arsitektur"],
                    "links": ["CON-001"],
                }
            ],
        }
        _assert_agree(
            "decisions.schema.json",
            validate_workspace.validate_decisions,
            [
                ("valid_confirmed", valid_dec, True),
                ("rejected_missing_reopen", {"schema_version": "1.0", "items": [{**valid_dec["items"][0], "status": "REJECTED"}]}, False),
                ("rejected_valid", {"schema_version": "1.0", "items": [{**valid_dec["items"][0], "status": "REJECTED", "reopen_condition": "Jika ada server gratis permanen"}]}, True),
                ("superseded_missing_by", {"schema_version": "1.0", "items": [{**valid_dec["items"][0], "status": "SUPERSEDED"}]}, False),
                ("empty_evidence", {"schema_version": "1.0", "items": [{**valid_dec["items"][0], "evidence": []}]}, False),
                ("bad_link_pattern", {"schema_version": "1.0", "items": [{**valid_dec["items"][0], "links": ["INVALID"]}]}, False),
            ],
        )

        # 4. facts.schema.json
        valid_fct = {
            "schema_version": "1.0",
            "items": [
                {
                    "id": "FCT-001",
                    "track": "core",
                    "epistemic_status": "verified",
                    "claim": "CORE_BUNDLE dibatasi maksimal 8192 byte.",
                    "source": "scripts/build_brain.py",
                    "verified_at": "2026-12-31",
                    "ttl_days": 90,
                    "tags": ["bundle", "mobile"],
                    "links": ["DEC-001"],
                }
            ],
        }
        _assert_agree(
            "facts.schema.json",
            validate_workspace.validate_facts,
            [
                ("valid_verified", valid_fct, True),
                ("valid_verified_url_control", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "source": "https://docs.python.org/3/"}]}, True),
                ("verified_forbidden_user_opinion", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "source": "user_opinion"}]}, False),
                ("verified_forbidden_user_unverified_claim", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "source": "user_unverified_claim"}]}, False),
                ("verified_forbidden_assumption", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "source": "assumption"}]}, False),
                ("verified_forbidden_empty_source", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "source": ""}]}, False),
                ("verified_missing_ttl", {"schema_version": "1.0", "items": [{k: v for k, v in valid_fct["items"][0].items() if k != "ttl_days"}]}, False),
                ("ttl_boundary_zero", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "ttl_days": 0}]}, False),
                ("ttl_boundary_max_exceeded", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "ttl_days": 3651}]}, False),
                ("valid_hypothesis", {"schema_version": "1.0", "items": [{"id": "HYP-001", "track": "core", "epistemic_status": "hypothesis", "claim": "Perlu diuji pada beban 5000 item.", "source": "catatan-uji"}]}, True),
                ("hypothesis_user_opinion_quarantined_allowed", {"schema_version": "1.0", "items": [{"id": "HYP-002", "track": "core", "epistemic_status": "hypothesis", "claim": "Opini pengguna dikarantina sebagai hipotesis.", "source": "user_opinion"}]}, True),
                ("refuted_missing_reason", {"schema_version": "1.0", "items": [{**valid_fct["items"][0], "epistemic_status": "refuted"}]}, False),
            ],
        )

        # 5. track-state.schema.json
        valid_track = {
            "schema_version": "1.0",
            "slug": "getting-started",
            "title": "Onboarding Track",
            "stage": "ACTIVE",
            "goal": "Menyelesaikan setup awal workspace.",
            "done_when": "Semua validator lulus 100%.",
            "out_of_scope": ["server berbayar"],
            "updated_at": "2026-12-31",
            "tried_hypotheses": [
                {
                    "problem_id": "PROB-01",
                    "attempt": 1,
                    "hypothesis_hash": "abc12345",
                    "summary": "Uji coba pendekatan pertama.",
                    "outcome": "failed",
                    "reason": "Timeout",
                    "recorded_at": "2026-12-31",
                }
            ],
        }
        _assert_agree(
            "track-state.schema.json",
            lambda d: validate_workspace.validate_track_state(d, "getting-started"),
            [
                ("valid_track", valid_track, True),
                ("bad_stage_enum", {**valid_track, "stage": "UNKNOWN"}, False),
                ("attempt_boundary_3", {**valid_track, "tried_hypotheses": [{**valid_track["tried_hypotheses"][0], "attempt": 3}]}, False),
                ("bad_problem_id", {**valid_track, "tried_hypotheses": [{**valid_track["tried_hypotheses"][0], "problem_id": "P1"}]}, False),
                ("too_many_skills", {**valid_track, "active_skills": ["a", "b", "c", "d"]}, False),
            ],
        )

        # 6. delta.schema.json
        base_delta = {
            "schema_version": "1.0",
            "delta_id": "20261231-160000-antigravity-ab12cd",
            "source_platform": "antigravity",
            "track": "getting-started",
            "session_id": "S14",
            "created_at": "2026-12-31T16:00:00Z",
            "operations": [
                {
                    "target": "decisions",
                    "action": "add",
                    "payload": {
                        "id": "DEC-001",
                        "status": "CONFIRMED",
                        "topic": "Valid delta",
                        "reason": "Memenuhi kontrak skema penuh.",
                        "evidence": ["test"],
                    },
                }
            ],
        }
        _assert_agree(
            "delta.schema.json",
            validate_workspace.validate_delta,
            [
                ("valid_decision_add", base_delta, True),
                ("bad_delta_id_short", {**base_delta, "delta_id": "20261231-160000-antigravity-a1"}, False),
                ("bad_platform_enum", {**base_delta, "source_platform": "unknown"}, False),
                ("empty_operations", {**base_delta, "operations": []}, False),
                ("wrong_op_key_data", {**base_delta, "operations": [{"target": "decisions", "action": "add", "data": {}}]}, False),
                ("cond_facts_add_missing_claim", {**base_delta, "operations": [{"target": "facts", "action": "add", "payload": {"id": "FCT-001", "epistemic_status": "verified", "source": "src"}}]}, False),
                ("cond_archive_append_valid", {**base_delta, "operations": [{"target": "archive", "action": "append", "payload": {"summary": "Ringkasan sesi S14"}}]}, True),
                ("cond_lessons_append_missing_rule", {**base_delta, "operations": [{"target": "lessons", "action": "append", "payload": {"context": "only context"}}]}, False),
            ],
        )

    def test_s03_evaluator_supports_every_keyword_in_all_6_schemas(self) -> None:
        schema_files = sorted(SCHEMAS_DIR.glob("*.json"))
        self.assertEqual(len(schema_files), 6)
        used_keywords: set[str] = set()
        for sf in schema_files:
            _collect_schema_keywords(json.loads(sf.read_text(encoding="utf-8")), used_keywords)
        unsupported = used_keywords - SUPPORTED_SCHEMA_KEYWORDS
        self.assertEqual(
            unsupported,
            set(),
            f"_eval_json_schema is missing keyword support for: {sorted(unsupported)}",
        )
        # Verify 'not' keyword is present in schemas and actively enforced by evaluator
        self.assertIn("not", used_keywords)
        self.assertEqual(_eval_json_schema({"not": {"enum": ["user_opinion"]}}, "https://example.com"), [])
        self.assertTrue(_eval_json_schema({"not": {"enum": ["user_opinion"]}}, "user_opinion"))
        # Fail-closed guard: unknown keyword raises ValueError instead of silently ignoring
        with self.assertRaises(ValueError):
            _eval_json_schema({"dependentRequired": {"a": ["b"]}}, {"a": 1})


if __name__ == "__main__":
    unittest.main()
