#!/usr/bin/env python3
"""Deterministic schema, epistemic, loop-breaker, and security validator for a user repo-proyek."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

from build_dashboard import MAX_DASHBOARD_LINES, _parse_iso_date, sync_dashboard

MAX_AGENTS_BYTES = 24000

RE_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
RE_CON_ID = re.compile(r"^CON-[0-9]{3,}$")
RE_DEC_ID = re.compile(r"^DEC-[0-9]{3,}$")
RE_FACT_ID = re.compile(r"^(FCT|HYP)-[0-9]{3,}$")
RE_FCT_ONLY = re.compile(r"^FCT-[0-9]{3,}$")
RE_HYP_ONLY = re.compile(r"^HYP-[0-9]{3,}$")
RE_ISO_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
RE_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
RE_PROB_ID = re.compile(r"^PROB-[0-9]{2,}$")
RE_DELTA_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[a-z0-9-]+-[a-z0-9]{4,}$")
RE_SESSION_ID = re.compile(r"^S[0-9]{2,}$")
RE_LINK_ID = re.compile(r"^((CON|DEC|FCT|HYP)-[0-9]{3,}|S[0-9]{2,})$")

MAX_TAGS_PER_ITEM = 12
MAX_LINKS_PER_ITEM = 16

FORBIDDEN_VERIFIED_SOURCES = {"user_opinion", "user_unverified_claim", "assumption", ""}

VALID_PLATFORMS = {"chatgpt", "claude", "antigravity", "github-mobile", "other"}
VALID_TIERS = {"auto", "1", "2", "3"}
VALID_STAGES = {"ACTIVE", "WAITING_USER", "ESCALATION_REQUIRED", "DONE", "PAUSED"}
VALID_DELTA_TARGET_ACTIONS: dict[str, set[str]] = {
    "constraints": {"add", "revoke"},
    "decisions": {"add", "supersede"},
    "facts": {"add", "refresh", "revoke"},
    "track_state": {"update_track", "record_attempt", "reset_attempts"},
    "archive": {"append"},
    "lessons": {"append"},
}

REQUIRED_DELTA_PAYLOAD_KEYS: dict[tuple[str, str], tuple[str, ...]] = {
    ("constraints", "add"): ("id", "scope", "rule"),
    ("constraints", "revoke"): ("id", "revoked_reason"),
    ("decisions", "add"): ("id", "status", "topic", "reason", "evidence"),
    ("decisions", "supersede"): ("id", "superseded_by"),
    ("facts", "add"): ("id", "epistemic_status", "claim", "source"),
    ("facts", "refresh"): ("id", "verified_at"),
    ("facts", "revoke"): ("id", "refuted_reason"),
    ("track_state", "update_track"): (),
    ("track_state", "record_attempt"): ("problem_id", "hypothesis_hash", "summary", "outcome"),
    ("track_state", "reset_attempts"): ("problem_id", "reason"),
    ("archive", "append"): ("summary",),
    ("lessons", "append"): (),
}

SECRET_PATTERNS = (
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)

REQUIRED_WORKSPACE_FILES = (
    "AGENTS.md",
    "DASHBOARD.md",
    "PROFILE.md",
    "LESSONS.md",
    ".ai/config.json",
    ".ai/memory/constraints.json",
    ".ai/memory/decisions.json",
    ".ai/memory/facts.json",
    ".ai/memory/index.json",
    ".ai/memory/search/catalog.json",
    ".ai/memory/search/inverted_index.json",
    ".ai/memory/search/graph.json",
    ".ai/memory/search/archive_index.json",
    ".ai/sessions/archive.md",
    ".github/workflows/brain-sync.yml",
)


def _is_valid_iso_date_prefix(value: Any, exact_date: bool = False) -> bool:
    if not isinstance(value, str):
        return False
    if exact_date:
        if not RE_ISO_DATE.match(value):
            return False
    else:
        if len(value) < 10 or not RE_ISO_DATE.match(value[:10]):
            return False
    try:
        date.fromisoformat(value[:10])
    except ValueError:
        return False
    return True


def _check_allowed_keys(obj: dict[str, Any], allowed: set[str], required: set[str], label: str) -> list[str]:
    errors: list[str] = []
    missing = sorted(required - set(obj.keys()))
    extra = sorted(set(obj.keys()) - allowed)
    if missing:
        errors.append(f"{label}: missing required keys {missing}.")
    if extra:
        errors.append(f"{label}: unexpected keys {extra}.")
    return errors


def _validate_tags_and_links(obj: dict[str, Any], label: str) -> list[str]:
    errors: list[str] = []
    if "tags" in obj:
        tags = obj["tags"]
        if not isinstance(tags, list) or len(tags) > MAX_TAGS_PER_ITEM:
            errors.append(f"{label}: tags must be a list of <= {MAX_TAGS_PER_ITEM} strings.")
        else:
            seen_tags: set[str] = set()
            for t in tags:
                if (
                    not isinstance(t, str)
                    or len(t) > 40
                    or len(t.strip()) < 2
                    or "\n" in t
                    or "\r" in t
                    or "`" in t
                ):
                    errors.append(
                        f"{label}: each tag must be a single-line string without backticks (2..40 chars), got {t!r}."
                    )
                else:
                    norm = " ".join(t.strip().lower().split())
                    if norm in seen_tags:
                        errors.append(f"{label}: duplicate tag '{t}'.")
                    seen_tags.add(norm)
    if "links" in obj:
        links = obj["links"]
        if not isinstance(links, list) or len(links) > MAX_LINKS_PER_ITEM:
            errors.append(f"{label}: links must be a list of <= {MAX_LINKS_PER_ITEM} entity IDs.")
        else:
            seen_links: set[str] = set()
            for lk in links:
                if not isinstance(lk, str) or not RE_LINK_ID.match(lk):
                    errors.append(f"{label}: invalid link id '{lk}' (expected CON/DEC/FCT/HYP-xxx or Sxx).")
                elif lk in seen_links:
                    errors.append(f"{label}: duplicate link id '{lk}'.")
                else:
                    seen_links.add(lk)
    return errors


def validate_config(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["config.json must be a JSON object."]
    required = {
        "schema_version",
        "brain_repo",
        "brain_version",
        "owner_handle",
        "language",
        "timezone",
        "default_tier",
        "tier3_require_pr",
    }
    errors = _check_allowed_keys(data, required, required, ".ai/config.json")
    if errors:
        return errors

    if data["schema_version"] != "1.0":
        errors.append(".ai/config.json: schema_version must be '1.0'.")
    if not isinstance(data["brain_repo"], str) or not RE_REPO.match(data["brain_repo"]):
        errors.append(".ai/config.json: brain_repo must match 'owner/repo'.")
    if not isinstance(data["brain_version"], str) or not data["brain_version"]:
        errors.append(".ai/config.json: brain_version must be a non-empty string.")
    if not isinstance(data["owner_handle"], str) or not data["owner_handle"]:
        errors.append(".ai/config.json: owner_handle must be a non-empty string.")
    if not isinstance(data["language"], str) or not (2 <= len(data["language"]) <= 10):
        errors.append(".ai/config.json: language must be 2..10 chars.")
    if not isinstance(data["timezone"], str) or len(data["timezone"]) < 3:
        errors.append(".ai/config.json: timezone must be >= 3 chars.")
    if not isinstance(data["default_tier"], str) or data["default_tier"] not in VALID_TIERS:
        errors.append(f".ai/config.json: invalid default_tier '{data['default_tier']}'.")
    if not isinstance(data["tier3_require_pr"], bool):
        errors.append(".ai/config.json: tier3_require_pr must be boolean.")
    return errors


def validate_constraints(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["constraints.json must be a JSON object."]
    errors = _check_allowed_keys(data, {"schema_version", "items"}, {"schema_version", "items"}, "constraints.json")
    if errors:
        return errors
    if data["schema_version"] != "1.0":
        errors.append("constraints.json: schema_version must be '1.0'.")
    if not isinstance(data["items"], list):
        return errors + ["constraints.json: items must be a list."]

    seen_ids: set[str] = set()
    allowed = {
        "id",
        "scope",
        "rule",
        "status",
        "immutable_verbatim",
        "created_at",
        "revoked_at",
        "revoked_reason",
        "tags",
        "links",
    }
    required = {"id", "scope", "rule", "status", "immutable_verbatim", "created_at"}
    for idx, item in enumerate(data["items"]):
        label = f"constraints.json[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: must be an object.")
            continue
        errors.extend(_check_allowed_keys(item, allowed, required, label))
        errors.extend(_validate_tags_and_links(item, label))
        cid = item.get("id")
        if not isinstance(cid, str) or not RE_CON_ID.match(cid):
            errors.append(f"{label}: invalid id '{cid}' (expected CON-xxx).")
        elif cid in seen_ids:
            errors.append(f"{label}: duplicate constraint id '{cid}'.")
        else:
            seen_ids.add(cid)
        if not isinstance(item.get("scope"), str) or not item.get("scope"):
            errors.append(f"{label}: scope must be a non-empty string.")
        if not isinstance(item.get("rule"), str) or len(item.get("rule", "")) < 5:
            errors.append(f"{label}: rule must be >= 5 chars.")
        if item.get("immutable_verbatim") is not True:
            errors.append(f"{label}: immutable_verbatim must be true.")
        if not _is_valid_iso_date_prefix(item.get("created_at")):
            errors.append(f"{label}: created_at must be a valid ISO date (YYYY-MM-DD...).")
        status = item.get("status")
        if not isinstance(status, str) or status not in {"active", "revoked"}:
            errors.append(f"{label}: invalid status '{status}'.")
        elif status == "revoked":
            if not _is_valid_iso_date_prefix(item.get("revoked_at")):
                errors.append(f"{label}: revoked constraint requires valid ISO date revoked_at.")
            if not isinstance(item.get("revoked_reason"), str) or len(item.get("revoked_reason", "")) < 3:
                errors.append(f"{label}: revoked constraint requires revoked_reason (>= 3 chars).")
    return errors


def validate_decisions(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["decisions.json must be a JSON object."]
    errors = _check_allowed_keys(data, {"schema_version", "items"}, {"schema_version", "items"}, "decisions.json")
    if errors:
        return errors
    if data["schema_version"] != "1.0":
        errors.append("decisions.json: schema_version must be '1.0'.")
    if not isinstance(data["items"], list):
        return errors + ["decisions.json: items must be a list."]

    seen_ids: set[str] = set()
    superseded_edges: dict[str, str] = {}
    allowed = {
        "id",
        "track",
        "status",
        "topic",
        "reason",
        "evidence",
        "reopen_condition",
        "superseded_by",
        "archive_ref",
        "decided_at",
        "tags",
        "links",
    }
    required = {"id", "track", "status", "topic", "reason", "evidence", "archive_ref", "decided_at"}
    for idx, item in enumerate(data["items"]):
        label = f"decisions.json[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: must be an object.")
            continue
        errors.extend(_check_allowed_keys(item, allowed, required, label))
        errors.extend(_validate_tags_and_links(item, label))
        did = item.get("id")
        if not isinstance(did, str) or not RE_DEC_ID.match(did):
            errors.append(f"{label}: invalid id '{did}' (expected DEC-xxx).")
        elif did in seen_ids:
            errors.append(f"{label}: duplicate decision id '{did}'.")
        else:
            seen_ids.add(did)
        if not isinstance(item.get("track"), str) or not item.get("track"):
            errors.append(f"{label}: track must be non-empty.")
        if not isinstance(item.get("topic"), str) or len(item.get("topic", "")) < 3:
            errors.append(f"{label}: topic must be >= 3 chars.")
        if not isinstance(item.get("reason"), str) or len(item.get("reason", "")) < 5:
            errors.append(f"{label}: reason must be >= 5 chars.")
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence or not all(isinstance(e, str) and len(e) >= 2 for e in evidence):
            errors.append(f"{label}: evidence must be a non-empty list of strings (>= 2 chars).")
        if not isinstance(item.get("archive_ref"), str) or len(item.get("archive_ref", "")) < 2:
            errors.append(f"{label}: archive_ref must be >= 2 chars.")
        if not _is_valid_iso_date_prefix(item.get("decided_at")):
            errors.append(f"{label}: decided_at must be a valid ISO date (YYYY-MM-DD...).")
        status = item.get("status")
        if not isinstance(status, str) or status not in {"CONFIRMED", "REJECTED", "SUPERSEDED"}:
            errors.append(f"{label}: invalid status '{status}'.")
        elif status == "REJECTED":
            if not isinstance(item.get("reopen_condition"), str) or len(item.get("reopen_condition", "")) < 5:
                errors.append(f"{label}: REJECTED decision requires reopen_condition (>= 5 chars).")
        elif status == "SUPERSEDED":
            sup = item.get("superseded_by")
            if not isinstance(sup, str) or not RE_DEC_ID.match(sup):
                errors.append(f"{label}: SUPERSEDED decision requires valid superseded_by (DEC-xxx).")
            elif isinstance(did, str):
                if sup == did:
                    errors.append(f"{label}: decision '{did}' cannot supersede itself.")
                else:
                    superseded_edges[did] = sup

    # Verify superseded_by references exist and contain no cycles (K-6)
    for src, target in superseded_edges.items():
        if target not in seen_ids:
            errors.append(f"decisions.json: '{src}' superseded_by non-existent decision '{target}'.")
            continue
        visited: set[str] = {src}
        curr: str | None = target
        while curr is not None:
            if curr in visited:
                errors.append(f"decisions.json: circular superseded_by chain detected involving '{src}'.")
                break
            visited.add(curr)
            curr = superseded_edges.get(curr)

    return errors


def validate_facts(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["facts.json must be a JSON object."]
    errors = _check_allowed_keys(data, {"schema_version", "items"}, {"schema_version", "items"}, "facts.json")
    if errors:
        return errors
    if data["schema_version"] != "1.0":
        errors.append("facts.json: schema_version must be '1.0'.")
    if not isinstance(data["items"], list):
        return errors + ["facts.json: items must be a list."]

    seen_ids: set[str] = set()
    allowed = {
        "id",
        "track",
        "epistemic_status",
        "claim",
        "source",
        "verified_at",
        "ttl_days",
        "needs_verification",
        "refuted_reason",
        "tags",
        "links",
    }
    required = {"id", "track", "epistemic_status", "claim", "source"}
    for idx, item in enumerate(data["items"]):
        label = f"facts.json[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: must be an object.")
            continue
        errors.extend(_check_allowed_keys(item, allowed, required, label))
        errors.extend(_validate_tags_and_links(item, label))
        fid = item.get("id")
        if not isinstance(fid, str) or not RE_FACT_ID.match(fid):
            errors.append(f"{label}: invalid id '{fid}' (expected FCT-xxx or HYP-xxx).")
        elif fid in seen_ids:
            errors.append(f"{label}: duplicate fact/hypothesis id '{fid}'.")
        else:
            seen_ids.add(fid)
        if not isinstance(item.get("track"), str) or not item.get("track"):
            errors.append(f"{label}: track must be non-empty.")
        if not isinstance(item.get("claim"), str) or len(item.get("claim", "")) < 5:
            errors.append(f"{label}: claim must be >= 5 chars.")
        source = item.get("source")
        if not isinstance(source, str) or len(source) < 3:
            errors.append(f"{label}: source must be >= 3 chars.")

        status = item.get("epistemic_status")
        if not isinstance(status, str) or status not in {"verified", "hypothesis", "refuted"}:
            errors.append(f"{label}: invalid epistemic_status '{status}'.")
        elif status == "verified":
            if isinstance(fid, str) and not RE_FCT_ONLY.match(fid):
                errors.append(f"{label}: verified fact id must start with 'FCT-'.")
            if isinstance(source, str) and source.strip().lower() in FORBIDDEN_VERIFIED_SOURCES:
                errors.append(f"{label}: Anti-MIST violation — verified fact cannot use opinion source '{source}'.")
            if not _is_valid_iso_date_prefix(item.get("verified_at"), exact_date=True):
                errors.append(f"{label}: verified fact requires valid calendar date verified_at (YYYY-MM-DD).")
            ttl = item.get("ttl_days")
            if not isinstance(ttl, int) or isinstance(ttl, bool) or not (1 <= ttl <= 3650):
                errors.append(f"{label}: verified fact requires integer ttl_days (1..3650).")
        elif status == "hypothesis":
            if isinstance(fid, str) and not RE_HYP_ONLY.match(fid):
                errors.append(f"{label}: hypothesis id must start with 'HYP-'.")
        elif status == "refuted":
            if not isinstance(item.get("refuted_reason"), str) or len(item.get("refuted_reason", "")) < 3:
                errors.append(f"{label}: refuted fact/hypothesis requires refuted_reason (>= 3 chars).")
        if "needs_verification" in item and not isinstance(item["needs_verification"], bool):
            errors.append(f"{label}: needs_verification must be boolean.")
        if "refuted_reason" in item and (not isinstance(item["refuted_reason"], str) or len(item["refuted_reason"]) < 3):
            errors.append(f"{label}: refuted_reason must be >= 3 chars.")
    return errors


def validate_track_state(data: Any, expected_slug: str | None = None) -> list[str]:
    if not isinstance(data, dict):
        return ["track state.json must be a JSON object."]
    allowed = {
        "schema_version",
        "slug",
        "title",
        "stage",
        "goal",
        "done_when",
        "out_of_scope",
        "active_skills",
        "next_step",
        "updated_at",
        "tried_hypotheses",
    }
    required = {
        "schema_version",
        "slug",
        "title",
        "stage",
        "goal",
        "done_when",
        "out_of_scope",
        "updated_at",
        "tried_hypotheses",
    }
    label = f"tracks/{expected_slug or data.get('slug', '?')}/state.json"
    errors = _check_allowed_keys(data, allowed, required, label)
    if errors:
        return errors

    if data["schema_version"] != "1.0":
        errors.append(f"{label}: schema_version must be '1.0'.")
    slug = data["slug"]
    if not isinstance(slug, str) or not RE_SLUG.match(slug):
        errors.append(f"{label}: invalid slug '{slug}'.")
    elif expected_slug and slug != expected_slug:
        errors.append(f"{label}: slug '{slug}' does not match directory '{expected_slug}'.")
    if not isinstance(data["title"], str) or len(data["title"]) < 3:
        errors.append(f"{label}: title must be >= 3 chars.")
    if not isinstance(data["stage"], str) or data["stage"] not in VALID_STAGES:
        errors.append(f"{label}: invalid stage '{data['stage']}'.")
    if not isinstance(data["goal"], str) or len(data["goal"]) < 5:
        errors.append(f"{label}: goal must be >= 5 chars.")
    if not isinstance(data["done_when"], str) or len(data["done_when"]) < 5:
        errors.append(f"{label}: done_when must be >= 5 chars.")
    oos = data["out_of_scope"]
    if not isinstance(oos, list) or not all(isinstance(x, str) and len(x) >= 2 for x in oos):
        errors.append(f"{label}: out_of_scope must be a list of strings (>= 2 chars).")
    if "active_skills" in data:
        ask = data["active_skills"]
        if not isinstance(ask, list) or len(ask) > 3 or not all(isinstance(x, str) and x for x in ask):
            errors.append(f"{label}: active_skills must be a list of <= 3 skill IDs.")
    if "next_step" in data and not isinstance(data["next_step"], str):
        errors.append(f"{label}: next_step must be a string.")
    if not _is_valid_iso_date_prefix(data["updated_at"]):
        errors.append(f"{label}: updated_at must be a valid ISO date (YYYY-MM-DD...).")

    hyps = data["tried_hypotheses"]
    if not isinstance(hyps, list):
        return errors + [f"{label}: tried_hypotheses must be a list."]

    hyp_allowed = {"problem_id", "attempt", "hypothesis_hash", "summary", "outcome", "reason", "recorded_at"}
    hyp_required = {"problem_id", "attempt", "hypothesis_hash", "summary", "outcome", "recorded_at"}

    failures_by_prob: dict[str, list[str]] = {}
    for idx, hyp in enumerate(hyps):
        hlabel = f"{label}.tried_hypotheses[{idx}]"
        if not isinstance(hyp, dict):
            errors.append(f"{hlabel}: must be an object.")
            continue
        errors.extend(_check_allowed_keys(hyp, hyp_allowed, hyp_required, hlabel))
        pid = hyp.get("problem_id")
        if not isinstance(pid, str) or not RE_PROB_ID.match(pid):
            errors.append(f"{hlabel}: invalid problem_id '{pid}' (expected PROB-xx).")
        attempt = hyp.get("attempt")
        if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt not in (1, 2):
            errors.append(f"{hlabel}: attempt must be 1 or 2.")
        hhash = hyp.get("hypothesis_hash")
        if not isinstance(hhash, str) or len(hhash) < 6:
            errors.append(f"{hlabel}: hypothesis_hash must be >= 6 chars.")
        if not isinstance(hyp.get("summary"), str) or len(hyp.get("summary", "")) < 5:
            errors.append(f"{hlabel}: summary must be >= 5 chars.")
        outcome = hyp.get("outcome")
        if not isinstance(outcome, str) or outcome not in {"failed", "succeeded"}:
            errors.append(f"{hlabel}: invalid outcome '{outcome}'.")
        if "reason" in hyp and not isinstance(hyp["reason"], str):
            errors.append(f"{hlabel}: reason must be a string.")
        if not _is_valid_iso_date_prefix(hyp.get("recorded_at")):
            errors.append(f"{hlabel}: recorded_at must be a valid ISO date (YYYY-MM-DD...).")

        if isinstance(pid, str) and isinstance(hhash, str):
            if outcome == "failed":
                failures_by_prob.setdefault(pid, []).append(hhash)
            elif outcome == "succeeded":
                failures_by_prob.pop(pid, None)

    for pid, hashes in failures_by_prob.items():
        has_dup_hash = len(hashes) != len(set(hashes))
        if (len(hashes) >= 2 or has_dup_hash) and data.get("stage") != "ESCALATION_REQUIRED":
            errors.append(
                f"{label}: Loop Breaker violation for '{pid}' "
                f"(failed={len(hashes)}, duplicate_hash={has_dup_hash}) requires stage='ESCALATION_REQUIRED'."
            )
    return errors


def validate_delta(data: Any, source_name: str = "delta.json") -> list[str]:
    if not isinstance(data, dict):
        return [f"{source_name}: must be a JSON object."]
    required = {"schema_version", "delta_id", "source_platform", "track", "session_id", "created_at", "operations"}
    errors = _check_allowed_keys(data, required, required, source_name)
    if errors:
        return errors

    if data["schema_version"] != "1.0":
        errors.append(f"{source_name}: schema_version must be '1.0'.")
    if not isinstance(data["delta_id"], str) or not RE_DELTA_ID.match(data["delta_id"]):
        errors.append(f"{source_name}: invalid delta_id '{data['delta_id']}'.")
    if not isinstance(data["source_platform"], str) or data["source_platform"] not in VALID_PLATFORMS:
        errors.append(f"{source_name}: invalid source_platform '{data['source_platform']}'.")
    if not isinstance(data["track"], str) or not RE_SLUG.match(data["track"]):
        errors.append(f"{source_name}: invalid track '{data['track']}'.")
    if not isinstance(data["session_id"], str) or not RE_SESSION_ID.match(data["session_id"]):
        errors.append(f"{source_name}: invalid session_id '{data['session_id']}'.")
    if not _is_valid_iso_date_prefix(data["created_at"]):
        errors.append(f"{source_name}: created_at must be a valid ISO date (YYYY-MM-DD...).")

    ops = data["operations"]
    if not isinstance(ops, list) or not ops:
        return errors + [f"{source_name}: operations must be a non-empty list."]

    for idx, op in enumerate(ops):
        olabel = f"{source_name}.operations[{idx}]"
        if not isinstance(op, dict):
            errors.append(f"{olabel}: must be an object.")
            continue
        errors.extend(_check_allowed_keys(op, {"target", "action", "payload"}, {"target", "action", "payload"}, olabel))
        target = op.get("target")
        action = op.get("action")
        if not isinstance(target, str) or target not in VALID_DELTA_TARGET_ACTIONS:
            errors.append(f"{olabel}: invalid target '{target}'.")
            continue
        if not isinstance(action, str) or action not in VALID_DELTA_TARGET_ACTIONS[target]:
            errors.append(f"{olabel}: action '{action}' is not valid for target '{target}'.")
            continue
        payload = op.get("payload")
        if not isinstance(payload, dict):
            errors.append(f"{olabel}: payload must be a JSON object.")
            continue

        req_keys = REQUIRED_DELTA_PAYLOAD_KEYS.get((target, action), ())
        missing_keys = [k for k in req_keys if k not in payload]
        if missing_keys:
            errors.append(f"{olabel} ({target}.{action}): payload missing required keys {missing_keys}.")
        if target == "decisions" and action == "add":
            if payload.get("status") not in {"CONFIRMED", "REJECTED"}:
                errors.append(
                    f"{olabel} (decisions.add): status must be 'CONFIRMED' or 'REJECTED' "
                    f"(got {payload.get('status')!r}; use decisions.supersede to supersede)."
                )
        if target == "facts" and action == "add":
            if payload.get("epistemic_status") not in {"verified", "hypothesis"}:
                errors.append(
                    f"{olabel} (facts.add): epistemic_status must be 'verified' or 'hypothesis' "
                    f"(got {payload.get('epistemic_status')!r}; use facts.revoke to refute)."
                )
        if target == "lessons" and action == "append":
            rule_val = payload.get("rule") or payload.get("lesson")
            if not isinstance(rule_val, str) or len(rule_val.strip()) < 3:
                errors.append(f"{olabel} (lessons.append): payload requires 'rule' (>= 3 chars).")
        if (target, action) in {
            ("constraints", "add"),
            ("decisions", "add"),
            ("facts", "add"),
            ("facts", "refresh"),
            ("archive", "append"),
        }:
            errors.extend(_validate_tags_and_links(payload, f"{olabel} ({target}.{action})"))
    return errors


def validate_workspace(
    workspace: Path,
    check_dashboard: bool = True,
    as_of: date | None = None,
) -> list[str]:
    errors: list[str] = []

    # 1. Required files
    for rel in REQUIRED_WORKSPACE_FILES:
        if not (workspace / rel).is_file():
            errors.append(f"Missing required workspace file: {rel}")

    # 2. AGENTS.md size cap
    agents_path = workspace / "AGENTS.md"
    if agents_path.is_file():
        size = len(agents_path.read_bytes())
        if size > MAX_AGENTS_BYTES:
            errors.append(f"AGENTS.md is {size} bytes (limit: {MAX_AGENTS_BYTES} bytes).")

    # 3. Validate JSON contracts (including index.json and search/*.json integrity even when --no-dashboard-check)
    json_checks = (
        (".ai/config.json", validate_config),
        (".ai/memory/constraints.json", validate_constraints),
        (".ai/memory/decisions.json", validate_decisions),
        (".ai/memory/facts.json", validate_facts),
    )
    for rel, validator in json_checks:
        path = workspace / rel
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in {rel}: {exc}")
            continue
        errors.extend(validator(data))

    effective_as_of = as_of
    index_path = workspace / ".ai" / "memory" / "index.json"
    if index_path.is_file():
        try:
            index_data = json.loads(index_path.read_text(encoding="utf-8"))
            if not isinstance(index_data, dict):
                errors.append(".ai/memory/index.json must be a JSON object.")
            elif effective_as_of is None:
                recorded_as_of = _parse_iso_date(index_data.get("as_of_date"))
                if recorded_as_of is not None:
                    effective_as_of = recorded_as_of
        except json.JSONDecodeError as exc:
            errors.append(f"Invalid JSON in .ai/memory/index.json: {exc}")

    search_objs: dict[str, dict[str, Any]] = {}
    for search_rel in (
        ".ai/memory/search/catalog.json",
        ".ai/memory/search/inverted_index.json",
        ".ai/memory/search/graph.json",
        ".ai/memory/search/archive_index.json",
    ):
        spath = workspace / search_rel
        if spath.is_file():
            try:
                sdata = json.loads(spath.read_text(encoding="utf-8"))
                if not isinstance(sdata, dict):
                    errors.append(f"{search_rel} must be a JSON object.")
                else:
                    search_objs[search_rel] = sdata
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON in {search_rel}: {exc}")

    # Cross-index integrity check (S-04): verify postings, doc_lengths, graph adjacency, & archive_index exist in catalog
    if ".ai/memory/search/catalog.json" in search_objs:
        cat_items = search_objs[".ai/memory/search/catalog.json"].get("items", [])
        if not isinstance(cat_items, list):
            errors.append(".ai/memory/search/catalog.json: 'items' must be a list.")
        else:
            catalog_ids: set[str] = set()
            for idx_i, item in enumerate(cat_items):
                if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
                    errors.append(f".ai/memory/search/catalog.json: items[{idx_i}] missing valid string 'id'.")
                    continue
                if item["id"] in catalog_ids:
                    errors.append(f".ai/memory/search/catalog.json: duplicate item id '{item['id']}'.")
                catalog_ids.add(item["id"])

            inv_obj = search_objs.get(".ai/memory/search/inverted_index.json")
            if inv_obj is not None:
                doc_lengths = inv_obj.get("doc_lengths", {})
                if isinstance(doc_lengths, dict):
                    for doc_id in doc_lengths:
                        if doc_id not in catalog_ids:
                            errors.append(
                                f".ai/memory/search/inverted_index.json: doc_lengths references unknown id '{doc_id}'."
                            )
                postings = inv_obj.get("postings", {})
                if isinstance(postings, dict):
                    for term, plist in postings.items():
                        if isinstance(plist, dict):
                            for doc_id in plist:
                                if doc_id not in catalog_ids:
                                    errors.append(
                                        f".ai/memory/search/inverted_index.json: posting '{term}' references unknown id '{doc_id}'."
                                    )

            graph_obj = search_objs.get(".ai/memory/search/graph.json")
            if graph_obj is not None:
                adj = graph_obj.get("adjacency", {})
                if isinstance(adj, dict):
                    for node_id, edges in adj.items():
                        if node_id not in catalog_ids:
                            errors.append(
                                f".ai/memory/search/graph.json: adjacency node '{node_id}' missing from catalog."
                            )
                        if isinstance(edges, list):
                            for edge in edges:
                                tgt = edge.get("target") if isinstance(edge, dict) else None
                                if isinstance(tgt, str) and tgt not in catalog_ids:
                                    errors.append(
                                        f".ai/memory/search/graph.json: edge '{node_id}->{tgt}' points outside catalog."
                                    )

            arch_obj = search_objs.get(".ai/memory/search/archive_index.json")
            if arch_obj is not None:
                sessions = arch_obj.get("sessions", [])
                if isinstance(sessions, list):
                    for sess in sessions:
                        sid = sess.get("id") if isinstance(sess, dict) else None
                        if isinstance(sid, str) and sid not in catalog_ids:
                            errors.append(
                                f".ai/memory/search/archive_index.json: session '{sid}' missing from catalog."
                            )

    # 4. Validate tracks/*/state.json
    tracks_dir = workspace / "tracks"
    if tracks_dir.is_dir():
        for track_dir in sorted(p for p in tracks_dir.iterdir() if p.is_dir()):
            state_path = track_dir / "state.json"
            if not state_path.is_file():
                errors.append(f"Track directory 'tracks/{track_dir.name}' is missing state.json.")
                continue
            try:
                state_data = json.loads(state_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON in tracks/{track_dir.name}/state.json: {exc}")
                continue
            errors.extend(validate_track_state(state_data, expected_slug=track_dir.name))

    # 5. Validate any pending deltas in .ai/inbox/*.json and flag unrecovered merge journal
    inbox_dir = workspace / ".ai" / "inbox"
    if inbox_dir.is_dir():
        txn_journal = inbox_dir / ".merge-txn.json"
        if txn_journal.exists():
            errors.append(
                "Incomplete merge transaction journal detected (.ai/inbox/.merge-txn.json); "
                "run merge_delta.py to complete crash recovery."
            )
        for delta_path in sorted(
            p for p in inbox_dir.glob("*.json") if p.is_file() and not p.name.startswith(".")
        ):
            try:
                delta_data = json.loads(delta_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON in .ai/inbox/{delta_path.name}: {exc}")
                continue
            errors.extend(validate_delta(delta_data, source_name=f".ai/inbox/{delta_path.name}"))

    # 6. DASHBOARD.md line cap & optional sync check
    dashboard_path = workspace / "DASHBOARD.md"
    if dashboard_path.is_file():
        lines = dashboard_path.read_text(encoding="utf-8").splitlines()
        if len(lines) > MAX_DASHBOARD_LINES:
            errors.append(f"DASHBOARD.md has {len(lines)} lines (limit: {MAX_DASHBOARD_LINES}).")
    if check_dashboard and not errors:
        ok, msgs = sync_dashboard(workspace, check_only=True, reference_date=effective_as_of)
        if not ok:
            errors.extend(msgs)

    # 7. Secret scan
    for path in workspace.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path.suffix in {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".pyc"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(workspace)
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"Potential secret detected in workspace file {rel}.")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate an OTAK-AI user repo-proyek workspace")
    parser.add_argument("--workspace", type=Path, required=True, help="Path to user repo-proyek root")
    parser.add_argument(
        "--no-dashboard-check",
        action="store_true",
        help="Skip verifying DASHBOARD.md and index.json exact sync",
    )
    parser.add_argument("--as-of", type=str, default=None, help="Optional YYYY-MM-DD reference date for TTL checks")
    args = parser.parse_args(argv)

    ref_date = date.fromisoformat(args.as_of) if args.as_of else None
    errors = validate_workspace(
        args.workspace.resolve(),
        check_dashboard=not args.no_dashboard_check,
        as_of=ref_date,
    )
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("PASS: All OTAK-AI workspace validations succeeded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
