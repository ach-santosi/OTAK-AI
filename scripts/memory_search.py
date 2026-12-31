#!/usr/bin/env python3
"""Deterministic static search indexing, archive auto-sharding, and BM25 + 1-hop graph retrieval.

Pure Python standard library (zero external dependencies, zero binary artifacts in Git).
Builds static JSON artifacts under .ai/memory/search/ for all platforms (including read-only
mobile connectors) and powers fast local BM25 + graph queries via scripts/query_memory.py.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

MAX_ARCHIVE_LINES = 500
SEARCH_DIR_REL = ".ai/memory/search"
SEARCH_ARTIFACTS = (
    "catalog.json",
    "inverted_index.json",
    "graph.json",
    "archive_index.json",
)

RE_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
RE_ENTITY_ID = re.compile(r"\b(?:CON|DEC|FCT|HYP)-[0-9]{3,}\b|\bS[0-9]{2,}\b")
RE_ARCHIVE_PART = re.compile(r"^archive-part([0-9]+)\.md$")
RE_SESSION_HEADER = re.compile(
    r"^##\s+`?\[(S[0-9]{2,})\]`?\s+([0-9]{4}-[0-9]{2}-[0-9]{2})\s+[—-]\s+(.+?)(?:\s+\(`([^`]+)`\))?\s*$"
)

STOPWORDS = frozenset(
    {
        # Indonesian common stopwords
        "dan",
        "yang",
        "di",
        "ke",
        "dari",
        "untuk",
        "pada",
        "dengan",
        "atau",
        "ini",
        "itu",
        "adalah",
        "dalam",
        "tidak",
        "bukan",
        "akan",
        "sudah",
        "telah",
        "belum",
        "agar",
        "oleh",
        "sebagai",
        "jika",
        "bila",
        "karena",
        "saat",
        "hanya",
        "lebih",
        "juga",
        "semua",
        "setiap",
        "harus",
        "wajib",
        "bisa",
        "dapat",
        "ada",
        "tiap",
        "antara",
        "tentang",
        "sebelum",
        "sesudah",
        "tanpa",
        # English common stopwords
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "were",
        "been",
        "have",
        "has",
        "had",
        "not",
        "but",
        "into",
        "onto",
        "than",
        "then",
        "when",
        "what",
        "where",
        "which",
        "while",
        "will",
        "would",
        "should",
        "could",
        "about",
        "after",
        "before",
        "under",
        "over",
        "only",
        "also",
        "just",
        "must",
        "can",
        "all",
        "any",
        "each",
    }
)

STATUS_WEIGHTS: dict[tuple[str, str], float] = {
    ("CON", "active"): 1.35,
    ("CON", "revoked"): 0.50,
    ("DEC", "CONFIRMED"): 1.25,
    ("DEC", "REJECTED"): 1.20,
    ("DEC", "SUPERSEDED"): 0.55,
    ("FCT", "verified"): 1.15,
    ("FCT", "refuted"): 0.45,
    ("HYP", "hypothesis"): 0.65,
    ("HYP", "refuted"): 0.45,
    ("SESSION", "archived"): 1.00,
}

# Bilingual ID <-> EN domain synonym groups for zero-server semantic recall expansion
SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("biaya", "cost", "fee", "harga", "price", "pricing", "tarif"),
    ("keamanan", "security", "auth", "secret", "token", "kredensial", "credential"),
    ("memori", "memory", "arsip", "archive", "riwayat", "history"),
    ("pencarian", "search", "retrieval", "indeks", "index", "kueri", "query"),
    ("keputusan", "decision", "tolak", "reject", "rejected", "setuju", "confirm", "confirmed"),
    ("fakta", "fact", "bukti", "evidence", "sumber", "source"),
    ("latensi", "latency", "kecepatan", "speed", "performa", "performance"),
    ("risiko", "risk", "celah", "vulnerability", "bug", "error", "galat"),
    ("strategi", "strategy", "bisnis", "business", "margin", "profit", "untung", "rugi"),
    ("produk", "product", "fitur", "feature", "scope", "lingkup", "mvp", "prd"),
    ("pembayaran", "payment", "qris", "settlement", "gateway", "transaksi"),
    ("uji", "test", "audit", "verifikasi", "verify", "validasi", "validate"),
    ("arsitektur", "architecture", "sistem", "system", "skema", "schema"),
    ("prioritas", "priority", "jadwal", "schedule", "rapat", "meeting", "handover"),
    ("tulisan", "writing", "dokumen", "document", "naskah", "draft", "presentasi", "pitch"),
)

SYNONYM_MAP: dict[str, frozenset[str]] = {}
for _grp in SYNONYM_GROUPS:
    _gset = frozenset(_grp)
    for _word in _grp:
        SYNONYM_MAP[_word] = SYNONYM_MAP.get(_word, frozenset()) | (_gset - {_word})


def _char_trigrams(token: str) -> set[str]:
    padded = f"^{token}$"
    if len(padded) < 3:
        return {padded}
    return {padded[i : i + 3] for i in range(len(padded) - 2)}


def _fuzzy_vocab_matches(term: str, vocab: list[str], min_sim: float = 0.55, max_hits: int = 3) -> list[tuple[str, float]]:
    """Find typo/morphology-tolerant vocabulary matches using char 3-gram Jaccard + SequenceMatcher."""
    if len(term) < 4 or term.isdigit():
        return []
    t_tri = _char_trigrams(term)
    t_len = len(term)
    scored: list[tuple[float, str]] = []
    for cand in vocab:
        if cand == term or abs(len(cand) - t_len) > 2 or len(cand) < 4:
            continue
        c_tri = _char_trigrams(cand)
        inter = len(t_tri & c_tri)
        if inter == 0:
            continue
        jaccard = inter / len(t_tri | c_tri)
        if jaccard >= min_sim:
            scored.append((jaccard, cand))
        else:
            seq_ratio = SequenceMatcher(None, term, cand).ratio()
            if seq_ratio >= 0.78:
                scored.append((seq_ratio * 0.85, cand))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(cand, sim) for sim, cand in scored[:max_hits]]


def _parse_iso_date(value: str | None) -> date | None:
    if not value or not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _short_text(text: str, max_len: int = 120) -> str:
    clean = " ".join(str(text).split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def normalize_tag(tag: str) -> str:
    return " ".join(str(tag).strip().lower().split())


def light_stem(token: str) -> str:
    """Deterministic lightweight bilingual (ID/EN) stemmer without external dependencies."""
    if len(token) <= 4 or "-" in token or token.isdigit():
        return token
    # Indonesian suffixes
    for suffix in ("kannya", "annya", "nya", "kan", "lah", "kah", "pun"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            token = token[: -len(suffix)]
            break
    # English common suffixes
    for suffix in ("ations", "ation", "ments", "ment", "ingly", "ities", "ness", "ing", "ied", "ies", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            if suffix == "ies":
                return token[:-3] + "y"
            if suffix == "s" and token.endswith("ss"):
                return token
            return token[: -len(suffix)]
    return token


def tokenize(text: str) -> list[str]:
    """Extract normalized tokens + sub-tokens for hyphenated terms and IDs."""
    if not text:
        return []
    raw_tokens = RE_TOKEN.findall(str(text).lower())
    out: list[str] = []
    for tok in raw_tokens:
        if len(tok) < 2 or tok in STOPWORDS:
            continue
        out.append(tok)
        stemmed = light_stem(tok)
        if stemmed != tok and len(stemmed) >= 2 and stemmed not in STOPWORDS:
            out.append(stemmed)
        if "-" in tok:
            for part in tok.split("-"):
                if len(part) >= 2 and part not in STOPWORDS and not part.isdigit():
                    out.append(part)
                    sp = light_stem(part)
                    if sp != part and len(sp) >= 2 and sp not in STOPWORDS:
                        out.append(sp)
    return out


def _extract_inline_refs(text: str) -> list[str]:
    if not text:
        return []
    return sorted(set(RE_ENTITY_ID.findall(str(text))))


def _safe_resolve_sessions_root(workspace: Path) -> Path | None:
    """Resolve .ai/sessions ensuring neither .ai nor .ai/sessions escapes the resolved workspace root."""
    ws_root = workspace.resolve()
    ai_dir = ws_root / ".ai"
    sessions_dir = ai_dir / "sessions"
    if not sessions_dir.exists():
        return None
    if ai_dir.is_symlink() or sessions_dir.is_symlink():
        raise ValueError("SECURITY: .ai or .ai/sessions cannot be a symbolic link.")
    resolved_sessions = sessions_dir.resolve()
    try:
        resolved_sessions.relative_to(ws_root)
    except ValueError as exc:
        raise ValueError("SECURITY: .ai/sessions resolves outside workspace root.") from exc
    if not resolved_sessions.is_dir():
        return None
    return resolved_sessions


def _assert_contained_regular_file(path: Path, sessions_root: Path, ws_root: Path) -> Path:
    """Ensure an archive shard is a regular (non-symlink) file strictly inside sessions_root and ws_root."""
    if path.is_symlink():
        raise ValueError(f"SECURITY: Refusing to read symbolic link archive shard: {path.name}")
    resolved = path.resolve()
    try:
        resolved.relative_to(sessions_root)
        resolved.relative_to(ws_root)
    except ValueError as exc:
        raise ValueError(f"SECURITY: Archive shard resolves outside workspace sessions dir: {path.name}") from exc
    if not resolved.is_file():
        raise ValueError(f"Archive shard is not a regular file: {path.name}")
    return resolved


def _list_archive_shards(
    workspace: Path,
    archive_overrides: dict[str, str] | None = None,
) -> list[tuple[str, str]]:
    """Return ordered (relative_posix_path, content) for all archive shards (oldest -> current)."""
    ws_root = workspace.resolve()
    overrides = archive_overrides or {}
    sessions_root = _safe_resolve_sessions_root(ws_root)
    parts: dict[int, tuple[str, str]] = {}
    current_rel = ".ai/sessions/archive.md"
    current_text: str | None = None

    if sessions_root is not None:
        for path in sorted(sessions_root.glob("archive*.md")):
            if not path.is_symlink() and not path.is_file():
                continue
            rel = f".ai/sessions/{path.name}"
            if rel in overrides:
                continue
            safe_path = _assert_contained_regular_file(path, sessions_root, ws_root)
            m = RE_ARCHIVE_PART.match(path.name)
            if m:
                part_num = int(m.group(1))
                if part_num in parts:
                    raise ValueError(
                        f"Duplicate archive shard number {part_num}: '{parts[part_num][0]}' and '{rel}'."
                    )
                parts[part_num] = (rel, safe_path.read_text(encoding="utf-8"))
            elif path.name == "archive.md":
                current_text = safe_path.read_text(encoding="utf-8")

    for rel, content in overrides.items():
        name = Path(rel).name
        m = RE_ARCHIVE_PART.match(name)
        if m:
            part_num = int(m.group(1))
            if part_num in parts and parts[part_num][0] != rel:
                raise ValueError(
                    f"Duplicate archive shard number {part_num}: '{parts[part_num][0]}' and '{rel}'."
                )
            parts[part_num] = (rel, content)
        elif rel == current_rel:
            current_text = content

    ordered = [parts[num] for num in sorted(parts)]
    if current_text is not None:
        ordered.append((current_rel, current_text))
    return ordered


def parse_archive_shards(
    workspace: Path,
    archive_overrides: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse all append-only archive shards into deterministic shard and session metadata."""
    shard_pairs = _list_archive_shards(workspace, archive_overrides=archive_overrides)
    shards_meta: list[dict[str, Any]] = []
    sessions: list[dict[str, Any]] = []
    per_session_counter: Counter[str] = Counter()

    for rel_path, text in shard_pairs:
        lines = text.splitlines()
        shards_meta.append({"file": rel_path, "lines": len(lines)})
        headers: list[tuple[int, re.Match[str]]] = []
        for idx, line in enumerate(lines, start=1):
            m = RE_SESSION_HEADER.match(line.strip())
            if m:
                headers.append((idx, m))

        for pos, (start_line, match) in enumerate(headers):
            end_line = headers[pos + 1][0] - 1 if pos + 1 < len(headers) else len(lines)
            while end_line > start_line and not lines[end_line - 1].strip():
                end_line -= 1
            session_id = match.group(1)
            entry_date = match.group(2)
            title = match.group(3).strip()
            track = (match.group(4) or "global").strip()

            body_lines = lines[start_line:end_line]
            delta_id = ""
            summary_parts: list[str] = []
            tags: list[str] = []
            links: list[str] = []

            for bline in body_lines:
                stripped = bline.strip()
                if stripped.startswith("- **Delta ID:**"):
                    m_did = re.search(r"`([^`]+)`", stripped)
                    if m_did:
                        delta_id = m_did.group(1)
                elif stripped.startswith("- **Tags:**"):
                    raw_tags = stripped.split("**Tags:**", 1)[1]
                    backtick_tags = re.findall(r"`([^`]+)`", raw_tags)
                    raw_parts = backtick_tags if backtick_tags else re.split(r"[,;]", raw_tags)
                    for part in raw_parts:
                        cleaned = normalize_tag(part.strip(" `"))
                        if cleaned and cleaned not in tags:
                            tags.append(cleaned)
                elif stripped.startswith("- **Links:**"):
                    raw_links = stripped.split("**Links:**", 1)[1]
                    for ref in _extract_inline_refs(raw_links):
                        if ref not in links:
                            links.append(ref)
                elif stripped:
                    summary_parts.append(stripped)

            per_session_counter[session_id] += 1
            seq = per_session_counter[session_id]
            doc_id = f"SES-{session_id}-{seq:02d}"
            body_text = " ".join(summary_parts)
            for ref in _extract_inline_refs(f"{title} {body_text}"):
                if ref != session_id and ref not in links:
                    links.append(ref)

            sessions.append(
                {
                    "id": doc_id,
                    "session_id": session_id,
                    "delta_id": delta_id,
                    "date": entry_date,
                    "track": track,
                    "title": title,
                    "summary": _short_text(body_text or title, 180),
                    "body": body_text,
                    "tags": sorted(set(tags)),
                    "links": sorted(set(links)),
                    "file": rel_path,
                    "line_start": start_line,
                    "line_end": end_line,
                }
            )

    return shards_meta, sessions


def plan_archive_writes(
    workspace: Path,
    current_archive_text: str,
    archive_appends: list[str],
    max_lines: int = MAX_ARCHIVE_LINES,
) -> dict[str, str]:
    """Plan append-only writes for .ai/sessions/archive.md with deterministic multi-shard rotation.

    Never deletes history. Freezes overflowed shards verbatim into archive-part{N}.md at entry
    boundaries and rotates repeatedly if a large batch spans multiple shards.
    """
    if not archive_appends:
        return {}

    base = current_archive_text if current_archive_text.endswith("\n") else current_archive_text + "\n"
    combined = base + "".join(archive_appends)
    if len(combined.splitlines()) <= max_lines:
        return {".ai/sessions/archive.md": combined}

    sessions_dir = workspace / ".ai" / "sessions"
    existing_part_nums: list[int] = []
    if sessions_dir.is_dir():
        for path in sessions_dir.glob("archive-part*.md"):
            m = RE_ARCHIVE_PART.match(path.name)
            if m:
                existing_part_nums.append(int(m.group(1)))
    next_part = max(existing_part_nums, default=0) + 1

    def _fresh_header(prev_part: int) -> str:
        return (
            "# Session Archive (Append-Only)\n\n"
            f"> Arsip sebelumnya dibekukan utuh (append-only, tidak dihapus) di `.ai/sessions/archive-part{prev_part}.md`.\n"
        )

    planned: dict[str, str] = {}
    existing_has_entries = any(RE_SESSION_HEADER.match(line.strip()) for line in base.splitlines())
    existing_is_large_legacy = len(base.splitlines()) > max_lines

    active_content = base
    active_has_entries = existing_has_entries or existing_is_large_legacy

    for entry in archive_appends:
        candidate = active_content + entry
        if len(candidate.splitlines()) > max_lines and active_has_entries:
            planned[f".ai/sessions/archive-part{next_part}.md"] = active_content
            active_content = _fresh_header(next_part) + entry
            next_part += 1
            active_has_entries = True
        else:
            active_content = candidate
            active_has_entries = True

    planned[".ai/sessions/archive.md"] = active_content
    return planned


def _is_fact_expired(item: dict[str, Any], reference_date: date | None) -> bool:
    if reference_date is None or item.get("epistemic_status") != "verified":
        return False
    verified_at = _parse_iso_date(item.get("verified_at"))
    ttl_days = item.get("ttl_days")
    if verified_at is not None and isinstance(ttl_days, int) and not isinstance(ttl_days, bool):
        return verified_at + timedelta(days=ttl_days) < reference_date
    return False


def build_search_artifacts(
    workspace: Path,
    constraints: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    facts: list[dict[str, Any]],
    reference_date: date | None = None,
    archive_overrides: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build deterministic catalog, inverted_index, graph, and archive_index JSON objects."""
    shards_meta, sessions = parse_archive_shards(workspace, archive_overrides=archive_overrides)
    catalog_items: list[dict[str, Any]] = []
    doc_weighted_tokens: dict[str, Counter[str]] = {}
    tags_index: dict[str, set[str]] = {}
    edges_map: dict[str, dict[str, set[str]]] = {}
    session_id_to_docs: dict[str, list[str]] = {}

    def _add_edge(src: str, dst: str, rel: str) -> None:
        if not src or not dst or src == dst:
            return
        edges_map.setdefault(src, {}).setdefault(dst, set()).add(rel)
        rev_rel = f"rev:{rel}"
        edges_map.setdefault(dst, {}).setdefault(src, set()).add(rev_rel)

    def _index_doc(
        doc_id: str,
        title_text: str,
        body_text: str,
        tags: list[str],
    ) -> None:
        counts: Counter[str] = Counter()
        # ID exact token (boost 4x)
        counts[doc_id.lower()] += 4
        for tag in tags:
            nt = normalize_tag(tag)
            if not nt:
                continue
            tags_index.setdefault(nt, set()).add(doc_id)
            for tok in tokenize(nt):
                counts[tok] += 3
        for tok in tokenize(title_text):
            counts[tok] += 2
        for tok in tokenize(body_text):
            counts[tok] += 1
        doc_weighted_tokens[doc_id] = counts

    # 1. Constraints
    for con in sorted(constraints, key=lambda x: str(x.get("id", ""))):
        cid = str(con["id"])
        tags = sorted({normalize_tag(t) for t in con.get("tags", []) if normalize_tag(t)})
        links = sorted(set(con.get("links", [])) | set(_extract_inline_refs(con.get("rule", ""))))
        links = [x for x in links if x != cid]
        catalog_items.append(
            {
                "id": cid,
                "type": "CON",
                "track": str(con.get("scope", "global")),
                "status": str(con.get("status", "active")),
                "date": str(con.get("created_at", ""))[:10],
                "title": _short_text(con.get("rule", ""), 140),
                "tags": tags,
                "links": links,
                "source_file": ".ai/memory/constraints.json",
            }
        )
        _index_doc(cid, f"{con.get('scope', '')} {con.get('rule', '')}", con.get("revoked_reason", ""), tags)
        for target in links:
            _add_edge(cid, target, "links")

    # 2. Decisions
    for dec in sorted(decisions, key=lambda x: str(x.get("id", ""))):
        did = str(dec["id"])
        tags = sorted({normalize_tag(t) for t in dec.get("tags", []) if normalize_tag(t)})
        evidence_text = " ".join(str(e) for e in dec.get("evidence", []))
        reopen = str(dec.get("reopen_condition", ""))
        archive_ref = str(dec.get("archive_ref", ""))
        links = set(dec.get("links", []))
        links.update(_extract_inline_refs(f"{dec.get('topic', '')} {dec.get('reason', '')} {evidence_text}"))
        if archive_ref:
            links.add(archive_ref)
        sup_by = dec.get("superseded_by")
        if isinstance(sup_by, str) and sup_by:
            links.add(sup_by)
        links.discard(did)
        sorted_links = sorted(links)

        catalog_items.append(
            {
                "id": did,
                "type": "DEC",
                "track": str(dec.get("track", "global")),
                "status": str(dec.get("status", "CONFIRMED")),
                "date": str(dec.get("decided_at", ""))[:10],
                "title": _short_text(dec.get("topic", ""), 120),
                "tags": tags,
                "links": sorted_links,
                "archive_ref": archive_ref,
                "source_file": ".ai/memory/decisions.json",
            }
        )
        _index_doc(
            did,
            f"{dec.get('track', '')} {dec.get('topic', '')}",
            f"{dec.get('reason', '')} {evidence_text} {reopen}",
            tags,
        )
        for target in dec.get("links", []):
            _add_edge(did, target, "links")
        if isinstance(sup_by, str) and sup_by:
            _add_edge(did, sup_by, "superseded_by")
        if archive_ref:
            _add_edge(did, archive_ref, "archive_ref")
        for ref in _extract_inline_refs(f"{dec.get('topic', '')} {dec.get('reason', '')} {evidence_text}"):
            _add_edge(did, ref, "mentions")

    # 3. Facts & Quarantined Hypotheses
    for fct in sorted(facts, key=lambda x: str(x.get("id", ""))):
        fid = str(fct["id"])
        item_type = "HYP" if fid.startswith("HYP-") or fct.get("epistemic_status") == "hypothesis" else "FCT"
        tags = sorted({normalize_tag(t) for t in fct.get("tags", []) if normalize_tag(t)})
        links = set(fct.get("links", []))
        links.update(_extract_inline_refs(f"{fct.get('claim', '')} {fct.get('source', '')}"))
        links.discard(fid)
        sorted_links = sorted(links)
        expired = _is_fact_expired(fct, reference_date)

        entry: dict[str, Any] = {
            "id": fid,
            "type": item_type,
            "track": str(fct.get("track", "global")),
            "status": str(fct.get("epistemic_status", "hypothesis")),
            "date": str(fct.get("verified_at", ""))[:10],
            "title": _short_text(fct.get("claim", ""), 140),
            "tags": tags,
            "links": sorted_links,
            "expired": expired,
            "source_file": ".ai/memory/facts.json",
        }
        ttl_val = fct.get("ttl_days")
        if isinstance(ttl_val, int) and not isinstance(ttl_val, bool):
            entry["ttl_days"] = ttl_val
        catalog_items.append(entry)
        _index_doc(
            fid,
            f"{fct.get('track', '')} {fct.get('claim', '')}",
            f"{fct.get('source', '')} {fct.get('refuted_reason', '')}",
            tags,
        )
        for target in sorted_links:
            _add_edge(fid, target, "links")

    # 4. Archived Sessions
    archive_sessions_clean: list[dict[str, Any]] = []
    for ses in sessions:
        sid = ses["id"]
        raw_sid = ses["session_id"]
        session_id_to_docs.setdefault(raw_sid, []).append(sid)
        catalog_items.append(
            {
                "id": sid,
                "type": "SESSION",
                "session_id": raw_sid,
                "track": ses["track"],
                "status": "archived",
                "date": ses["date"],
                "title": _short_text(ses["title"], 120),
                "tags": ses["tags"],
                "links": ses["links"],
                "source_file": ses["file"],
                "line_start": ses["line_start"],
                "line_end": ses["line_end"],
            }
        )
        _index_doc(sid, f"{raw_sid} {ses['track']} {ses['title']}", ses["body"], ses["tags"])
        _add_edge(sid, raw_sid, "session_member")
        for target in ses["links"]:
            _add_edge(sid, target, "links")

        archive_sessions_clean.append(
            {
                "id": sid,
                "session_id": raw_sid,
                "delta_id": ses["delta_id"],
                "date": ses["date"],
                "track": ses["track"],
                "title": ses["title"],
                "tags": ses["tags"],
                "links": ses["links"],
                "file": ses["file"],
                "line_start": ses["line_start"],
                "line_end": ses["line_end"],
            }
        )

    # Connect decision/fact archive_ref Sxx edges to actual SES-Sxx-nn nodes too
    for raw_sid, ses_doc_ids in sorted(session_id_to_docs.items()):
        neighbors = list(edges_map.get(raw_sid, {}).items())
        for neighbor_id, rels in neighbors:
            if neighbor_id in ses_doc_ids:
                continue
            for ses_doc_id in ses_doc_ids:
                for rel in rels:
                    _add_edge(neighbor_id, ses_doc_id, "archive_session")

    # Build inverted index
    doc_lengths: dict[str, int] = {}
    postings: dict[str, dict[str, int]] = {}
    for doc_id in sorted(doc_weighted_tokens):
        counts = doc_weighted_tokens[doc_id]
        doc_lengths[doc_id] = sum(counts.values())
        for term, tf in counts.items():
            postings.setdefault(term, {})[doc_id] = tf

    doc_count = len(doc_lengths)
    avg_doc_len = round(sum(doc_lengths.values()) / doc_count, 4) if doc_count else 0.0
    df = {term: len(docs) for term, docs in sorted(postings.items())}
    sorted_postings = {term: dict(sorted(docs.items())) for term, docs in sorted(postings.items())}
    sorted_tags_index = {tag: sorted(doc_ids) for tag, doc_ids in sorted(tags_index.items())}

    # Serialize graph deterministically — only include valid catalog entities in adjacency (S-02),
    # and report any unresolved entity references explicitly in dangling_refs.
    valid_catalog_ids = {str(item["id"]) for item in catalog_items}
    raw_session_ids = set(session_id_to_docs.keys())
    graph_adj: dict[str, list[dict[str, str]]] = {}
    dangling_refs: list[dict[str, str]] = []
    seen_dangling: set[tuple[str, str]] = set()

    for node_id in sorted(edges_map):
        if node_id not in valid_catalog_ids:
            continue
        adj_list: list[dict[str, str]] = []
        for target_id in sorted(edges_map[node_id]):
            rels = sorted(edges_map[node_id][target_id])
            if target_id in valid_catalog_ids:
                adj_list.append({"target": target_id, "rel": ",".join(rels)})
            elif target_id not in raw_session_ids:
                pair = (node_id, target_id)
                if pair not in seen_dangling:
                    seen_dangling.add(pair)
                    dangling_refs.append({"source": node_id, "target": target_id, "rel": ",".join(rels)})
        if adj_list:
            graph_adj[node_id] = adj_list

    as_of_str = reference_date.isoformat() if reference_date is not None else "init"
    return {
        "catalog.json": {
            "schema_version": "1.0",
            "as_of_date": as_of_str,
            "total_items": len(catalog_items),
            "items": catalog_items,
        },
        "inverted_index.json": {
            "schema_version": "1.0",
            "doc_count": doc_count,
            "avg_doc_len": avg_doc_len,
            "doc_lengths": doc_lengths,
            "df": df,
            "postings": sorted_postings,
            "tags_index": sorted_tags_index,
        },
        "graph.json": {
            "schema_version": "1.0",
            "node_count": len(graph_adj),
            "dangling_count": len(dangling_refs),
            "dangling_refs": dangling_refs,
            "adjacency": graph_adj,
        },
        "archive_index.json": {
            "schema_version": "1.0",
            "max_lines_per_shard": MAX_ARCHIVE_LINES,
            "shards": shards_meta,
            "sessions": archive_sessions_clean,
        },
    }


def _is_catalog_item_expired(item: dict[str, Any], reference_date: date | None) -> bool:
    """Return True iff verified fact expiry_date (verified_at + ttl_days, inclusive) is strictly before reference_date."""
    if item.get("type") != "FCT" or item.get("status") != "verified":
        return False
    if reference_date is not None:
        verified_at = _parse_iso_date(item.get("date"))
        ttl_days = item.get("ttl_days")
        if verified_at is not None and isinstance(ttl_days, int) and not isinstance(ttl_days, bool):
            return verified_at + timedelta(days=ttl_days) < reference_date
    return bool(item.get("expired", False))


def _load_item_content(workspace: Path, item: dict[str, Any], caches: dict[str, Any]) -> str:
    itype = item.get("type")
    iid = item.get("id")
    src_file = item.get("source_file", "")

    if itype == "SESSION":
        if not isinstance(src_file, str) or not src_file or Path(src_file).is_absolute():
            return ""
        ws_root = workspace.resolve()
        try:
            sessions_root = _safe_resolve_sessions_root(ws_root)
        except ValueError:
            return ""
        if sessions_root is None:
            return ""
        candidate = ws_root / src_file
        try:
            resolved = _assert_contained_regular_file(candidate, sessions_root, ws_root)
        except ValueError:
            return ""
        cache_key = f"lines:{resolved.as_posix()}"
        lines = caches.setdefault(cache_key, resolved.read_text(encoding="utf-8").splitlines())
        start = max(1, int(item.get("line_start", 1)))
        end = min(len(lines), int(item.get("line_end", start)))
        return "\n".join(lines[start - 1 : end])

    mapping_file = {
        "CON": ".ai/memory/constraints.json",
        "DEC": ".ai/memory/decisions.json",
        "FCT": ".ai/memory/facts.json",
        "HYP": ".ai/memory/facts.json",
    }.get(str(itype))
    if not mapping_file:
        return ""
    if mapping_file not in caches:
        path = workspace / mapping_file
        raw = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"items": []}
        caches[mapping_file] = {str(x.get("id")): x for x in raw.get("items", []) if isinstance(x, dict)}
    record = caches[mapping_file].get(str(iid))
    if not record:
        return ""
    return json.dumps(record, ensure_ascii=False)


def query_workspace(
    workspace: Path,
    query: str,
    top_k: int = 8,
    hops: int = 1,
    track: str | None = None,
    types: set[str] | None = None,
    tag_filter: str | None = None,
    include_content: bool = False,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Run Okapi BM25 + status authority + recency + 1-hop graph retrieval over static index."""
    workspace = workspace.resolve()
    search_dir = workspace / SEARCH_DIR_REL
    catalog_path = search_dir / "catalog.json"
    inv_path = search_dir / "inverted_index.json"
    graph_path = search_dir / "graph.json"

    if not (catalog_path.is_file() and inv_path.is_file() and graph_path.is_file()):
        raise FileNotFoundError(
            f"Missing static search index under {search_dir}. Run scripts/build_dashboard.py first."
        )

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    graph = json.loads(graph_path.read_text(encoding="utf-8"))

    items_by_id: dict[str, dict[str, Any]] = {str(it["id"]): it for it in catalog.get("items", [])}
    doc_count = max(1, int(inv.get("doc_count", 0)))
    avg_dl = float(inv.get("avg_doc_len", 1.0)) or 1.0
    doc_lengths: dict[str, int] = inv.get("doc_lengths", {})
    df_map: dict[str, int] = inv.get("df", {})
    postings: dict[str, dict[str, int]] = inv.get("postings", {})
    tags_index: dict[str, list[str]] = inv.get("tags_index", {})
    adjacency: dict[str, list[dict[str, str]]] = graph.get("adjacency", {})

    eff_ref_date = reference_date or _parse_iso_date(catalog.get("as_of_date"))
    query_tokens = tokenize(query)
    raw_query_ids = [m.lower() for m in RE_ENTITY_ID.findall(query)]
    query_terms = list(dict.fromkeys(query_tokens + raw_query_ids))
    norm_tag_filter = normalize_tag(tag_filter) if tag_filter else None

    k1 = 1.5
    b = 0.75
    scores: dict[str, float] = {}
    matched_terms: dict[str, list[str]] = {}
    vocab_list = list(postings.keys())

    def _score_term(term: str, weight_mult: float, label: str) -> None:
        posting = postings.get(term)
        if not posting:
            return
        df = int(df_map.get(term, len(posting)))
        idf = math.log(1.0 + (doc_count - df + 0.5) / (df + 0.5))
        for doc_id, tf in posting.items():
            dl = float(doc_lengths.get(doc_id, 1))
            bm25 = idf * ((tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * (dl / avg_dl))))
            scores[doc_id] = scores.get(doc_id, 0.0) + (bm25 * weight_mult)
            matched_terms.setdefault(doc_id, []).append(label)

    # 1. Exact BM25 terms + bilingual ID<->EN synonym expansion + 3-gram fuzzy typo fallback
    seen_synonyms: set[str] = set()
    query_term_set = set(query_terms)
    for term in query_terms:
        if term in postings:
            _score_term(term, 1.0, term)
        else:
            for cand, sim in _fuzzy_vocab_matches(term, vocab_list):
                if cand not in query_term_set:
                    _score_term(cand, round(0.45 * sim, 4), f"fuzzy:{cand}")

        for syn in SYNONYM_MAP.get(term, ()):
            if syn not in query_term_set and syn not in seen_synonyms and syn in postings:
                seen_synonyms.add(syn)
                _score_term(syn, 0.55, f"syn:{syn}")

    # Exact tag match bonus
    q_lower = normalize_tag(query)
    candidate_tags = set(query_tokens) | seen_synonyms
    if q_lower:
        candidate_tags.add(q_lower)
    for tag, doc_ids in tags_index.items():
        if tag in candidate_tags or (norm_tag_filter and tag == norm_tag_filter):
            bonus = 1.75 if (tag in query_term_set or tag == q_lower or tag == norm_tag_filter) else 0.9
            for doc_id in doc_ids:
                scores[doc_id] = scores.get(doc_id, 0.0) + bonus
                matched_terms.setdefault(doc_id, []).append(f"tag:{tag}")

    # Allow tag-only or track-only browsing when query is empty
    if not query.strip():
        for doc_id, item in items_by_id.items():
            if norm_tag_filter and norm_tag_filter not in item.get("tags", []):
                continue
            if track and item.get("track") != track:
                continue
            if types and item.get("type") not in types:
                continue
            scores.setdefault(doc_id, 1.0)

    ranked: list[dict[str, Any]] = []
    caches: dict[str, Any] = {}

    for doc_id, raw_score in scores.items():
        item = items_by_id.get(doc_id)
        if item is None:
            continue
        if track and item.get("track") != track:
            continue
        if types and item.get("type") not in types:
            continue
        if norm_tag_filter and norm_tag_filter not in item.get("tags", []):
            continue

        itype = str(item.get("type", ""))
        status = str(item.get("status", ""))
        expired = _is_catalog_item_expired(item, eff_ref_date)
        weight = STATUS_WEIGHTS.get((itype, status), 1.0)
        if expired:
            weight *= 0.72

        # Mild recency factor (max +12% for recent items, never zeroes old rules/decisions)
        recency_mult = 1.0
        if eff_ref_date is not None:
            item_date = _parse_iso_date(item.get("date"))
            if item_date is not None:
                age_days = max(0, (eff_ref_date - item_date).days)
                recency_mult = 1.0 + (0.12 / (1.0 + age_days / 90.0))

        final_score = round(raw_score * weight * recency_mult, 4)
        hit: dict[str, Any] = {
            "id": doc_id,
            "score": final_score,
            "type": itype,
            "status": status,
            "track": item.get("track", ""),
            "date": item.get("date", ""),
            "title": item.get("title", ""),
            "tags": item.get("tags", []),
            "expired": expired,
            "quarantined_hypothesis": itype == "HYP",
            "matched": sorted(set(matched_terms.get(doc_id, []))),
            "source_file": item.get("source_file", ""),
        }
        if "line_start" in item:
            hit["line_start"] = item["line_start"]
            hit["line_end"] = item["line_end"]
        if include_content:
            hit["content"] = _load_item_content(workspace, item, caches)
        ranked.append(hit)

    ranked.sort(key=lambda r: (-r["score"], r["id"]))
    top_hits = ranked[: max(1, top_k)]
    top_ids = {h["id"] for h in top_hits}

    # 1-hop (and optional 2-hop) graph expansion ranked by (hop_distance, parent_hit_rank, -authority_weight, id)
    linked_context: list[dict[str, Any]] = []
    if hops > 0 and top_hits:
        seen_related: dict[str, dict[str, Any]] = {}
        rank_keys: dict[str, tuple[int, int, float, str]] = {}

        def _add_neighbor(target_id: str, hop_dist: int, parent_rank: int, via_label: str) -> None:
            if target_id in top_ids or target_id not in items_by_id:
                return
            target_item = items_by_id[target_id]
            ttype = str(target_item.get("type", ""))
            tstatus = str(target_item.get("status", ""))
            t_expired = _is_catalog_item_expired(target_item, eff_ref_date)
            t_weight = STATUS_WEIGHTS.get((ttype, tstatus), 1.0) * (0.72 if t_expired else 1.0)
            cand_key = (hop_dist, parent_rank, -t_weight, target_id)
            entry = seen_related.get(target_id)
            if entry is None:
                rel_obj: dict[str, Any] = {
                    "id": target_id,
                    "hop": hop_dist,
                    "type": ttype,
                    "status": tstatus,
                    "track": target_item.get("track", ""),
                    "date": target_item.get("date", ""),
                    "title": target_item.get("title", ""),
                    "expired": t_expired,
                    "quarantined_hypothesis": ttype == "HYP",
                    "via": [via_label],
                    "source_file": target_item.get("source_file", ""),
                }
                if "line_start" in target_item:
                    rel_obj["line_start"] = target_item["line_start"]
                    rel_obj["line_end"] = target_item["line_end"]
                if include_content:
                    rel_obj["content"] = _load_item_content(workspace, target_item, caches)
                seen_related[target_id] = rel_obj
                rank_keys[target_id] = cand_key
            else:
                if via_label not in entry["via"]:
                    entry["via"].append(via_label)
                if cand_key < rank_keys[target_id]:
                    rank_keys[target_id] = cand_key
                    entry["hop"] = hop_dist

        for hit_rank, hit in enumerate(top_hits):
            for edge in adjacency.get(hit["id"], []):
                _add_neighbor(edge["target"], 1, hit_rank, f"{hit['id']}({edge['rel']})")

        if hops >= 2 and seen_related:
            hop1_ids = sorted(seen_related, key=lambda k: rank_keys[k])[: max(4, top_k)]
            for h1_idx, h1_id in enumerate(hop1_ids):
                for edge in adjacency.get(h1_id, []):
                    _add_neighbor(edge["target"], 2, h1_idx, f"{h1_id}({edge['rel']})")

        ordered_rel_ids = sorted(seen_related, key=lambda k: rank_keys[k])
        linked_context = [seen_related[k] for k in ordered_rel_ids[: max(4, top_k)]]

    return {
        "query": query,
        "total_indexed": int(catalog.get("total_items", 0)),
        "total_matched": len(ranked),
        "hits": top_hits,
        "linked_context": linked_context,
    }
