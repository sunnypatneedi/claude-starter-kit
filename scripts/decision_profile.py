#!/usr/bin/env python3
"""Build, refresh, inspect, edit, delete, and score a local decision profile.

Reads local agent session history (Claude Code, Codex CLI, Cursor desktop and CLI,
and project receipts) strictly read-only, redacts secrets and contact info, drops
personal-topic decisions, and writes a local profile under:

  .loops-with-receipts/profile/

Python standard library only. The optional saved skill repo check uses gh or glab to read remote visibility; nothing else makes network calls. Predictions only rank and
pre-fill options and never approve any action.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    from compression import zstd as _stdlib_zstd  # Python 3.14+ if available
except Exception:
    _stdlib_zstd = None

PROFILE_DIR_REL = ".loops-with-receipts/profile"
PROFILE_VERSION = "0.1.0"
HALF_LIFE_DAYS = 90.0
MIN_HELD_OUT_DEFAULT = 30
TARGET_GAIN_PP = 10.0
MIN_DOMAIN_HELD_OUT = 5

# ---------------------------------------------------------------------------
# Redaction and personal-topic filters
# ---------------------------------------------------------------------------

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z0-9 ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]+PRIVATE KEY-----"),
    re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}\b", re.IGNORECASE),
    re.compile(r"\b(?:postgres|postgresql|mysql|mongodb|redis)://[^\s]+:[^\s@]+@[^\s]+", re.IGNORECASE),
    re.compile(
        r"\b(api[_-]?key|secret|token|password|passwd|access[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9._~+/=-]{8,}['\"]?",
        re.IGNORECASE,
    ),
]

EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\w)"
)

PERSONAL_TOPICS = {
    "family": re.compile(
        r"\b(my (?:wife|husband|spouse|daughter|son|kid|kids|child|children|mom|mother|dad|father|brother|sister|parents|family)|pediatrician|babysitter|custody|family trip|school tuition)\b",
        re.IGNORECASE,
    ),
    "health": re.compile(
        r"\b(diagnosis|prescription|therapist|therapy session|blood test|medical record|hospital bill|doctor visit|medication|cholesterol|mri scan|surgery|health insurance)\b",
        re.IGNORECASE,
    ),
    "money": re.compile(
        r"\b(bank account|routing number|credit card number|mortgage|tax return|w-2|1099|401k|ira balance|net worth|brokerage account|wire transfer|my salary|paycheck|ssn|social security)\b",
        re.IGNORECASE,
    ),
    "legal": re.compile(
        r"\b(my lawyer|my attorney|lawsuit|subpoena|divorce|custody agreement|legal dispute|settlement agreement|court date|power of attorney)\b",
        re.IGNORECASE,
    ),
}


def detect_personal_topic(text: str):
    if not text:
        return None
    for topic, pat in PERSONAL_TOPICS.items():
        if pat.search(text):
            return topic
    return None


def redact_text(text: str):
    """Redact secrets, emails, and phone numbers. Returns (cleaned, redaction_tags)."""
    if not isinstance(text, str) or not text:
        return "", []
    tags = []
    out = text
    for pat in SECRET_PATTERNS:
        if pat.search(out):
            out = pat.sub("[REDACTED_SECRET]", out)
            if "secret" not in tags:
                tags.append("secret")
    if EMAIL_PATTERN.search(out):
        out = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", out)
        tags.append("email")
    if PHONE_PATTERN.search(out):
        out = PHONE_PATTERN.sub("[REDACTED_PHONE]", out)
        tags.append("phone")
    return out, tags


# ---------------------------------------------------------------------------
# Kind and product-type classification
# ---------------------------------------------------------------------------

KIND_PATTERNS = {
    "taste": re.compile(
        r"\b(visual|design|mock|mockup|theme|color|colour|palette|font|typography|serif|sans|layout|minimal|dark mode|light mode|icon|logo|aesthetic|swiss|style|spacing|card|hero|ui)\b",
        re.IGNORECASE,
    ),
    "naming": re.compile(
        r"\b(name|naming|title|tagline|brand name|domain|rename|call it|slug|headline)\b",
        re.IGNORECASE,
    ),
    "build": re.compile(
        r"\b(stack|architecture|framework|database|sqlite|postgres|supabase|next\.js|swift|xcode|python|typescript|stdlib|test|ci|deploy|monorepo|schema|api|cli|hook|workflow|loop)\b",
        re.IGNORECASE,
    ),
    "scope": re.compile(
        r"\b(scope|phase|milestone|priority|mvp|v1|ship|defer|hold|pause|cut|keep|delete|revert|default|cadence|weekly|daily|budget)\b",
        re.IGNORECASE,
    ),
}

PRODUCT_TYPE_PATTERNS = {
    "ios-app": re.compile(r"\b(ios|iphone|ipad|swift|swiftui|xcode|testflight|app store)\b", re.IGNORECASE),
    "macos-app": re.compile(r"\b(macos|mac app|menu bar|appkit)\b", re.IGNORECASE),
    "web-app": re.compile(r"\b(web app|website|landing page|next\.js|react|vercel|cloudflare|browser)\b", re.IGNORECASE),
    "cli-kit": re.compile(r"\b(cli|kit|script|repo|plugin|skill|loop|receipt|github)\b", re.IGNORECASE),
}


def classify_kind(text: str) -> str:
    scores = {}
    for kind, pat in KIND_PATTERNS.items():
        matches = pat.findall(text or "")
        if matches:
            scores[kind] = len(matches)
    if not scores:
        return "other"
    return max(scores.items(), key=lambda kv: kv[1])[0]


def classify_product_type(text: str) -> str:
    for ptype, pat in PRODUCT_TYPE_PATTERNS.items():
        if pat.search(text or ""):
            return ptype
    return "general"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def iso_date(ts) -> str:
    if isinstance(ts, (int, float)):
        val = float(ts)
        if val > 1e12:
            val /= 1000.0
        try:
            return datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            pass
    if isinstance(ts, str):
        m = re.match(r"(\d{4}-\d{2}-\d{2})", ts.strip())
        if m:
            return m.group(1)
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def hash_ref(path_str: str, line_no: int) -> str:
    digest = hashlib.sha256(path_str.encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"{digest}:{line_no}"


def normalize_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).lower()


def strip_recommended_tag(label: str):
    """Return (clean_label, is_recommended)."""
    if not label:
        return "", False
    is_rec = bool(re.search(r"\(\s*recommended\s*\)|\[\s*recommended\s*\]|\brecommended\b", label, re.IGNORECASE))
    clean = re.sub(r"\s*[(\[]\s*recommended\s*[)\]]\s*", " ", label, flags=re.IGNORECASE).strip()
    return clean, is_rec


def short_text(s: str, limit: int = 200) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    if len(s) <= limit:
        return s
    return s[: limit - 3].rstrip() + "..."


def make_decision_id(source: str, session_ref: str, question: str, idx: int) -> str:
    raw = f"{source}|{session_ref}|{normalize_text(question)}|{idx}"
    return "dec-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Choice extraction from text turns (shared across sources)
# ---------------------------------------------------------------------------

OPTION_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s*)?(?:\(?([1-9]|[A-Da-d])\)|([1-9]|[A-Da-d])[.)])\s+(?:\*\*)?([^\n]{2,160})(?:\*\*)?"
)
RECOMMENDED_RE = re.compile(r"\brecommended\b|\bdefault\b", re.IGNORECASE)
FREE_ACCEPT_RE = re.compile(
    r"\b(go with|let'?s use|use|pick|choose|keep|prefer|love|sounds good,? use)\s+([^.,;!?\n]{2,60})",
    re.IGNORECASE,
)
FREE_REJECT_RE = re.compile(
    r"\b(not that|don'?t use|skip|drop|reject|too much text|remove ai slop|never use)\b([^.,;!?\n]{0,60})",
    re.IGNORECASE,
)


def parse_numbered_options(assistant_text: str):
    """Extract a numbered or lettered option set from an assistant message."""
    if not assistant_text:
        return None
    lines = assistant_text.splitlines()
    options = []
    keys = []
    recommended = None
    question_lines = []
    seen_option = False

    for line in lines:
        m = OPTION_LINE_RE.match(line)
        if m:
            seen_option = True
            key = (m.group(1) or m.group(2)).upper()
            raw_opt = m.group(3).strip().rstrip("*")
            # Split label from long explanation if separated by " - " or ": "
            label_part = re.split(r"\s+:\s+|\s+-\s+", raw_opt, maxsplit=1)[0].strip()
            clean_label, is_rec = strip_recommended_tag(label_part)
            if not is_rec and RECOMMENDED_RE.search(raw_opt):
                is_rec = True
            if clean_label:
                keys.append(key)
                options.append(clean_label)
                if is_rec and recommended is None:
                    recommended = clean_label
        elif not seen_option and line.strip():
            question_lines.append(line.strip())

    if len(options) < 2 or len(options) > 6:
        return None

    question = question_lines[-1] if question_lines else "Choose an option"
    return {
        "question": short_text(question, 180),
        "keys": keys,
        "options": [short_text(o, 100) for o in options],
        "recommended": short_text(recommended, 100) if recommended else None,
    }


def match_user_reply_to_options(user_text: str, opt_set: dict):
    """Match a short user reply to one of the parsed options."""
    if not user_text:
        return None
    text = user_text.strip()
    if len(text) > 220:
        return None
    low = normalize_text(text)

    # Reject / decline patterns
    if re.match(r"^(neither|none|no|skip|cancel|reject)\b", low):
        return ("rejected", None)

    # Exact or leading key match: "2", "option 2", "B", "pick B", "#2"
    for key, label in zip(opt_set["keys"], opt_set["options"]):
        k = key.lower()
        if re.match(rf"^(?:option\s+|choice\s+|number\s+|#)?{re.escape(k)}(?:[.)\s,:]|$)", low):
            return (label, None)

    # Direct label substring match
    matched = []
    for label in opt_set["options"]:
        nl = normalize_text(label)
        if nl and nl in low:
            matched.append(label)
    if len(matched) == 1:
        return (matched[0], None)

    # Token overlap match for short replies
    u_tokens = set(re.findall(r"[a-z0-9]+", low))
    if u_tokens:
        best = (0, None)
        ties = 0
        for label in opt_set["options"]:
            l_tokens = set(re.findall(r"[a-z0-9]+", normalize_text(label))) - {"the", "a", "an", "and", "or", "of", "to"}
            overlap = len(u_tokens & l_tokens)
            if overlap > best[0]:
                best = (overlap, label)
                ties = 1
            elif overlap == best[0] and overlap > 0:
                ties += 1
        if best[0] >= 1 and ties == 1 and len(u_tokens) <= 12:
            return (best[1], None)

    # Explicit "recommended" / "default"
    if opt_set.get("recommended") and re.search(r"\b(recommended|default|your pick|first one)\b", low):
        if "first one" in low:
            return (opt_set["options"][0], None)
        return (opt_set["recommended"], None)

    return None


def extract_turn_decisions(turns: list, source: str, file_path: str):
    """Extract medium (numbered list) and low (free reply) decisions from (role, text, date, line_no) turns."""
    found = []
    idx = 0
    for i in range(len(turns) - 1):
        role, text, date_str, line_no = turns[i]
        next_role, next_text, next_date, next_line = turns[i + 1]
        if role != "assistant" or next_role != "user":
            continue

        opt_set = parse_numbered_options(text)
        if opt_set:
            matched = match_user_reply_to_options(next_text, opt_set)
            if matched:
                picked, pick_text = matched
                combined = opt_set["question"] + " " + " ".join(opt_set["options"]) + " " + next_text
                idx += 1
                found.append({
                    "source": source,
                    "session_ref": hash_ref(file_path, next_line),
                    "date": next_date or date_str,
                    "kind": classify_kind(combined),
                    "product_type": classify_product_type(combined),
                    "question": opt_set["question"],
                    "options": opt_set["options"],
                    "recommended": opt_set["recommended"],
                    "picked": picked,
                    "pick_text": pick_text,
                    "how_detected": "numbered-list",
                    "confidence": "medium",
                    "_seq": idx,
                })
                continue

        # Low-confidence free reply for taste or naming only (not used in scoring)
        if len(next_text.strip()) <= 180:
            kind = classify_kind(text + " " + next_text)
            if kind in ("taste", "naming"):
                m_acc = FREE_ACCEPT_RE.search(next_text)
                m_rej = FREE_REJECT_RE.search(next_text)
                if m_acc:
                    idx += 1
                    choice = short_text(m_acc.group(2), 80)
                    found.append({
                        "source": source,
                        "session_ref": hash_ref(file_path, next_line),
                        "date": next_date or date_str,
                        "kind": kind,
                        "product_type": classify_product_type(text + " " + next_text),
                        "question": short_text(text.splitlines()[0] if text.splitlines() else "Proposal", 160),
                        "options": [choice],
                        "recommended": None,
                        "picked": choice,
                        "pick_text": None,
                        "how_detected": "free-reply",
                        "confidence": "low",
                        "_seq": idx,
                    })
                elif m_rej:
                    idx += 1
                    found.append({
                        "source": source,
                        "session_ref": hash_ref(file_path, next_line),
                        "date": next_date or date_str,
                        "kind": kind,
                        "product_type": classify_product_type(text + " " + next_text),
                        "question": short_text(text.splitlines()[0] if text.splitlines() else "Proposal", 160),
                        "options": [short_text(m_rej.group(0), 80)],
                        "recommended": None,
                        "picked": "rejected",
                        "pick_text": short_text(next_text, 120),
                        "how_detected": "free-reply",
                        "confidence": "low",
                        "_seq": idx,
                    })
    return found


# ---------------------------------------------------------------------------
# Source discovery (metadata only for preview)
# ---------------------------------------------------------------------------

def default_source_paths(root: Path, overrides: dict = None):
    ov = overrides or {}
    home = Path.home()

    claude_base = Path(ov["claude_dir"]) if ov.get("claude_dir") else Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".claude")) / "projects"
    codex_base = Path(ov["codex_dir"]) if ov.get("codex_dir") else Path(os.environ.get("CODEX_HOME", home / ".codex"))

    cursor_dbs = []
    if ov.get("cursor_db"):
        cursor_dbs = [Path(ov["cursor_db"])]
    else:
        candidates = [
            home / "Library" / "Application Support" / "Cursor" / "User" / "globalStorage" / "state.vscdb",
            Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "Cursor" / "User" / "globalStorage" / "state.vscdb",
        ]
        if os.environ.get("APPDATA"):
            candidates.append(Path(os.environ["APPDATA"]) / "Cursor" / "User" / "globalStorage" / "state.vscdb")
        cursor_dbs = [p for p in candidates if p.is_file()]

    cursor_cli_dirs = []
    if ov.get("cursor_cli_dir"):
        cursor_cli_dirs = [Path(ov["cursor_cli_dir"])]
    else:
        for d in (home / ".cursor" / "chats", home / ".cursor" / "acp-sessions"):
            if d.is_dir():
                cursor_cli_dirs.append(d)

    receipts_dir = None if ov.get("no_receipts") else (root / "receipts")

    return {
        "claude_dir": claude_base,
        "codex_dir": codex_base,
        "cursor_dbs": cursor_dbs,
        "cursor_cli_dirs": cursor_cli_dirs,
        "receipts_dir": receipts_dir,
    }


def discover_sources(root: Path, overrides: dict = None):
    """Discover candidate files using only filesystem metadata (no content read)."""
    cfg = default_source_paths(root, overrides)
    discovered = {
        "claude-code": [],
        "codex": [],
        "codex-zst": [],
        "cursor-desktop": [],
        "cursor-cli": [],
        "kit-receipts": [],
    }

    cdir = cfg["claude_dir"]
    if cdir and cdir.is_dir():
        discovered["claude-code"] = sorted(p for p in cdir.rglob("*.jsonl") if p.is_file())

    xdir = cfg["codex_dir"]
    if xdir and xdir.is_dir():
        for sub in ("sessions", "archived_sessions"):
            sd = xdir / sub
            if sd.is_dir():
                discovered["codex"].extend(sorted(p for p in sd.rglob("*.jsonl") if p.is_file()))
                discovered["codex-zst"].extend(sorted(p for p in sd.rglob("*.jsonl.zst") if p.is_file()))
        # Also support direct directory override containing rollout-*.jsonl
        if not discovered["codex"] and not discovered["codex-zst"]:
            discovered["codex"].extend(sorted(p for p in xdir.rglob("*.jsonl") if p.is_file()))
            discovered["codex-zst"].extend(sorted(p for p in xdir.rglob("*.jsonl.zst") if p.is_file()))

    for db in cfg["cursor_dbs"]:
        if db.is_file():
            discovered["cursor-desktop"].append(db)

    for ccli in cfg["cursor_cli_dirs"]:
        if ccli.is_dir():
            discovered["cursor-cli"].extend(sorted(p for p in ccli.rglob("store.db") if p.is_file()))

    rdir = cfg["receipts_dir"]
    if rdir and rdir.is_dir():
        discovered["kit-receipts"] = sorted(p for p in rdir.glob("*.jsonl") if p.is_file())

    summary = {}
    for name, paths in discovered.items():
        total_bytes = 0
        mtimes = []
        for p in paths:
            try:
                st = p.stat()
                total_bytes += st.st_size
                mtimes.append(st.st_mtime)
            except OSError:
                pass
        summary[name] = {
            "files": len(paths),
            "bytes": total_bytes,
            "earliest": iso_date(min(mtimes)) if mtimes else None,
            "latest": iso_date(max(mtimes)) if mtimes else None,
        }
    return discovered, summary


def format_preview(summary: dict) -> str:
    lines = ["Preview of local session sources that will be read (read-only):"]
    total_files = 0
    total_bytes = 0
    for name, info in summary.items():
        if info["files"] == 0:
            continue
        total_files += info["files"]
        total_bytes += info["bytes"]
        dr = f"{info['earliest']} to {info['latest']}" if info["earliest"] else "unknown"
        note = ""
        if name == "codex-zst" and _stdlib_zstd is None:
            note = " (will be skipped: no stdlib zstd decoder)"
        lines.append(f"  - {name}: {info['files']} file(s), {info['bytes']} bytes, {dr}{note}")
    if total_files == 0:
        lines.append("  (No local session files found.)")
    else:
        lines.append(f"Total: {total_files} file(s), {total_bytes} bytes. Nothing has been read yet.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Reader 1: Claude Code JSONL
# ---------------------------------------------------------------------------

def _extract_claude_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return ""


def _parse_claude_answers_from_result(item: dict, obj: dict):
    """Extract {question: answer} from a Claude Code AskUserQuestion tool_result."""
    # Check structured toolUseResult.answers if present
    tur = obj.get("toolUseResult")
    if isinstance(tur, dict) and isinstance(tur.get("answers"), dict):
        return tur["answers"]
    content = item.get("content")
    if isinstance(content, dict) and isinstance(content.get("answers"), dict):
        return content["answers"]
    if isinstance(content, str):
        # Try JSON first
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict) and isinstance(parsed.get("answers"), dict):
                return parsed["answers"]
        except Exception:
            pass
        # Common text format: "User has answered your questions: "Q"="A", ..."
        pairs = re.findall(r'"([^"]+)"\s*=\s*"([^"]+)"', content)
        if pairs:
            return dict(pairs)
    return {}


def read_claude_file(path: Path):
    decisions = []
    turns = []
    skipped = 0
    versions = set()
    pending_questions = {}  # tool_use_id -> (questions_list, date_str, line_no)

    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line_no, raw in enumerate(f, 1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except Exception:
                    skipped += 1
                    continue
                if not isinstance(obj, dict):
                    skipped += 1
                    continue

                if isinstance(obj.get("version"), str):
                    versions.add(obj["version"])
                if obj.get("isSidechain"):
                    continue

                rtype = obj.get("type")
                date_str = iso_date(obj.get("timestamp"))
                msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                content = msg.get("content")

                if rtype == "assistant":
                    text = _extract_claude_text(content)
                    if text.strip():
                        turns.append(("assistant", text, date_str, line_no))
                    if isinstance(content, list):
                        for block in content:
                            if not isinstance(block, dict):
                                continue
                            if block.get("type") == "tool_use" and block.get("name") == "AskUserQuestion":
                                tid = block.get("id")
                                inp = block.get("input") or {}
                                qs = inp.get("questions") if isinstance(inp, dict) else None
                                if tid and isinstance(qs, list):
                                    pending_questions[tid] = (qs, date_str, line_no)

                elif rtype == "user":
                    # Check tool_result blocks answering AskUserQuestion
                    if isinstance(content, list):
                        for block in content:
                            if not isinstance(block, dict) or block.get("type") != "tool_result":
                                continue
                            tid = block.get("tool_use_id")
                            if tid in pending_questions:
                                qs, q_date, _ = pending_questions.pop(tid)
                                ans_map = _parse_claude_answers_from_result(block, obj)
                                for q_idx, q in enumerate(qs):
                                    if not isinstance(q, dict):
                                        continue
                                    q_text = str(q.get("question") or "").strip()
                                    raw_opts = q.get("options") or []
                                    opts = []
                                    rec = None
                                    for o in raw_opts:
                                        lbl = o.get("label") if isinstance(o, dict) else str(o)
                                        desc = o.get("description", "") if isinstance(o, dict) else ""
                                        clean, is_rec = strip_recommended_tag(str(lbl or ""))
                                        if not is_rec and RECOMMENDED_RE.search(str(desc)):
                                            is_rec = True
                                        if clean:
                                            opts.append(short_text(clean, 100))
                                            if is_rec and rec is None:
                                                rec = short_text(clean, 100)
                                    ans = ans_map.get(q_text)
                                    if ans is None and len(ans_map) == 1 and len(qs) == 1:
                                        ans = next(iter(ans_map.values()))
                                    if not q_text or len(opts) < 2 or not ans:
                                        continue
                                    ans_str = str(ans).strip()
                                    clean_ans, _ = strip_recommended_tag(ans_str)
                                    if clean_ans in opts:
                                        picked, pick_text = clean_ans, None
                                    else:
                                        # Case-insensitive match
                                        ci = [o for o in opts if normalize_text(o) == normalize_text(clean_ans)]
                                        if ci:
                                            picked, pick_text = ci[0], None
                                        else:
                                            picked, pick_text = "other", short_text(ans_str, 160)
                                    combined = q_text + " " + " ".join(opts) + " " + ans_str
                                    decisions.append({
                                        "source": "claude-code",
                                        "session_ref": hash_ref(str(path), line_no),
                                        "date": date_str or q_date,
                                        "kind": classify_kind(combined),
                                        "product_type": classify_product_type(combined),
                                        "question": short_text(q_text, 180),
                                        "options": opts,
                                        "recommended": rec,
                                        "picked": picked,
                                        "pick_text": pick_text,
                                        "how_detected": "tool-card",
                                        "confidence": "high",
                                        "_seq": q_idx + 1,
                                    })
                    # Also capture user-typed text turns (skip pure tool_result wrappers)
                    text = _extract_claude_text(content)
                    if text.strip():
                        turns.append(("user", text, date_str, line_no))
                elif rtype not in (
                    "system",
                    "summary",
                    "queue-operation",
                    "attachment",
                    "atis-latch",
                    "api-request-shape",
                    "api-request-blob",
                    "api-request",
                    "last-prompt",
                    "cost-state",
                    "progress",
                    "file-history-snapshot",
                ):
                    skipped += 1
    except OSError:
        skipped += 1

    decisions.extend(extract_turn_decisions(turns, "claude-code", str(path)))
    return decisions, skipped, sorted(versions)


# ---------------------------------------------------------------------------
# Reader 2: Codex CLI JSONL (and .zst skip note)
# ---------------------------------------------------------------------------

def _extract_codex_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                t = item.get("text")
                if isinstance(t, str) and item.get("type") in ("input_text", "output_text", "text", None):
                    parts.append(t)
        return "\n".join(parts)
    return ""


def _parse_codex_questions(args_raw):
    try:
        args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
    except Exception:
        return []
    if not isinstance(args, dict):
        return []
    qs = args.get("questions")
    if isinstance(qs, list):
        return qs
    if args.get("question") and isinstance(args.get("options"), list):
        return [args]
    return []


def _parse_codex_answers(out_raw):
    try:
        out = json.loads(out_raw) if isinstance(out_raw, str) else out_raw
    except Exception:
        return {}
    if not isinstance(out, dict):
        return {}
    if isinstance(out.get("answers"), dict):
        return out["answers"]
    return out


def read_codex_file(path: Path):
    decisions = []
    turns = []
    skipped = 0
    versions = set()
    notes = []

    if path.name.endswith(".zst"):
        if _stdlib_zstd is None:
            notes.append(f"Skipped compressed Codex rollout {path.name} (no stdlib zstd decoder)")
            return [], 1, [], notes
        try:
            raw_bytes = _stdlib_zstd.decompress(path.read_bytes())
            lines_iter = raw_bytes.decode("utf-8", errors="replace").splitlines()
        except Exception:
            notes.append(f"Skipped unreadable compressed Codex rollout {path.name}")
            return [], 1, [], notes
    else:
        try:
            lines_iter = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return [], 1, [], [f"Could not read {path.name}"]

    pending_sync = {}   # call_id -> (questions, date_str)
    pending_async = []  # [(questions, date_str, line_no)] - only count if later user message confirms

    for line_no, raw in enumerate(lines_iter, 1):
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except Exception:
            skipped += 1
            continue
        if not isinstance(obj, dict):
            skipped += 1
            continue

        rtype = obj.get("type")
        date_str = iso_date(obj.get("timestamp"))
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}

        if rtype == "session_meta":
            ver = payload.get("cli_version") or payload.get("version")
            if isinstance(ver, str):
                versions.add(ver)
            continue

        if rtype == "response_item":
            ptype = payload.get("type")
            if ptype == "function_call":
                fname = payload.get("name")
                cid = payload.get("call_id")
                qs = _parse_codex_questions(payload.get("arguments"))
                if fname == "request_user_input" and cid and qs:
                    pending_sync[cid] = (qs, date_str)
                elif fname == "request_user_input_async" and qs:
                    # Do NOT count auto-resolved async questions unless a later user message confirms
                    pending_async.append((qs, date_str, line_no))
            elif ptype == "function_call_output":
                cid = payload.get("call_id")
                if cid in pending_sync:
                    qs, q_date = pending_sync.pop(cid)
                    ans_map = _parse_codex_answers(payload.get("output"))
                    for q_idx, q in enumerate(qs):
                        if not isinstance(q, dict):
                            continue
                        qid = str(q.get("id") or "")
                        q_text = str(q.get("question") or "").strip()
                        raw_opts = q.get("options") or []
                        opts = []
                        rec = None
                        for o in raw_opts:
                            lbl = o.get("label") if isinstance(o, dict) else str(o)
                            desc = o.get("description", "") if isinstance(o, dict) else ""
                            clean, is_rec = strip_recommended_tag(str(lbl or ""))
                            if not is_rec and RECOMMENDED_RE.search(str(desc)):
                                is_rec = True
                            if clean:
                                opts.append(short_text(clean, 100))
                                if is_rec and rec is None:
                                    rec = short_text(clean, 100)
                        ans_val = ans_map.get(qid) or ans_map.get(q_text)
                        if isinstance(ans_val, dict):
                            ans_list = ans_val.get("answers") or []
                            ans_val = ans_list[0] if ans_list else None
                        elif isinstance(ans_val, list):
                            ans_val = ans_val[0] if ans_val else None
                        if not q_text or len(opts) < 2 or not ans_val:
                            continue
                        ans_str = str(ans_val).strip()
                        clean_ans, _ = strip_recommended_tag(ans_str)
                        ci = [o for o in opts if normalize_text(o) == normalize_text(clean_ans)]
                        if ci:
                            picked, pick_text = ci[0], None
                        else:
                            picked, pick_text = "other", short_text(ans_str, 160)
                        combined = q_text + " " + " ".join(opts) + " " + ans_str
                        decisions.append({
                            "source": "codex",
                            "session_ref": hash_ref(str(path), line_no),
                            "date": date_str or q_date,
                            "kind": classify_kind(combined),
                            "product_type": classify_product_type(combined),
                            "question": short_text(q_text, 180),
                            "options": opts,
                            "recommended": rec,
                            "picked": picked,
                            "pick_text": pick_text,
                            "how_detected": "tool-card",
                            "confidence": "high",
                            "_seq": q_idx + 1,
                        })
            elif ptype == "message":
                role = payload.get("role")
                text = _extract_codex_text(payload.get("content"))
                if role in ("user", "assistant") and text.strip():
                    turns.append((role, text, date_str, line_no))
                    # Check if a user message confirms a pending async question
                    if role == "user" and pending_async:
                        still_pending = []
                        for qs, q_date, _ in pending_async:
                            matched_any = False
                            for q_idx, q in enumerate(qs):
                                q_text = str(q.get("question") or "").strip()
                                opts = [
                                    short_text(strip_recommended_tag(o.get("label") if isinstance(o, dict) else str(o))[0], 100)
                                    for o in (q.get("options") or [])
                                ]
                                opts = [o for o in opts if o]
                                if len(opts) < 2:
                                    continue
                                opt_set = {
                                    "question": q_text,
                                    "keys": [str(i + 1) for i in range(len(opts))],
                                    "options": opts,
                                    "recommended": None,
                                }
                                m = match_user_reply_to_options(text, opt_set)
                                if m:
                                    matched_any = True
                                    picked, pick_text = m
                                    combined = q_text + " " + " ".join(opts) + " " + text
                                    decisions.append({
                                        "source": "codex",
                                        "session_ref": hash_ref(str(path), line_no),
                                        "date": date_str or q_date,
                                        "kind": classify_kind(combined),
                                        "product_type": classify_product_type(combined),
                                        "question": short_text(q_text, 180),
                                        "options": opts,
                                        "recommended": None,
                                        "picked": picked,
                                        "pick_text": pick_text,
                                        "how_detected": "tool-card-confirmed",
                                        "confidence": "medium",
                                        "_seq": q_idx + 1,
                                    })
                            if not matched_any:
                                still_pending.append((qs, q_date, line_no))
                        pending_async = still_pending
        elif rtype not in ("event_msg", "turn_context", "world_state"):
            skipped += 1

    decisions.extend(extract_turn_decisions(turns, "codex", str(path)))
    return decisions, skipped, sorted(versions), notes


# ---------------------------------------------------------------------------
# Reader 3: Cursor desktop (state.vscdb) and CLI (store.db)
# Note: How Cursor stores structured choice cards is [unverified]; readers
# parse conversation text turns and fail soft when schemas are unrecognized.
# ---------------------------------------------------------------------------

def _copy_sqlite_readonly(db_path: Path, tmp_dir: Path) -> Path:
    dst = tmp_dir / db_path.name
    shutil.copy2(db_path, dst)
    for suffix in ("-wal", "-shm"):
        side = Path(str(db_path) + suffix)
        if side.is_file():
            try:
                shutil.copy2(side, Path(str(dst) + suffix))
            except OSError:
                pass
    return dst


def read_cursor_desktop_db(db_path: Path, max_rows: int = 50000):
    decisions = []
    skipped = 0
    versions = set()
    notes = []

    with tempfile.TemporaryDirectory() as tmp:
        try:
            copy_path = _copy_sqlite_readonly(db_path, Path(tmp))
            conn = sqlite3.connect(f"file:{copy_path}?mode=ro", uri=True)
        except Exception as exc:
            return [], 1, [], [f"Could not open Cursor desktop DB {db_path.name}: {exc}"]

        try:
            cur = conn.cursor()
            tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "cursorDiskKV" not in tables and "ItemTable" not in tables:
                notes.append(f"Unrecognized Cursor desktop DB schema in {db_path.name} (no cursorDiskKV or ItemTable)")
                return [], 1, [], notes

            if "cursorDiskKV" in tables:
                composers = {}
                bubbles_by_comp = defaultdict(dict)

                for key, val in cur.execute(
                    "SELECT key, value FROM cursorDiskKV WHERE key LIKE 'composerData:%' LIMIT ?",
                    (max_rows,),
                ):
                    try:
                        text_val = val.decode("utf-8", errors="replace") if isinstance(val, bytes) else str(val)
                        obj = json.loads(text_val)
                    except Exception:
                        skipped += 1
                        continue
                    if not isinstance(obj, dict):
                        skipped += 1
                        continue
                    if "_v" in obj:
                        versions.add("composer-v" + str(obj["_v"]))
                    cid = obj.get("composerId") or key.split(":", 1)[1]
                    composers[cid] = obj

                for rowid, key, val in cur.execute(
                    "SELECT rowid, key, value FROM cursorDiskKV WHERE key LIKE 'bubbleId:%' LIMIT ?",
                    (max_rows,),
                ):
                    parts = key.split(":", 2)
                    if len(parts) < 3:
                        skipped += 1
                        continue
                    cid, bid = parts[1], parts[2]
                    try:
                        text_val = val.decode("utf-8", errors="replace") if isinstance(val, bytes) else str(val)
                        obj = json.loads(text_val)
                    except Exception:
                        skipped += 1
                        continue
                    if not isinstance(obj, dict):
                        skipped += 1
                        continue
                    if "_v" in obj:
                        versions.add("bubble-v" + str(obj["_v"]))
                    obj["_rowid"] = rowid
                    bubbles_by_comp[cid][bid] = obj

                all_cids = sorted(set(composers.keys()) | set(bubbles_by_comp.keys()))
                for cid in all_cids:
                    comp = composers.get(cid, {})
                    comp_date = iso_date(comp.get("createdAt") or comp.get("lastUpdatedAt"))
                    ordered_bubbles = []

                    headers = comp.get("fullConversationHeadersOnly")
                    bmap = bubbles_by_comp.get(cid, {})
                    if isinstance(headers, list) and headers:
                        for h in headers:
                            bid = h.get("bubbleId") if isinstance(h, dict) else None
                            if bid and bid in bmap:
                                ordered_bubbles.append(bmap[bid])
                    if not ordered_bubbles and bmap:
                        ordered_bubbles = sorted(
                            bmap.values(),
                            key=lambda b: (str(b.get("createdAt") or ""), b.get("_rowid", 0)),
                        )
                    if not ordered_bubbles and isinstance(comp.get("conversation"), list):
                        ordered_bubbles = [b for b in comp["conversation"] if isinstance(b, dict)]

                    turns = []
                    for idx_b, b in enumerate(ordered_bubbles, 1):
                        btype = b.get("type")
                        role = "user" if btype == 1 else ("assistant" if btype == 2 else None)
                        text = b.get("text") if isinstance(b.get("text"), str) else ""
                        if role and text.strip():
                            bdate = iso_date(b.get("createdAt")) if b.get("createdAt") else comp_date
                            turns.append((role, text, bdate, idx_b))
                    decisions.extend(extract_turn_decisions(turns, "cursor-desktop", f"{db_path}#{cid}"))

            elif "ItemTable" in tables:
                # Legacy fallback
                row = cur.execute("SELECT value FROM ItemTable WHERE key='composer.composerData' LIMIT 1").fetchone()
                if not row:
                    notes.append(f"No recognized chat rows in ItemTable of {db_path.name}")
                else:
                    try:
                        data = json.loads(row[0].decode("utf-8", errors="replace") if isinstance(row[0], bytes) else str(row[0]))
                        for comp in (data.get("allComposers") or []):
                            if not isinstance(comp, dict):
                                continue
                            cid = str(comp.get("composerId") or "unknown")
                            cdate = iso_date(comp.get("createdAt"))
                            turns = []
                            for idx_b, b in enumerate(comp.get("conversation") or [], 1):
                                if not isinstance(b, dict):
                                    continue
                                role = "user" if b.get("type") == 1 else ("assistant" if b.get("type") == 2 else None)
                                text = b.get("text") if isinstance(b.get("text"), str) else ""
                                if role and text.strip():
                                    turns.append((role, text, cdate, idx_b))
                            decisions.extend(extract_turn_decisions(turns, "cursor-desktop", f"{db_path}#{cid}"))
                    except Exception:
                        skipped += 1
                        notes.append(f"Could not parse legacy composer.composerData in {db_path.name}")
        except sqlite3.DatabaseError as exc:
            notes.append(f"SQLite error reading Cursor desktop DB {db_path.name}: {exc}")
            skipped += 1
        finally:
            conn.close()

    return decisions, skipped, sorted(versions), notes


def _extract_protobuf_sha256_refs(blob_bytes: bytes):
    """Extract 32-byte sha256 child refs framed as 0x0a 0x20 <32 bytes>."""
    refs = []
    i = 0
    n = len(blob_bytes)
    while i + 34 <= n:
        if blob_bytes[i] == 0x0A and blob_bytes[i + 1] == 0x20:
            refs.append(blob_bytes[i + 2 : i + 34].hex())
            i += 34
        else:
            i += 1
    return refs


def _decode_blob_message(raw_data):
    if isinstance(raw_data, memoryview):
        raw_data = raw_data.tobytes()
    if isinstance(raw_data, bytes):
        try:
            text = raw_data.decode("utf-8")
        except UnicodeDecodeError:
            return None
    elif isinstance(raw_data, str):
        text = raw_data
    else:
        return None
    text = text.strip()
    if not text.startswith("{"):
        return None
    try:
        obj = json.loads(text)
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    role = obj.get("role")
    if role not in ("user", "assistant"):
        return None
    content = obj.get("content")
    if isinstance(content, str):
        msg_text = content
    elif isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        msg_text = "\n".join(parts)
    else:
        return None
    if not msg_text.strip():
        return None
    return (role, msg_text)


def read_cursor_cli_db(db_path: Path):
    decisions = []
    skipped = 0
    versions = []
    notes = []

    with tempfile.TemporaryDirectory() as tmp:
        try:
            copy_path = _copy_sqlite_readonly(db_path, Path(tmp))
            conn = sqlite3.connect(f"file:{copy_path}?mode=ro", uri=True)
        except Exception as exc:
            return [], 1, [], [f"Could not open Cursor CLI DB {db_path.name}: {exc}"]

        try:
            cur = conn.cursor()
            tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "blobs" not in tables:
                notes.append(f"Unrecognized Cursor CLI DB schema in {db_path.name} (no blobs table)")
                return [], 1, [], notes

            meta = {}
            if "meta" in tables:
                for row in cur.execute("SELECT value FROM meta LIMIT 5"):
                    val = row[0]
                    if isinstance(val, bytes):
                        val = val.decode("utf-8", errors="replace")
                    if isinstance(val, str):
                        # Try hex-encoded JSON, then plain JSON
                        for candidate in (val,):
                            try:
                                if re.fullmatch(r"[0-9a-fA-F]+", candidate.strip()) and len(candidate.strip()) % 2 == 0:
                                    meta = json.loads(bytes.fromhex(candidate.strip()).decode("utf-8"))
                                    break
                            except Exception:
                                pass
                            try:
                                meta = json.loads(candidate)
                                break
                            except Exception:
                                pass

            session_date = iso_date(meta.get("createdAt")) if meta.get("createdAt") else iso_date(db_path.stat().st_mtime)

            blob_map = {}
            ordered_ids = []
            for bid, data in cur.execute("SELECT id, data FROM blobs ORDER BY rowid ASC LIMIT 10000"):
                blob_map[str(bid)] = data
                ordered_ids.append(str(bid))

            # Walk from latestRootBlobId if present
            walked = []
            root_id = meta.get("latestRootBlobId")
            if root_id and str(root_id) in blob_map:
                visited = set()
                stack = [str(root_id)]
                while stack:
                    curr = stack.pop()
                    if curr in visited or curr not in blob_map:
                        continue
                    visited.add(curr)
                    raw = blob_map[curr]
                    msg = _decode_blob_message(raw)
                    if msg:
                        walked.append(msg)
                    elif isinstance(raw, (bytes, memoryview)):
                        refs = _extract_protobuf_sha256_refs(bytes(raw))
                        for ref in reversed(refs):
                            if ref in blob_map and ref not in visited:
                                stack.append(ref)

            if not walked:
                # Fallback: scan blobs in rowid order
                for bid in ordered_ids:
                    msg = _decode_blob_message(blob_map[bid])
                    if msg:
                        walked.append(msg)

            turns = [(role, text, session_date, i + 1) for i, (role, text) in enumerate(walked)]
            decisions.extend(extract_turn_decisions(turns, "cursor-cli", str(db_path)))
        except sqlite3.DatabaseError as exc:
            notes.append(f"SQLite error reading Cursor CLI DB {db_path.name}: {exc}")
            skipped += 1
        finally:
            conn.close()

    return decisions, skipped, versions, notes


# ---------------------------------------------------------------------------
# Reader 4: Kit receipts
# ---------------------------------------------------------------------------

def read_kit_receipts_file(path: Path):
    decisions = []
    skipped = 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line_no, raw in enumerate(f, 1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except Exception:
                    skipped += 1
                    continue
                if not isinstance(obj, dict):
                    skipped += 1
                    continue
                if obj.get("type") == "followup" and isinstance(obj.get("prediction_outcome"), dict):
                    po = obj["prediction_outcome"]
                    actual = po.get("actual_pick")
                    if actual:
                        decisions.append({
                            "source": "kit-receipts",
                            "session_ref": hash_ref(str(path), line_no),
                            "date": iso_date(obj.get("date")),
                            "kind": classify_kind(str(obj.get("summary") or "")),
                            "product_type": classify_product_type(str(obj.get("summary") or "")),
                            "question": short_text(str(obj.get("summary") or "Receipt follow-up"), 160),
                            "options": [short_text(str(actual), 100)],
                            "recommended": None,
                            "picked": short_text(str(actual), 100),
                            "pick_text": None,
                            "how_detected": "receipt-outcome",
                            "confidence": "medium",
                            "_seq": 1,
                        })
    except OSError:
        skipped += 1
    return decisions, skipped


# ---------------------------------------------------------------------------
# Domain taxonomy and classifier
# ---------------------------------------------------------------------------

KIT_DIR = Path(__file__).resolve().parent.parent
DOMAINS_FILE = KIT_DIR / "domains.json"
LOCAL_DOMAINS_REL = PROFILE_DIR_REL + "/domains.local.json"


def load_domains(root: Path = None) -> list:
    """Built-in domains from the kit, plus user domains from the local profile folder."""
    data = json.loads(DOMAINS_FILE.read_text(encoding="utf-8"))
    domains = [dict(d) for d in data.get("domains", [])]
    if root is not None:
        local = Path(root) / LOCAL_DOMAINS_REL
        if local.is_file():
            try:
                extra = json.loads(local.read_text(encoding="utf-8")).get("domains", [])
            except Exception:
                extra = []
            by_id = {d["id"]: i for i, d in enumerate(domains)}
            for d in extra:
                if not isinstance(d, dict) or not d.get("id") or not d.get("name"):
                    continue
                d = dict(d)
                d.setdefault("parent", None)
                d.setdefault("keywords", [])
                d.setdefault("definition", "")
                d["user_added"] = True
                if d["id"] in by_id:
                    domains[by_id[d["id"]]] = d
                else:
                    # Keep Other last
                    idx = next((i for i, x in enumerate(domains) if x["id"] == "other"), len(domains))
                    domains.insert(idx, d)
                    by_id = {x["id"]: i for i, x in enumerate(domains)}
    return domains


def domain_names(root: Path = None) -> dict:
    """Map lowercase id and name to the canonical domain name."""
    out = {}
    for d in load_domains(root):
        out[d["id"].lower()] = d["name"]
        out[d["name"].lower()] = d["name"]
    return out


def _keyword_hits(text: str, keyword: str) -> int:
    kw = keyword.lower().strip()
    if not kw:
        return 0
    pat = r"(?<![a-z0-9])" + re.escape(kw).replace(r"\ ", r"[\s-]+") + r"(?![a-z0-9])"
    return len(re.findall(pat, text))



# Phrase rules: (domain name, regex, weight). Scored per field.
DOMAIN_PHRASES = [
    ("Naming", r"\b(name|names|named|naming|rename|renamed|call it|called)\b", 2.0),
    ("Naming", r"\b(domain name|web address|sign-in address|contact address|email address|address pattern|\.com|\.app|\.dev)\b", 2.0),
    ("Naming", r"\bdomain\b(?! moves)", 1.5),
    ("Naming", r"\bfolder name\b|\brepo rename\b", 2.0),
    ("Copy", r"\btagline\b|\bheadline\b|\bwording\b|\bcopy\b(?! of)|\bsentence\b|\bpositioning\b", 2.0),
    ("Brand", r"\bbrand\b|\bbranding\b|\blogo\b|\bbrand icons?\b|\bopen graph\b|\bpositioning\b", 2.0),
    ("Design", r"\b(design|visual|visuals|mock|mocks|look|layout|font|serif|palette|theme|minimal|minimalist|polish|polished|icon|ui|style|motion|light and dark|dark look)\b", 1.5),
    ("Release", r"\b(merge|merged|republish|republished|publish|draft pr|draft prs|release|shipyard|testflight|launch playbooks?|app store)\b", 1.8),
    ("Onboarding", r"\b(onboarding|first run|get started|getting started|integrate|revert|loop mode|install|trigger words?|trial run)\b", 1.8),
    ("Pricing", r"\b(price|priced|unpriced|pricing|free|paid|upgrade|founding|stripe|checkout|offer|business model|open-core|payment)\b", 1.8),
    ("Tests", r"\b(unit tests?|test suite|checks?|verify|verification|test mode)\b", 1.2),
    ("Infrastructure", r"\b(hosting|replit|cloudflare|dns|routines?|worktree|mac|cloud vm|monorepo|repo layout|stack|deploy|deploys)\b", 1.6),
    ("Security", r"\b(security|token|secret|privacy|private|local only)\b", 1.5),
    ("Product", r"\b(start on|start-on|plan|build|prototype|lesson|next|hold|later|extend|park|skill|skills|draft it|double down|bet)\b", 1.0),
    ("SEO", r"\b(seo|search console)\b", 2.5),
    ("Data", r"\b(knowledge base|sweep|backup|labeling|database|schema)\b", 1.2),
    ("Authentication", r"\b(auth|authentication|firebase|replit auth|sign in|sign-in|signin|login|log in|oauth|passkey)\b", 2.0),
    ("Performance", r"\b(performance|latency|bundle size|startup time|slow)\b", 1.8),
    ("Caching", r"\b(cache|caching|cached|ttl|cache invalidation)\b", 2.0),
    ("Evals", r"\b(evals?|evaluation|grader|rubric)\b", 2.0),
    ("Accessibility", r"\b(accessibility|accessible|a11y|screen reader|wcag)\b", 2.0),
    ("Marketing", r"\b(marketing|campaign|waitlist|newsletter|outreach)\b", 1.6),
    ("GEO", r"\b(generative engine optimization|ai search|ai answers)\b", 2.2),
    ("AEO", r"\b(answer engine|answer engine optimization|featured snippet)\b", 2.2),
]

DOMAIN_NEGATIVE = [
    ("Tests", r"\btest mode\b", 1.2),
    ("Copy", r"\bcopy of\b|\bprinciples copy\b", 2.0),
    ("Authentication", r"\b(sign-in|signin|login) address\b", 2.0),
    ("Security", r"\bprivacy contact\b", 1.5),
]

# Existing row type, or the kit's kind mapped onto it.
ROW_TYPE_PRIORS = {
    "visual": {"Design": 2.0},
    "naming": {"Naming": 1.5},
    "offer": {"Pricing": 1.5},
    "build": {"Product": 0.5},
    "card": {},
}
KIND_TO_ROW_TYPE = {
    "taste": "visual",
    "naming": "naming",
    "build": "build",
    "scope": "build",
    "other": "card",
}

FIELD_WEIGHT_QUESTION = 3.0
FIELD_WEIGHT_OPTIONS = 1.5
FIELD_WEIGHT_PICK = 1.0
USER_HINT_BOOST = 3.0
_HINT_STOP = {
    "the", "a", "an", "and", "or", "to", "of", "for", "in", "on", "is", "it", "this", "that",
    "with", "should", "what", "which", "how", "do", "i", "my", "we", "you", "be", "as", "at",
}


def _options_text(options) -> str:
    if options is None:
        return ""
    if isinstance(options, str):
        return options
    return " ".join(str(o) for o in options)


def _row_type(decision: dict) -> str:
    explicit = decision.get("row_type")
    if explicit in ROW_TYPE_PRIORS:
        return explicit
    kind = decision.get("kind")
    if kind in KIND_TO_ROW_TYPE:
        return KIND_TO_ROW_TYPE[kind]
    return "card"


def _content_tokens(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in _HINT_STOP and len(t) > 2}


def _score_field(text: str, weight: float, scores: dict, question_field: bool) -> None:
    low = (text or "").lower()
    if not low:
        return
    for dom, pat, wt in DOMAIN_PHRASES:
        n = len(re.findall(pat, low))
        if n:
            scores[dom] = scores.get(dom, 0.0) + weight * wt * min(n, 3)
    for dom, pat, wt in DOMAIN_NEGATIVE:
        if re.search(pat, low):
            scores[dom] = scores.get(dom, 0.0) - weight * wt
    if question_field and re.search(r"\bchecks?\b", low):
        scores["Tests"] = scores.get("Tests", 0.0) + 3.0
    if re.search(r"\bwho to name\b|\breal names\b|\bname anyone\b", low):
        scores["Naming"] = scores.get("Naming", 0.0) - weight * 2.0
        scores["Copy"] = scores.get("Copy", 0.0) + weight * 2.0


def classify_decision_domains(
    question: str,
    options=None,
    picked: str = "",
    row_type: str = None,
    skipped: bool = False,
    domains: list = None,
    hints: list = None,
) -> dict:
    """Field-aware domain tag. Question weighs more than options, which weigh more than the pick."""
    domains = domains if domains is not None else load_domains()
    by_name = {d["name"]: d for d in domains}
    scores = {}
    q = str(question or "")
    o = _options_text(options)
    p = "" if picked is None else str(picked)
    _score_field(q, FIELD_WEIGHT_QUESTION, scores, True)
    _score_field(o, FIELD_WEIGHT_OPTIONS, scores, False)
    _score_field(p, FIELD_WEIGHT_PICK, scores, False)

    # User-added domains keep keyword matching, weighted by field.
    for d in domains:
        if not d.get("user_added") or d["id"] == "other":
            continue
        for text, w in ((q, FIELD_WEIGHT_QUESTION), (o, FIELD_WEIGHT_OPTIONS), (p, FIELD_WEIGHT_PICK)):
            hits = sum(_keyword_hits(normalize_text(text), kw) for kw in d.get("keywords") or [])
            if hits:
                scores[d["name"]] = scores.get(d["name"], 0.0) + w * hits

    if row_type == "visual" and re.search(r"\b(assets?|screenshots?|landing pages?|preview)\b", q.lower()):
        scores["Release"] = scores.get("Release", 0.0) - 4.0

    for dom, boost in ROW_TYPE_PRIORS.get(row_type or "", {}).items():
        scores[dom] = scores.get(dom, 0.0) + boost

    if hints:
        qtok = _content_tokens(q)
        for htoks, hdom in hints:
            if hdom and len(qtok & set(htoks)) >= 2:
                scores[hdom] = scores.get(hdom, 0.0) + USER_HINT_BOOST

    scores = {k: v for k, v in scores.items() if v > 0 and k in by_name}
    if not scores:
        if (row_type in ("card", "build")) and not skipped:
            primary = "Product" if "Product" in by_name else "Other"
            return {"primary": primary, "secondary": [], "confidence": "low", "scores": {}}
        return {"primary": "Other", "secondary": [], "confidence": "low", "scores": {}}

    order = {d["name"]: i for i, d in enumerate(domains)}
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top, ts = ranked[0]
    ss = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = ts - ss
    secondary = [name for name, val in ranked[1:] if val * 2 >= ts]
    parent_id = by_name.get(top, {}).get("parent")
    if parent_id:
        parent_name = next((d["name"] for d in domains if d["id"] == parent_id), None)
        if parent_name and parent_name not in secondary and parent_name != top:
            secondary.append(parent_name)
    if ts >= 6 and margin >= 3:
        conf = "high"
    elif ts >= 3 and margin >= 1.5:
        conf = "medium"
    else:
        conf = "low"
    return {
        "primary": top,
        "secondary": secondary,
        "confidence": conf,
        "scores": {k: round(v, 3) for k, v in ranked},
    }


def classify_domains(text: str, domains: list = None) -> dict:
    """Classify a single piece of text (a prompt or a command) by domain."""
    return classify_decision_domains(text, "", "", row_type=None, skipped=True, domains=domains)


def _retag_hints(decisions: list, edits: list) -> list:
    by_id = {d.get("id"): d for d in decisions}
    hints = []
    for e in edits or []:
        if e.get("type") != "retag":
            continue
        d = by_id.get(e.get("decision_id"))
        if not d or not e.get("domain"):
            continue
        toks = _content_tokens(str(d.get("question") or ""))
        if len(toks) >= 2:
            hints.append((toks, e["domain"]))
    return hints


def apply_domain_corrections(decisions: list, edits: list, domains: list = None) -> None:
    """Apply user retags. Corrections win over the classifier and survive a rebuild."""
    names = domain_names() if domains is None else None
    if domains is not None:
        names = {}
        for d in domains:
            names[d["id"].lower()] = d["name"]
            names[d["name"].lower()] = d["name"]
    by_id = {d.get("id"): d for d in decisions}
    for e in edits or []:
        if e.get("type") != "retag":
            continue
        d = by_id.get(e.get("decision_id"))
        if not d:
            continue
        dom = names.get(str(e.get("domain") or "").lower())
        if not dom:
            continue
        d["domain"] = dom
        if e.get("secondary_domains") is not None:
            d["secondary_domains"] = [
                names[s.lower()] for s in e.get("secondary_domains") or [] if str(s).lower() in names
            ]
        d["domain_confidence"] = "high"
        d["domain_corrected_by_user"] = True


def tag_decision_domains(decisions: list, domains: list, edits: list = None) -> None:
    hints = _retag_hints(decisions, edits or [])
    for d in decisions:
        picked = d.get("picked")
        skipped = bool(d.get("skipped")) or picked in (None, "")
        pick_bits = " ".join(x for x in ["" if picked is None else str(picked), str(d.get("pick_text") or "")] if x)
        c = classify_decision_domains(
            str(d.get("question") or ""),
            d.get("options"),
            pick_bits,
            row_type=_row_type(d),
            skipped=skipped,
            domains=domains,
            hints=hints,
        )
        d["domain"] = c["primary"]
        d["secondary_domains"] = c["secondary"]
        d["domain_confidence"] = c["confidence"]
    apply_domain_corrections(decisions, edits or [], domains)


# ---------------------------------------------------------------------------
# Redact, dedupe, reversals, edits, summarize
# ---------------------------------------------------------------------------

def sanitize_and_filter(raw_decisions: list):
    """Apply personal-topic drop and secret/contact redaction before writing."""
    clean = []
    dropped_personal = Counter()
    redacted_counts = Counter()

    for d in raw_decisions:
        full_text = " ".join([
            str(d.get("question") or ""),
            " ".join(str(o) for o in (d.get("options") or [])),
            str(d.get("picked") or ""),
            str(d.get("pick_text") or ""),
        ])
        topic = detect_personal_topic(full_text)
        if topic:
            dropped_personal[topic] += 1
            continue

        tags = []
        q_clean, t1 = redact_text(str(d.get("question") or ""))
        tags.extend(t1)

        opts_clean = []
        for o in (d.get("options") or []):
            oc, to = redact_text(str(o))
            opts_clean.append(oc)
            tags.extend(to)

        rec = d.get("recommended")
        if rec is not None:
            rec, tr = redact_text(str(rec))
            tags.extend(tr)

        picked, tp = redact_text(str(d.get("picked") or "unclear"))
        tags.extend(tp)

        pick_text = d.get("pick_text")
        if pick_text is not None:
            pick_text, tpt = redact_text(str(pick_text))
            tags.extend(tpt)

        unique_tags = sorted(set(tags))
        for t in unique_tags:
            redacted_counts[t] += 1

        rec_out = {
            "id": make_decision_id(d["source"], d["session_ref"], q_clean, d.get("_seq", 0)),
            "source": d["source"],
            "session_ref": d["session_ref"],
            "date": d["date"],
            "kind": d["kind"],
            "product_type": d["product_type"],
            "question": q_clean,
            "options": opts_clean,
            "recommended": rec,
            "picked": picked,
            "pick_text": pick_text,
            "how_detected": d["how_detected"],
            "confidence": d["confidence"],
            "superseded_by": None,
            "redactions": unique_tags,
        }
        clean.append(rec_out)

    return clean, dict(dropped_personal), dict(redacted_counts)


def dedupe_and_mark_reversals(decisions: list):
    """Dedupe repeated questions in resumed/rewritten sessions and mark reversals."""
    # Sort chronologically so later answers win
    ordered = sorted(decisions, key=lambda d: (d["date"], d["id"]))

    # Dedupe: same (source, normalized question, normalized sorted options, picked)
    deduped = []
    seen_exact = {}
    for d in ordered:
        key = (
            d["source"],
            normalize_text(d["question"]),
            tuple(sorted(normalize_text(o) for o in d["options"])),
            normalize_text(d["picked"]),
        )
        if key in seen_exact:
            # Keep the latest copy
            deduped[seen_exact[key]] = d
        else:
            seen_exact[key] = len(deduped)
            deduped.append(d)

    # Reversals: same (normalized question, normalized sorted options) with a different later pick
    by_q = {}
    for d in deduped:
        qkey = (
            normalize_text(d["question"]),
            tuple(sorted(normalize_text(o) for o in d["options"])),
        )
        if qkey in by_q:
            prev = by_q[qkey]
            if normalize_text(prev["picked"]) != normalize_text(d["picked"]):
                prev["superseded_by"] = d["id"]
        by_q[qkey] = d

    return deduped


def load_edits(profile_dir: Path):
    edits_path = profile_dir / "edits.jsonl"
    if not edits_path.is_file():
        return []
    edits = []
    for line in edits_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            edits.append(json.loads(line))
        except Exception:
            pass
    return edits


def apply_edits(decisions: list, edits: list):
    by_id = {d["id"]: dict(d) for d in decisions}
    custom_prefs = []
    for e in edits:
        etype = e.get("type")
        if etype == "override":
            did = e.get("decision_id")
            if did in by_id:
                if e.get("picked") is not None:
                    by_id[did]["picked"] = e["picked"]
                if e.get("kind") is not None:
                    by_id[did]["kind"] = e["kind"]
                by_id[did]["edited_by_user"] = True
        elif etype == "drop":
            did = e.get("decision_id")
            by_id.pop(did, None)
        elif etype == "preference":
            custom_prefs.append(e)
    return list(by_id.values()), custom_prefs


def recency_weight(date_str: str, ref_date: datetime = None) -> float:
    ref = ref_date or datetime.now(timezone.utc)
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except Exception:
        return 0.5
    age_days = max(0.0, (ref - dt).total_seconds() / 86400.0)
    return math.pow(0.5, age_days / HALF_LIFE_DAYS)


def summarize_preferences(decisions: list, custom_prefs: list = None, ref_date: datetime = None):
    """Group active decisions by kind and product_type into strong (>=3) and weak (1-2) signals."""
    active = [d for d in decisions if d.get("superseded_by") is None and d.get("picked") not in ("unclear",)]
    grouped = defaultdict(lambda: defaultdict(list))  # kind -> (product_type, picked_norm) -> [decisions]

    for d in active:
        label = d["picked"]
        if label == "other" and d.get("pick_text"):
            label = d["pick_text"]
        if label == "rejected":
            key_label = "Avoid: " + (d["options"][0] if d["options"] else d["question"])
        else:
            key_label = label
        grouped[d["kind"]][(d["product_type"], normalize_text(key_label))].append((key_label, d))

    summary = {}
    for kind in ("taste", "naming", "build", "scope", "other"):
        items = []
        for (ptype, _), entries in grouped.get(kind, {}).items():
            display = entries[-1][0]
            decs = [e[1] for e in entries]
            weight = sum(recency_weight(x["date"], ref_date) for x in decs)
            latest = max(x["date"] for x in decs)
            items.append({
                "label": display,
                "product_type": ptype,
                "count": len(decs),
                "strength": "strong" if len(decs) >= 3 else "weak",
                "weight": round(weight, 3),
                "latest": latest,
                "evidence_ids": [x["id"] for x in decs],
            })
        items.sort(key=lambda x: (-x["count"], -x["weight"], x["label"]))
        summary[kind] = items

    # User-added custom preferences appear at the top of their kind
    for cp in (custom_prefs or []):
        k = cp.get("kind", "other")
        if k not in summary:
            summary[k] = []
        summary[k].insert(0, {
            "label": cp.get("text", ""),
            "product_type": cp.get("product_type", "general"),
            "count": 1,
            "strength": "user-edit",
            "weight": 10.0,
            "latest": iso_date(cp.get("date")),
            "evidence_ids": ["user-edit"],
        })
    return summary


def render_kind_markdown(title: str, items: list) -> str:
    lines = [f"# {title}", "", "Local only. Built from your past session choices. User edits win on rebuild.", ""]
    strong = [i for i in items if i["strength"] in ("strong", "user-edit")]
    weak = [i for i in items if i["strength"] == "weak"]

    lines.append("## Strong signals (3 or more picks, or user edit)")
    lines.append("")
    if not strong:
        lines.append("- None yet.")
    else:
        for i in strong:
            ids = ", ".join(i["evidence_ids"][:5])
            lines.append(
                f"- **{i['label']}** ({i['product_type']}, {i['count']} pick(s), latest {i['latest']}, ids: {ids})"
            )
    lines.append("")
    lines.append("## Weak signals (1 to 2 picks)")
    lines.append("")
    if not weak:
        lines.append("- None yet.")
    else:
        for i in weak:
            ids = ", ".join(i["evidence_ids"][:5])
            lines.append(
                f"- {i['label']} ({i['product_type']}, {i['count']} pick(s), latest {i['latest']}, ids: {ids})"
            )
    lines.append("")
    return "\n".join(lines)


def render_decision_profile_md(summary: dict, decisions: list, score_info: dict = None) -> str:
    active = [d for d in decisions if d.get("superseded_by") is None]
    lines = [
        "# Decision profile",
        "",
        "Local summary for loops. Predictions only rank and pre-fill options, labeled "
        '"Predicted from your past picks". A prediction never approves any action.',
        "",
        f"Active decisions: {len(active)} (total logged: {len(decisions)}).",
    ]
    if score_info:
        if score_info["status"] == "not_enough_evidence":
            lines.append(
                f"Held-out score: not enough evidence ({score_info['held_out_count']} held-out picks; "
                f"need {score_info['min_held_out']})."
            )
        else:
            lines.append(
                f"Held-out score: {score_info['predictor_accuracy']*100:.1f}% vs baseline "
                f"{score_info['baseline_accuracy']*100:.1f}% (gap {score_info['gap_pp']:+.1f} pp on "
                f"{score_info['held_out_count']} picks, status: {score_info['status']})."
            )
    lines.append("")

    lines.append("## By domain")
    lines.append("")
    by_domain = defaultdict(list)
    for d in active:
        by_domain[d.get("domain", "Other")].append(d)
    if not by_domain:
        lines.append("- Not enough picks yet.")
    for dom in sorted(by_domain, key=lambda k: (-len(by_domain[k]), k)):
        items = by_domain[dom]
        picks = Counter()
        for d in items:
            label = d["picked"]
            if label == "other" and d.get("pick_text"):
                label = d["pick_text"]
            picks[short_text(str(label), 80)] += 1
        top = "; ".join(f"{lab} ({n})" for lab, n in picks.most_common(3))
        lines.append(f"- **{dom}**: {len(items)} decision(s). Top picks: {top}")
    if score_info and score_info.get("by_domain"):
        lines.append("")
        lines.append("Per-domain held-out accuracy:")
        lines.append("")
        for dom, info in sorted(score_info["by_domain"].items()):
            if info.get("status") == "not_enough_evidence":
                lines.append(f"- {dom}: not enough evidence ({info['held_out_count']} held-out pick(s)).")
            else:
                lines.append(
                    f"- {dom}: {info['predictor_accuracy']*100:.1f}% vs baseline {info['baseline_accuracy']*100:.1f}% "
                    f"({info['held_out_count']} held-out pick(s))."
                )
    lines.append("")

    for kind, heading in (
        ("taste", "Visual taste"),
        ("naming", "Naming"),
        ("build", "Build patterns"),
        ("scope", "Scope and process"),
    ):
        lines.append(f"## {heading}")
        lines.append("")
        items = summary.get(kind, [])[:8]
        if not items:
            lines.append("- Not enough picks yet.")
        else:
            for i in items:
                tag = "strong" if i["strength"] in ("strong", "user-edit") else "weak"
                lines.append(
                    f"- {i['label']} [{tag}, {i['product_type']}, {i['count']} pick(s), latest {i['latest']}]"
                )
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Predictor and held-out scoring
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> set:
    stop = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is", "it", "by", "as", "at"}
    return {t for t in re.findall(r"[a-z0-9]+", normalize_text(text)) if len(t) > 1 and t not in stop}


MIN_DOMAIN_EVIDENCE = 3


def predict_from_decisions(train_decisions: list, kind: str, product_type: str, options: list, recommended=None, ref_date=None, domain: str = None):
    """Rank options using recency-weighted past picks. Deterministic, stdlib-only.

    With a domain, same-domain evidence is used first. If that domain has fewer than
    MIN_DOMAIN_EVIDENCE active decisions, the overall history is used and the result
    is labeled as a fallback.
    """
    if domain:
        same = [
            d for d in train_decisions
            if d.get("superseded_by") is None
            and d.get("picked") not in ("unclear", None)
            and (d.get("domain") == domain or domain in (d.get("secondary_domains") or []))
        ]
        if len(same) >= MIN_DOMAIN_EVIDENCE:
            res = _predict_core(same, kind, product_type, options, recommended, ref_date)
            res["domain"] = domain
            res["evidence_scope"] = "same-domain"
            res["fallback"] = False
            return res
        res = _predict_core(train_decisions, kind, product_type, options, recommended, ref_date)
        res["domain"] = domain
        res["evidence_scope"] = "overall (fallback: fewer than %d same-domain decisions)" % MIN_DOMAIN_EVIDENCE
        res["fallback"] = True
        return res
    res = _predict_core(train_decisions, kind, product_type, options, recommended, ref_date)
    res["domain"] = None
    res["evidence_scope"] = "overall"
    res["fallback"] = False
    return res


def _predict_core(train_decisions: list, kind: str, product_type: str, options: list, recommended=None, ref_date=None):
    """Rank options using recency-weighted past picks. Deterministic, stdlib-only."""
    active = [
        d for d in train_decisions
        if d.get("superseded_by") is None and d.get("picked") not in ("unclear", None)
    ]

    # Precompute token weights from picked vs unpicked options in past decisions
    pos_tokens = defaultdict(float)
    neg_tokens = defaultdict(float)
    label_wins = defaultdict(float)
    label_losses = defaultdict(float)
    evidence_by_token = defaultdict(list)
    evidence_by_label = defaultdict(list)

    rec_total = 0.0
    rec_followed = 0.0

    for d in active:
        w = recency_weight(d["date"], ref_date)
        if d.get("kind") == kind:
            w *= 2.0
        if d.get("product_type") == product_type:
            w *= 1.5

        picked = d.get("picked")
        picked_norm = normalize_text(picked)

        if d.get("recommended"):
            rec_total += w
            if normalize_text(d["recommended"]) == picked_norm:
                rec_followed += w

        if picked != "rejected":
            label_wins[picked_norm] += w
            evidence_by_label[picked_norm].append(d["id"])
            for tok in _tokenize(picked):
                pos_tokens[tok] += w
                evidence_by_token[tok].append(d["id"])
            for opt in (d.get("options") or []):
                onorm = normalize_text(opt)
                if onorm != picked_norm:
                    label_losses[onorm] += w * 0.6
                    for tok in _tokenize(opt):
                        neg_tokens[tok] += w * 0.4
        else:
            for opt in (d.get("options") or []):
                onorm = normalize_text(opt)
                label_losses[onorm] += w
                for tok in _tokenize(opt):
                    neg_tokens[tok] += w

    follow_rate = (rec_followed / rec_total) if rec_total > 0 else 0.5

    scored = []
    for idx, opt in enumerate(options):
        onorm = normalize_text(opt)
        score = 0.0
        ev_ids = []

        # Exact normalized label history
        if label_wins[onorm] or label_losses[onorm]:
            score += 2.5 * (label_wins[onorm] - label_losses[onorm])
            ev_ids.extend(evidence_by_label[onorm])

        # Token overlap history
        toks = _tokenize(opt)
        if toks:
            tok_score = 0.0
            for tok in toks:
                tok_score += pos_tokens[tok] - neg_tokens[tok]
                if pos_tokens[tok] > 0:
                    ev_ids.extend(evidence_by_token[tok][:3])
            score += tok_score / max(1, len(toks))

        # Recommended prior scaled by user's historical follow rate
        if recommended and normalize_text(recommended) == onorm:
            score += (follow_rate - 0.5) * 1.2

        scored.append((score, -idx, opt, sorted(set(ev_ids))[:5]))

    scored.sort(reverse=True)
    top_score, _, top_opt, top_ev = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    margin = max(0.0, top_score - second_score)
    # Map margin to bounded confidence in [0.2, 0.95]
    if not top_ev and top_score == 0.0:
        conf = 0.2
    else:
        conf = round(min(0.95, 0.4 + 0.55 * (1.0 - math.exp(-margin / 2.5))), 3)

    return {
        "label": "Predicted from your past picks",
        "predicted_pick": top_opt,
        "ranked_options": [s[2] for s in scored],
        "confidence": conf,
        "evidence_ids": top_ev,
        "baseline_pick": recommended if recommended else (options[0] if options else None),
        "never_auto_approve": True,
    }


def score_held_out(decisions: list, min_held_out: int = MIN_HELD_OUT_DEFAULT):
    """Time-based 80/20 split, scored in the same batch against always-pick-recommended."""
    scorable = [
        d for d in decisions
        if d.get("superseded_by") is None
        and d.get("confidence") in ("high", "medium")
        and d.get("picked") not in ("unclear", "rejected", "other", None)
        and d.get("source") not in ("reference", "own-work", "stated")
        and isinstance(d.get("options"), list)
        and len(d["options"]) >= 2
        and d["picked"] in d["options"]
    ]
    scorable.sort(key=lambda d: (d["date"], d["id"]))

    n = len(scorable)
    held_n = max(1, int(round(n * 0.20))) if n >= 2 else 0
    train = scorable[: n - held_n]
    held = scorable[n - held_n :]

    if len(held) < min_held_out:
        return {
            "status": "not_enough_evidence",
            "scorable_count": n,
            "train_count": len(train),
            "held_out_count": len(held),
            "min_held_out": min_held_out,
            "predictor_accuracy": None,
            "baseline_accuracy": None,
            "gap_pp": None,
            "target_pp": TARGET_GAIN_PP,
            "gain_under_20_pct": None,
            "held_out_ids": [d["id"] for d in held],
        }

    pred_hits = 0
    base_hits = 0
    per_domain = defaultdict(lambda: {"held_out_count": 0, "pred_hits": 0, "base_hits": 0, "fallbacks": 0})
    for d in held:
        dom = d.get("domain") or "Other"
        pred = predict_from_decisions(
            train,
            d["kind"],
            d["product_type"],
            d["options"],
            recommended=d.get("recommended"),
            domain=dom,
        )
        hit = normalize_text(pred["predicted_pick"]) == normalize_text(d["picked"])
        if hit:
            pred_hits += 1
        base_pick = d.get("recommended") if d.get("recommended") else d["options"][0]
        bhit = normalize_text(base_pick) == normalize_text(d["picked"])
        if bhit:
            base_hits += 1
        pd_ = per_domain[dom]
        pd_["held_out_count"] += 1
        pd_["pred_hits"] += 1 if hit else 0
        pd_["base_hits"] += 1 if bhit else 0
        pd_["fallbacks"] += 1 if pred.get("fallback") else 0
    by_domain = {}
    for dom, v in per_domain.items():
        if v["held_out_count"] < MIN_DOMAIN_HELD_OUT:
            by_domain[dom] = {"status": "not_enough_evidence", "held_out_count": v["held_out_count"], "min_held_out": MIN_DOMAIN_HELD_OUT}
        else:
            by_domain[dom] = {
                "status": "scored",
                "held_out_count": v["held_out_count"],
                "predictor_accuracy": round(v["pred_hits"] / v["held_out_count"], 4),
                "baseline_accuracy": round(v["base_hits"] / v["held_out_count"], 4),
                "gap_pp": round((v["pred_hits"] - v["base_hits"]) / v["held_out_count"] * 100.0, 2),
                "fallbacks": v["fallbacks"],
            }

    pred_acc = pred_hits / len(held)
    base_acc = base_hits / len(held)
    gap_pp = round((pred_acc - base_acc) * 100.0, 2)
    rel_gain = ((pred_acc - base_acc) / base_acc) if base_acc > 0 else (1.0 if pred_acc > 0 else 0.0)

    return {
        "status": "passed" if gap_pp >= TARGET_GAIN_PP else "below_target",
        "scorable_count": n,
        "train_count": len(train),
        "held_out_count": len(held),
        "min_held_out": min_held_out,
        "predictor_accuracy": round(pred_acc, 4),
        "baseline_accuracy": round(base_acc, 4),
        "gap_pp": gap_pp,
        "target_pp": TARGET_GAIN_PP,
        "gain_under_20_pct": rel_gain < 0.20,
        "held_out_ids": [d["id"] for d in held],
        "by_domain": by_domain,
    }


# ---------------------------------------------------------------------------
# Git exclude helper
# ---------------------------------------------------------------------------

def ensure_git_exclude(root: Path):
    """Add .loops-with-receipts/profile/ to .git/info/exclude if inside a git repo."""
    git_dir = root / ".git"
    if not git_dir.is_dir():
        return False, "not a git repo"
    exclude_path = git_dir / "info" / "exclude"
    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    entry = ".loops-with-receipts/profile/"
    existing = exclude_path.read_text(encoding="utf-8", errors="replace") if exclude_path.is_file() else ""
    if entry not in existing.splitlines():
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        exclude_path.write_text(existing + prefix + entry + "\n", encoding="utf-8")

    # Confirm via git check-ignore if git is available
    git_bin = shutil.which("git")
    if git_bin:
        p = subprocess.run(
            [git_bin, "-C", str(root), "check-ignore", "-q", ".loops-with-receipts/profile/profile.json"],
            capture_output=True,
        )
        return p.returncode == 0, "excluded in .git/info/exclude"
    return True, "added to .git/info/exclude"


# ---------------------------------------------------------------------------
# Build candidate profile in memory (used by both build and weekly refresh)
# ---------------------------------------------------------------------------

def build_candidate(root: Path, overrides: dict = None):
    discovered, meta_summary = discover_sources(root, overrides)
    raw_decisions = []
    source_report = {}
    notes = []

    # Claude Code
    cc_skipped = 0
    cc_versions = set()
    for p in discovered["claude-code"]:
        decs, sk, vers = read_claude_file(p)
        raw_decisions.extend(decs)
        cc_skipped += sk
        cc_versions.update(vers)
    source_report["claude-code"] = {
        **meta_summary["claude-code"],
        "skipped_lines": cc_skipped,
        "versions": sorted(cc_versions),
    }

    # Codex CLI
    cx_skipped = 0
    cx_versions = set()
    for p in discovered["codex"] + discovered["codex-zst"]:
        decs, sk, vers, ns = read_codex_file(p)
        raw_decisions.extend(decs)
        cx_skipped += sk
        cx_versions.update(vers)
        notes.extend(ns)
    source_report["codex"] = {
        "files": meta_summary["codex"]["files"] + meta_summary["codex-zst"]["files"],
        "zst_files": meta_summary["codex-zst"]["files"],
        "bytes": meta_summary["codex"]["bytes"] + meta_summary["codex-zst"]["bytes"],
        "earliest": meta_summary["codex"]["earliest"] or meta_summary["codex-zst"]["earliest"],
        "latest": meta_summary["codex"]["latest"] or meta_summary["codex-zst"]["latest"],
        "skipped_lines": cx_skipped,
        "versions": sorted(cx_versions),
    }

    # Cursor desktop
    cd_skipped = 0
    cd_versions = set()
    for p in discovered["cursor-desktop"]:
        decs, sk, vers, ns = read_cursor_desktop_db(p)
        raw_decisions.extend(decs)
        cd_skipped += sk
        cd_versions.update(vers)
        notes.extend(ns)
    source_report["cursor-desktop"] = {
        **meta_summary["cursor-desktop"],
        "skipped_rows": cd_skipped,
        "versions": sorted(cd_versions),
        "choice_cards_verified": False,
    }

    # Cursor CLI
    cl_skipped = 0
    for p in discovered["cursor-cli"]:
        decs, sk, _, ns = read_cursor_cli_db(p)
        raw_decisions.extend(decs)
        cl_skipped += sk
        notes.extend(ns)
    source_report["cursor-cli"] = {
        **meta_summary["cursor-cli"],
        "skipped_rows": cl_skipped,
        "choice_cards_verified": False,
    }

    # Kit receipts
    kr_skipped = 0
    for p in discovered["kit-receipts"]:
        decs, sk = read_kit_receipts_file(p)
        raw_decisions.extend(decs)
        kr_skipped += sk
    source_report["kit-receipts"] = {
        **meta_summary["kit-receipts"],
        "skipped_lines": kr_skipped,
    }

    clean, dropped_personal, redacted_counts = sanitize_and_filter(raw_decisions)
    deduped = dedupe_and_mark_reversals(clean)

    profile_dir = root / PROFILE_DIR_REL
    edits = load_edits(profile_dir)
    final_decisions, custom_prefs = apply_edits(deduped, edits)
    final_decisions = merge_local_picks(final_decisions, load_local_picks(profile_dir))
    tag_decision_domains(final_decisions, load_domains(root), edits)
    summary = summarize_preferences(final_decisions, custom_prefs)
    score_info = score_held_out(final_decisions)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sources_json = {
        "profile_version": PROFILE_VERSION,
        "built_at": now_iso,
        "sources": source_report,
        "dropped_personal": dropped_personal,
        "redacted_counts": redacted_counts,
        "notes": notes,
    }
    profile_json = {
        "profile_version": PROFILE_VERSION,
        "built_at": now_iso,
        "decision_count": len(final_decisions),
        "active_decision_count": sum(1 for d in final_decisions if d.get("superseded_by") is None),
        "counts_by_confidence": dict(Counter(d["confidence"] for d in final_decisions)),
        "counts_by_kind": dict(Counter(d["kind"] for d in final_decisions)),
        "counts_by_source": dict(Counter(d["source"] for d in final_decisions)),
        "counts_by_domain": dict(Counter(d.get("domain", "Other") for d in final_decisions)),
        "dropped_personal": dropped_personal,
        "redacted_counts": redacted_counts,
        "score": score_info,
    }

    return {
        "decisions": final_decisions,
        "summary": summary,
        "sources_json": sources_json,
        "profile_json": profile_json,
        "taste_md": render_kind_markdown("Visual taste", summary.get("taste", [])),
        "naming_md": render_kind_markdown("Naming", summary.get("naming", [])),
        "build_md": render_kind_markdown("Build patterns", summary.get("build", [])),
        "decision_profile_md": render_decision_profile_md(summary, final_decisions, score_info),
    }


def write_candidate(root: Path, candidate: dict, write_receipt: bool = True):
    profile_dir = root / PROFILE_DIR_REL
    profile_dir.mkdir(parents=True, exist_ok=True)

    (profile_dir / "sources.json").write_text(
        json.dumps(candidate["sources_json"], indent=2) + "\n", encoding="utf-8"
    )
    (profile_dir / "profile.json").write_text(
        json.dumps(candidate["profile_json"], indent=2) + "\n", encoding="utf-8"
    )
    with (profile_dir / "decisions.jsonl").open("w", encoding="utf-8") as f:
        for d in candidate["decisions"]:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (profile_dir / "taste.md").write_text(candidate["taste_md"], encoding="utf-8")
    (profile_dir / "naming.md").write_text(candidate["naming_md"], encoding="utf-8")
    (profile_dir / "build-patterns.md").write_text(candidate["build_md"], encoding="utf-8")
    (profile_dir / "decision-profile.md").write_text(candidate["decision_profile_md"], encoding="utf-8")
    edits_path = profile_dir / "edits.jsonl"
    if not edits_path.exists():
        edits_path.write_text("", encoding="utf-8")

    excluded_ok, excluded_note = ensure_git_exclude(root)

    receipt_path = None
    if write_receipt and (root / "receipts").is_dir():
        receipt_path = append_profile_receipt(root, candidate["profile_json"], excluded_ok)

    return profile_dir, excluded_ok, excluded_note, receipt_path


def append_profile_receipt(root: Path, profile_json: dict, excluded_ok: bool):
    now = datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    stamp = now.strftime("%Y%m%dt%H%M%S") + ("%06d" % now.microsecond) + "z"
    dropped_total = sum((profile_json.get("dropped_personal") or {}).values())
    redacted_total = sum((profile_json.get("redacted_counts") or {}).values())
    finding = (
        f"Local decision profile built with {profile_json['decision_count']} decision(s) "
        f"(dropped {dropped_total} personal, redacted {redacted_total} item(s)). "
        "Counts only; no profile text stored in receipt."
    )
    receipt = {
        "schema_version": "0.4.0",
        "type": "receipt",
        "id": "receipt-profile-" + stamp,
        "loop": {"id": "loop-decision-profile", "name": "Decision profile", "cadence": "weekly"},
        "run": {
            "id": None,
            "date": now.strftime("%Y-%m-%d"),
            "timezone": "UTC",
            "started_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "result": "clean",
        },
        "finding": finding,
        "status": {"state": "passed", "label": "Profile updated"},
        "checks": [
            {
                "id": "check-1",
                "name": "Profile excluded from git" if excluded_ok else "Profile written locally",
                "status": "passed",
                "evidence_ids": ["evidence-1"],
            }
        ],
        "evidence": [
            {
                "id": "evidence-1",
                "type": "real-check",
                "description": finding,
                "produced_by": "independent",
            }
        ],
        "privacy": {"visibility": "private", "redacted_fields": []},
        "stop_reason": "Profile written after user approval.",
    }
    path = root / "receipts" / (month + ".jsonl")
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(receipt, ensure_ascii=False) + "\n")
    return path


def load_existing_decisions(profile_dir: Path):
    p = profile_dir / "decisions.jsonl"
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def diff_profiles(old_decisions: list, new_decisions: list, old_md: str, new_md: str):
    old_by_id = {d["id"]: d for d in old_decisions}
    new_by_id = {d["id"]: d for d in new_decisions}

    added = [d for did, d in new_by_id.items() if did not in old_by_id]
    removed = [d for did, d in old_by_id.items() if did not in new_by_id]
    changed = [
        d for did, d in new_by_id.items()
        if did in old_by_id and (
            old_by_id[did].get("picked") != d.get("picked")
            or old_by_id[did].get("superseded_by") != d.get("superseded_by")
        )
    ]

    old_lines = [l for l in (old_md or "").splitlines() if l.startswith("- ")]
    new_lines = [l for l in (new_md or "").splitlines() if l.startswith("- ")]
    added_prefs = [l for l in new_lines if l not in old_lines]
    removed_prefs = [l for l in old_lines if l not in new_lines]

    return {
        "added_decisions": added,
        "removed_decisions": removed,
        "changed_decisions": changed,
        "added_prefs": added_prefs,
        "removed_prefs": removed_prefs,
        "has_changes": bool(added or removed or changed or added_prefs or removed_prefs),
    }


# ---------------------------------------------------------------------------
# Prompt index: categorize saved prompts and past user prompts by domain
# ---------------------------------------------------------------------------

PROMPT_FILE_SUFFIXES = (".md", ".txt", ".mdc")
SKIP_PROMPT_PREFIXES = ("<system", "<environment", "<command-", "<local-command", "<user_instructions", "<permissions")
FENCE = chr(96) * 3


def _looks_like_prompt(text: str) -> bool:
    s = (text or "").strip()
    if len(s) < 12:
        return False
    low = s.lower()
    if any(low.startswith(p) for p in SKIP_PROMPT_PREFIXES):
        return False
    return True


def _split_markdown_sections(text: str):
    """Split a markdown file into (heading, body) sections on # and ## headings."""
    sections = []
    heading = None
    body = []
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith(FENCE):
            in_fence = not in_fence
        m = re.match(r"^(#{1,2})\s+(.*)$", line) if not in_fence else None
        if m:
            if heading is not None or "".join(body).strip():
                sections.append((heading, "\n".join(body).strip()))
            heading = m.group(2).strip()
            body = []
        else:
            body.append(line)
    if heading is not None or "".join(body).strip():
        sections.append((heading, "\n".join(body).strip()))
    return sections


def collect_prompt_files(root: Path, extra_paths: list):
    """Return [(source_label, path)] for saved prompt files."""
    found = []
    for sub in (".claude/commands", ".cursor/commands", ".codex/prompts"):
        d = root / sub
        if d.is_dir():
            for f in sorted(d.rglob("*")):
                if f.is_file() and f.suffix.lower() in PROMPT_FILE_SUFFIXES:
                    found.append(("saved-command", f))
    for name in ("AGENTS.md", "CLAUDE.md"):
        f = root / name
        if f.is_file():
            found.append(("instructions-section", f))
    for raw in extra_paths or []:
        pth = Path(raw)
        if pth.is_file():
            found.append(("prompt-library", pth))
        elif pth.is_dir():
            for f in sorted(pth.rglob("*")):
                if f.is_file() and f.suffix.lower() in PROMPT_FILE_SUFFIXES:
                    found.append(("prompt-library", f))
    return found


def _claude_user_prompts(path: Path):
    out = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for line_no, raw in enumerate(lines, 1):
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "user" or obj.get("isSidechain"):
            continue
        msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
        text = _extract_claude_text(msg.get("content"))
        if _looks_like_prompt(text):
            out.append((text, iso_date(obj.get("timestamp")), line_no))
    return out


def _codex_user_prompts(path: Path):
    out = []
    if path.name.endswith(".zst"):
        if _stdlib_zstd is None:
            return out
        try:
            lines = _stdlib_zstd.decompress(path.read_bytes()).decode("utf-8", errors="replace").splitlines()
        except Exception:
            return out
    else:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return out
    for line_no, raw in enumerate(lines, 1):
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "response_item":
            continue
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        if payload.get("type") == "message" and payload.get("role") == "user":
            text = _extract_codex_text(payload.get("content"))
            if _looks_like_prompt(text):
                out.append((text, iso_date(obj.get("timestamp")), line_no))
    return out


def _cursor_desktop_user_prompts(db_path: Path):
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        try:
            copy_path = _copy_sqlite_readonly(db_path, Path(tmp))
            conn = sqlite3.connect(f"file:{copy_path}?mode=ro", uri=True)
        except Exception:
            return out
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "cursorDiskKV" not in tables:
                return out
            for rowid, key, val in conn.execute(
                "SELECT rowid, key, value FROM cursorDiskKV WHERE key LIKE 'bubbleId:%' LIMIT 50000"
            ):
                try:
                    obj = json.loads(val.decode("utf-8", errors="replace") if isinstance(val, bytes) else str(val))
                except Exception:
                    continue
                if isinstance(obj, dict) and obj.get("type") == 1 and isinstance(obj.get("text"), str) and _looks_like_prompt(obj["text"]):
                    out.append((obj["text"], iso_date(obj.get("createdAt")), hash_ref(str(db_path) + "#" + key, rowid)))
        except sqlite3.DatabaseError:
            return out
        finally:
            conn.close()
    return out


def _cursor_cli_user_prompts(db_path: Path):
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        try:
            copy_path = _copy_sqlite_readonly(db_path, Path(tmp))
            conn = sqlite3.connect(f"file:{copy_path}?mode=ro", uri=True)
        except Exception:
            return out
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "blobs" not in tables:
                return out
            date = iso_date(db_path.stat().st_mtime)
            for rowid, bid, data in conn.execute("SELECT rowid, id, data FROM blobs ORDER BY rowid ASC LIMIT 10000"):
                msg = _decode_blob_message(data)
                if msg and msg[0] == "user" and _looks_like_prompt(msg[1]):
                    out.append((msg[1], date, hash_ref(str(db_path), rowid)))
        except sqlite3.DatabaseError:
            return out
        finally:
            conn.close()
    return out


def collect_session_prompts(root: Path, overrides: dict):
    discovered, _ = discover_sources(root, overrides)
    out = []
    for p in discovered["claude-code"]:
        for text, date, line_no in _claude_user_prompts(p):
            out.append(("session-claude-code", text, date, hash_ref(str(p), line_no)))
    for p in discovered["codex"] + discovered["codex-zst"]:
        for text, date, line_no in _codex_user_prompts(p):
            out.append(("session-codex", text, date, hash_ref(str(p), line_no)))
    for db in discovered["cursor-desktop"]:
        for text, date, ref in _cursor_desktop_user_prompts(db):
            out.append(("session-cursor-desktop", text, date, ref))
    for db in discovered["cursor-cli"]:
        for text, date, ref in _cursor_cli_user_prompts(db):
            out.append(("session-cursor-cli", text, date, ref))
    return out


def build_prompt_index(root: Path, overrides: dict, extra_paths: list, include_sessions: bool = True):
    domains = load_domains(root)
    entries = []
    dropped = Counter()
    redacted = Counter()

    def add(source, ref, date, title, text):
        full = ((title or "") + "\n" + (text or "")).strip()
        topic = detect_personal_topic(full)
        if topic:
            dropped[topic] += 1
            return
        clean, tags = redact_text(full)
        for tg in tags:
            redacted[tg] += 1
        c = classify_domains(clean, domains)
        pid = "prm-" + hashlib.sha256((source + "|" + ref + "|" + normalize_text(clean)[:400]).encode("utf-8")).hexdigest()[:12]
        clean_title = short_text(redact_text(title)[0], 120) if title else None
        entries.append({
            "id": pid,
            "source": source,
            "ref": ref,
            "date": date,
            "title": clean_title,
            "excerpt": short_text(clean, 400),
            "domain": c["primary"],
            "secondary_domains": c["secondary"],
            "domain_confidence": c["confidence"],
            "redactions": sorted(set(tags)),
        })

    for label, f in collect_prompt_files(root, extra_paths):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        try:
            rel = f.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = f.name
        if label == "instructions-section":
            for i, (heading, body) in enumerate(_split_markdown_sections(text), 1):
                if (heading or body).strip():
                    add(label, hash_ref(rel, i), iso_date(f.stat().st_mtime), heading or rel, body)
        else:
            add(label, hash_ref(rel, 1), iso_date(f.stat().st_mtime), f.stem, text)

    if include_sessions:
        for source, text, date, ref in collect_session_prompts(root, overrides):
            add(source, ref, date, None, text)

    seen = set()
    deduped = []
    for e in entries:
        key = (e["source"], normalize_text(e["excerpt"]))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(e)
    return deduped, dict(dropped), dict(redacted)


def render_prompts_index_md(entries: list, domain_filter: str = None) -> str:
    by_domain = defaultdict(list)
    for e in entries:
        by_domain[e["domain"]].append(e)
    lines = ["# Prompts by domain", "", "Local only. Redacted. Loops can pull your past prompts for one domain.", ""]
    doms = sorted(by_domain, key=lambda k: (-len(by_domain[k]), k))
    extra = []
    if domain_filter:
        doms = [d for d in doms if d.lower() == domain_filter.lower()]
        extra = [
            e for e in entries
            if e["domain"].lower() != domain_filter.lower()
            and domain_filter.lower() in [s.lower() for s in e.get("secondary_domains") or []]
        ]
    if not doms and not extra:
        lines.append("- No prompts indexed for this domain.")
    for dom in doms:
        lines.append(f"## {dom} ({len(by_domain[dom])})")
        lines.append("")
        for e in by_domain[dom]:
            sec = ", ".join(e.get("secondary_domains") or [])
            head = e["title"] + ": " if e.get("title") else ""
            lines.append(f"- [{e['source']}, {e['domain_confidence']}{', also ' + sec if sec else ''}] {head}{short_text(e['excerpt'], 160)}")
        lines.append("")
    if extra:
        lines.append(f"## {domain_filter} as a secondary domain ({len(extra)})")
        lines.append("")
        for e in extra:
            lines.append(f"- [{e['source']}, primary {e['domain']}] {short_text(e['excerpt'], 160)}")
        lines.append("")
    return "\n".join(lines)


def cmd_prompts(root: Path, overrides: dict, extra_paths: list, include_sessions: bool, yes: bool, dry_run: bool, domain_filter: str) -> int:
    profile_dir = root / PROFILE_DIR_REL
    files = collect_prompt_files(root, extra_paths)
    print("Preview of prompt sources that will be read (read-only):")
    print(f"  - saved prompt files and instruction sections: {len(files)} file(s)")
    if include_sessions:
        _, summary = discover_sources(root, overrides)
        print(format_preview(summary))
    else:
        print("  - session history: skipped (--no-sessions)")
    if dry_run:
        print("Dry run. Nothing was read or written.")
        return 0
    if not yes and not ask_yes("Read these prompts and write a local prompts index? (yes/no) "):
        print("Not approved. Nothing was read or written.")
        return 2
    entries, dropped, redacted = build_prompt_index(root, overrides, extra_paths, include_sessions)
    profile_dir.mkdir(parents=True, exist_ok=True)
    with (profile_dir / "prompts-index.jsonl").open("w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    (profile_dir / "prompts-index.md").write_text(render_prompts_index_md(entries), encoding="utf-8")
    ensure_git_exclude(root)
    counts = Counter(e["domain"] for e in entries)
    print(f"Prompts index written: {len(entries)} prompt(s) in {profile_dir.relative_to(root)}")
    for dom, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  - {dom}: {n}")
    print(f"  Dropped personal: {dropped}")
    print(f"  Redacted items: {redacted}")
    if domain_filter:
        print("")
        print(render_prompts_index_md(entries, domain_filter))
    return 0


def cmd_prompts_show(root: Path, domain_filter: str) -> int:
    p = root / PROFILE_DIR_REL / "prompts-index.jsonl"
    if not p.is_file():
        print("No prompts index found. Run prompts first.")
        return 1
    entries = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(render_prompts_index_md(entries, domain_filter))
    return 0


def cmd_domains(root: Path, text: str) -> int:
    domains = load_domains(root)
    if text:
        print(json.dumps(classify_domains(text, domains), indent=2))
        return 0
    for d in domains:
        parent = f" (under {d['parent']})" if d.get("parent") else ""
        tag = " [user]" if d.get("user_added") else ""
        print(f"{d['name']}{parent}{tag}: {d.get('definition', '')}")
    return 0


# ---------------------------------------------------------------------------
# Interactive prompt helper
# ---------------------------------------------------------------------------

def ask_yes(prompt: str) -> bool:
    if not sys.stdin.isatty():
        print("No terminal to ask for approval. Review the preview, then re-run with --yes.")
        return False
    try:
        ans = input(prompt).strip().lower()
    except EOFError:
        return False
    return ans in ("y", "yes")


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

def cmd_preview(root: Path, overrides: dict) -> int:
    _, summary = discover_sources(root, overrides)
    print(format_preview(summary))
    return 0


def cmd_build(root: Path, overrides: dict, yes: bool, dry_run: bool, write_receipt: bool = True) -> int:
    _, summary = discover_sources(root, overrides)
    print(format_preview(summary))
    if dry_run:
        print("Dry run. Nothing was read or written.")
        return 0
    if not yes and not ask_yes("Read these local sessions and build your local decision profile? (yes/no) "):
        print("Not approved. Nothing was read or written.")
        return 2

    candidate = build_candidate(root, overrides)
    profile_dir, excluded_ok, excluded_note, receipt_path = write_candidate(root, candidate, write_receipt=write_receipt)
    pj = candidate["profile_json"]
    print(f"Decision profile written to {profile_dir.relative_to(root)}")
    print(f"  Decisions: {pj['decision_count']} (active: {pj['active_decision_count']})")
    print(f"  By confidence: {pj['counts_by_confidence']}")
    print(f"  By kind: {pj['counts_by_kind']}")
    print(f"  Dropped personal: {pj['dropped_personal']}")
    print(f"  Redacted items: {pj['redacted_counts']}")
    print(f"  Git exclude: {excluded_ok} ({excluded_note})")
    if receipt_path:
        print(f"  Receipt: {receipt_path.relative_to(root)}")
    if candidate["sources_json"]["notes"]:
        print("  Notes:")
        for n in candidate["sources_json"]["notes"]:
            print("    - " + n)
    print("View: profile show | Edit: profile edit | Delete: profile delete")
    return 0


def cmd_refresh(root: Path, overrides: dict, yes: bool, dry_run: bool) -> int:
    """Weekly refresh: build candidate, show diff/preview, write only after explicit yes."""
    profile_dir = root / PROFILE_DIR_REL
    old_decisions = load_existing_decisions(profile_dir)
    old_md_path = profile_dir / "decision-profile.md"
    old_md = old_md_path.read_text(encoding="utf-8", errors="replace") if old_md_path.is_file() else ""

    candidate = build_candidate(root, overrides)
    diff = diff_profiles(old_decisions, candidate["decisions"], old_md, candidate["decision_profile_md"])

    print("Weekly refresh preview (nothing written yet):")
    print(f"  New decisions: {len(diff['added_decisions'])}")
    print(f"  Changed/reversed decisions: {len(diff['changed_decisions'])}")
    print(f"  Removed decisions: {len(diff['removed_decisions'])}")
    if diff["added_decisions"]:
        print("  Sample new decisions:")
        for d in diff["added_decisions"][:5]:
            print(f"    + [{d['kind']}/{d['confidence']}] {d['question']} -> {d['picked']}")
    if diff["added_prefs"]:
        print("  New/updated profile lines:")
        for l in diff["added_prefs"][:5]:
            print("    + " + l)
    if diff["removed_prefs"]:
        print("  Removed profile lines:")
        for l in diff["removed_prefs"][:5]:
            print("    - " + l)

    if not diff["has_changes"]:
        print("Nothing meaningful changed. Staying quiet; nothing written.")
        return 0
    if dry_run:
        print("Dry run. Candidate was not written.")
        return 0
    if not yes and not ask_yes("Write this updated decision profile? (yes/no) "):
        print("Not approved. Existing profile was left untouched.")
        return 2

    write_candidate(root, candidate, write_receipt=True)
    print("Updated decision profile written.")
    return 0


def cmd_show(root: Path) -> int:
    profile_dir = root / PROFILE_DIR_REL
    md = profile_dir / "decision-profile.md"
    if not md.is_file():
        print("No decision profile found. Run build first.")
        return 1
    print(md.read_text(encoding="utf-8"))
    return 0


def cmd_edit(root: Path, decision_id: str, picked: str, kind: str, drop_id: str, pref_kind: str, pref_text: str) -> int:
    profile_dir = root / PROFILE_DIR_REL
    if not profile_dir.is_dir():
        print("No decision profile found. Run build first.")
        return 1
    edits_path = profile_dir / "edits.jsonl"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    record = None
    if drop_id:
        record = {"type": "drop", "decision_id": drop_id, "date": now}
    elif decision_id:
        record = {"type": "override", "decision_id": decision_id, "picked": picked, "kind": kind, "date": now}
    elif pref_kind and pref_text:
        record = {"type": "preference", "kind": pref_kind, "text": pref_text, "date": now}
    else:
        print("Provide --decision-id, --drop-decision, or --set-preference.")
        return 2

    with edits_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    # Reapply edits to existing decisions and regenerate summaries
    existing = load_existing_decisions(profile_dir)
    edits = load_edits(profile_dir)
    updated, custom_prefs = apply_edits(existing, edits)
    tag_decision_domains(updated, load_domains(root), edits)
    summary = summarize_preferences(updated, custom_prefs)
    score_info = score_held_out(updated)

    with (profile_dir / "decisions.jsonl").open("w", encoding="utf-8") as f:
        for d in updated:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (profile_dir / "taste.md").write_text(render_kind_markdown("Visual taste", summary.get("taste", [])), encoding="utf-8")
    (profile_dir / "naming.md").write_text(render_kind_markdown("Naming", summary.get("naming", [])), encoding="utf-8")
    (profile_dir / "build-patterns.md").write_text(render_kind_markdown("Build patterns", summary.get("build", [])), encoding="utf-8")
    (profile_dir / "decision-profile.md").write_text(render_decision_profile_md(summary, updated, score_info), encoding="utf-8")
    print("Edit saved to edits.jsonl and profile summaries updated.")
    return 0



def cmd_retag(root: Path, decision_id: str, domain: str, secondary: str = None) -> int:
    """Record a user domain correction in edits.jsonl and reapply it."""
    profile_dir = root / PROFILE_DIR_REL
    if not profile_dir.is_dir():
        print("No decision profile found. Run build first.")
        return 1
    if not decision_id or not domain:
        print("Provide --decision-id and --domain.")
        return 2
    domains = load_domains(root)
    names = {}
    for d in domains:
        names[d["id"].lower()] = d["name"]
        names[d["name"].lower()] = d["name"]
    canon = names.get(domain.lower())
    if not canon:
        print("Unknown domain: " + domain)
        return 2
    existing = load_existing_decisions(profile_dir)
    if decision_id not in {d.get("id") for d in existing}:
        print("Unknown decision id: " + decision_id)
        return 2
    record = {
        "type": "retag",
        "decision_id": decision_id,
        "domain": canon,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }
    if secondary is not None:
        secs = []
        for part in secondary.split(","):
            part = part.strip()
            if not part:
                continue
            name = names.get(part.lower())
            if not name:
                print("Unknown secondary domain: " + part)
                return 2
            secs.append(name)
        record["secondary_domains"] = secs
    edits_path = profile_dir / "edits.jsonl"
    with edits_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    edits = load_edits(profile_dir)
    updated, custom_prefs = apply_edits(existing, edits)
    tag_decision_domains(updated, domains, edits)
    summary = summarize_preferences(updated, custom_prefs)
    score_info = score_held_out(updated)
    with (profile_dir / "decisions.jsonl").open("w", encoding="utf-8") as f:
        for d in updated:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (profile_dir / "decision-profile.md").write_text(
        render_decision_profile_md(summary, updated, score_info), encoding="utf-8"
    )
    print("Domain correction saved to edits.jsonl. It will be reapplied on rebuild and used as a hint for similar questions.")
    return 0


def cmd_delete(root: Path, yes: bool) -> int:
    profile_dir = root / PROFILE_DIR_REL
    if not profile_dir.exists():
        print("No decision profile found.")
        return 0
    print(f"This will permanently delete {profile_dir.relative_to(root)} and all local profile files.")
    if not yes and not ask_yes("Delete your local decision profile? This cannot be undone. (yes/no) "):
        print("Not approved. Profile was kept.")
        return 2
    shutil.rmtree(profile_dir)
    print("Local decision profile deleted.")
    return 0


def cmd_score(root: Path, min_held_out: int) -> int:
    profile_dir = root / PROFILE_DIR_REL
    decisions = load_existing_decisions(profile_dir)
    if not decisions:
        print("No decisions found. Run build first.")
        return 1
    res = score_held_out(decisions, min_held_out=min_held_out)
    print(json.dumps(res, indent=2))
    if res["status"] == "not_enough_evidence":
        print(f"Result: not enough evidence ({res['held_out_count']} held-out picks; need {res['min_held_out']}).")
        return 0
    if res.get("gain_under_20_pct"):
        print("Note: gain over baseline is under 20%.")
    return 0


def cmd_predict(root: Path, kind: str, product_type: str, options_str: str, recommended: str, domain: str = None) -> int:
    profile_dir = root / PROFILE_DIR_REL
    decisions = load_existing_decisions(profile_dir)
    options = [o.strip() for o in options_str.split("|") if o.strip()]
    if len(options) < 2:
        print("Provide at least 2 options separated by '|'.")
        return 2
    res = predict_from_decisions(decisions, kind, product_type, options, recommended=recommended, domain=domain)
    print(json.dumps(res, indent=2))
    return 0




# ---------------------------------------------------------------------------
# Domain floor skills and cold-start references
# ---------------------------------------------------------------------------

SKILLS_DIR_REL = ".loops-with-receipts/skills"
REFERENCES_NAME = "references.jsonl"
LOCAL_PICKS_NAME = "local-picks.jsonl"
COLD_START_MIN_DECISIONS = 30
STRONG_PICKS_FOR_SKILL = 3
REFERENCE_SOURCES = ("reference", "own-work", "stated")


def skills_dir(root: Path) -> Path:
    return root / SKILLS_DIR_REL


def _active_picks(decisions: list) -> list:
    out = []
    for d in decisions:
        if d.get("superseded_by"):
            continue
        if d.get("source") in REFERENCE_SOURCES:
            continue
        if d.get("picked") in (None, ""):
            continue
        out.append(d)
    return out


def load_references(profile_dir: Path) -> list:
    path = profile_dir / REFERENCES_NAME
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    return rows


def load_local_picks(profile_dir: Path) -> list:
    path = profile_dir / LOCAL_PICKS_NAME
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            pass
    return rows


def merge_local_picks(decisions: list, picks: list) -> list:
    """This-or-that picks are real picks. They are stored apart so a rebuild keeps them."""
    by_id = {d.get("id"): d for d in decisions}
    for p in picks:
        if p.get("id") and p["id"] not in by_id:
            decisions.append(p)
            by_id[p["id"]] = p
    return decisions


def domain_pick_counts(decisions: list) -> dict:
    counts = Counter()
    for d in _active_picks(decisions):
        counts[d.get("domain") or "Other"] += 1
    return dict(counts)


def _domain_score_label(score_info: dict, domain: str) -> tuple:
    """Return (label, detail). Proven only if the domain beats baseline by 10+ points on 30+ held-out picks."""
    by_domain = (score_info or {}).get("by_domain") or {}
    info = by_domain.get(domain) or {}
    held = info.get("held_out_count", 0)
    if info.get("status") == "not_enough_evidence" or held < MIN_HELD_OUT_DEFAULT:
        return "draft, not yet proven", "held-out picks: %s (need %s)" % (held, MIN_HELD_OUT_DEFAULT)
    pred = info.get("predictor_accuracy")
    base = info.get("baseline_accuracy")
    if pred is None or base is None:
        return "draft, not yet proven", "held-out score unavailable"
    gain = (pred - base) * 100
    detail = "held-out %.1f%% vs baseline %.1f%% (%s picks, gain %.1f points)" % (
        pred * 100, base * 100, held, gain
    )
    if gain >= TARGET_GAIN_PP and held >= MIN_HELD_OUT_DEFAULT:
        return "proven", detail
    return "draft, not yet proven", detail


def draft_floor_skill(domain: str, decisions: list, references: list, score_info: dict) -> str:
    picks = [d for d in _active_picks(decisions) if (d.get("domain") or "Other") == domain]
    dates = sorted(str(d.get("date") or "")[:10] for d in picks if d.get("date"))
    refs = [r for r in references if (r.get("domain") or "") == domain]
    ref_counts = Counter(r.get("source") for r in refs)
    label, detail = _domain_score_label(score_info, domain)
    slug = domain.lower().replace(" ", "-")
    name = slug + "-floor"
    date_span = "none"
    if dates:
        date_span = dates[0] if dates[0] == dates[-1] else dates[0] + " to " + dates[-1]
    lines = [
        "---",
        "name: " + name,
        "description: Load when working on " + domain + " choices, to start from this user's recorded picks. Status: " + label + ".",
        "---",
        "",
        "# " + domain + " floor",
        "",
        "Status: " + label + ".",
        "",
        "## In one screen",
        "",
        "- Start from the " + str(len(picks)) + " recorded " + domain + " pick(s).",
        "- Prefer options that match those picks. Say when you depart from them.",
        "",
        "## Avoid",
        "",
        "- Do not treat a single pick as a rule.",
        "- Do not invent preferences that are not in the recorded picks or reference signals.",
        "",
        "## Starting defaults",
        "",
        "- Use the most common recorded pick in this domain as a starting default, not a rigid rule.",
        "- Push past these when the work calls for it, and say what you changed.",
        "",
        "## How to present options",
        "",
        "- Show a small numbered set of genuinely different options.",
        "- Include a recommendation, and say which parts could be combined.",
        "",
        "## Still open",
        "",
        "- Anything with fewer than 3 matching picks stays open.",
        "",
        "## Evidence",
        "",
        "- Recorded picks: " + str(len(picks)) + ".",
        "- Dates: " + date_span + ".",
        "- Reference signals (not counted as picks): reference " + str(ref_counts.get("reference", 0))
        + ", own-work " + str(ref_counts.get("own-work", 0))
        + ", stated " + str(ref_counts.get("stated", 0)) + ".",
        "- Held-out: " + detail + ".",
        "",
    ]
    return "\n".join(lines)


def _run_visibility_cli(cmd: list, repo: Path):
    try:
        return subprocess.run(
            cmd, cwd=str(repo), capture_output=True, text=True, check=False,
            stdin=subprocess.DEVNULL, timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _parse_remote_url(url: str):
    """Return (host, owner/repo) for common HTTPS and SSH git remotes."""
    m = re.match(r"^(?:https?|ssh|git)://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+)$", url, re.IGNORECASE)
    if not m:
        m = re.match(r"^(?:[^@/:]+@)?([^/:]+):(.+)$", url)
    if not m:
        return None, None
    host = m.group(1).lower()
    path = m.group(2).strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if host == "ssh.github.com":
        host = "github.com"
    if host == "www.github.com":
        host = "github.com"
    return host, path


def remote_visibility(url: str, repo: Path) -> str:
    """Check a GitHub or GitLab remote with a signed-in CLI. Return private, internal, public, or unknown."""
    host, path = _parse_remote_url(url)
    parts = path.split("/") if path else []
    if len(parts) < 2 or any(not p or p in (".", "..") for p in parts):
        return "unknown"
    if host == "github.com":
        if len(parts) != 2 or not shutil.which("gh"):
            return "unknown"
        auth = _run_visibility_cli(["gh", "auth", "status", "--hostname", "github.com"], repo)
        if auth is None or auth.returncode != 0:
            return "unknown"
        res = _run_visibility_cli(["gh", "repo", "view", "github.com/" + path, "--json", "visibility"], repo)
    elif host == "gitlab.com":
        if not shutil.which("glab"):
            return "unknown"
        auth = _run_visibility_cli(["glab", "auth", "status", "--hostname", "gitlab.com"], repo)
        if auth is None or auth.returncode != 0:
            return "unknown"
        from urllib.parse import quote
        res = _run_visibility_cli(
            ["glab", "api", "--hostname", "gitlab.com", "projects/" + quote(path, safe="")], repo
        )
    else:
        return "unknown"
    if res is None or res.returncode != 0:
        return "unknown"
    try:
        data = json.loads(res.stdout)
        visibility = str(data.get("visibility") or "").lower()
    except (ValueError, AttributeError):
        return "unknown"
    return visibility if visibility in ("private", "internal", "public") else "unknown"


def _git(repo: Path, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, check=False,
    )


def skill_repo_remotes(repo: Path):
    """Return (remote name, url) pairs for every fetch and push URL, or None if git fails."""
    remotes = _git(repo, "remote")
    if remotes.returncode != 0:
        return None
    out = []
    for name in remotes.stdout.splitlines():
        name = name.strip()
        if not name:
            continue
        for args in (("remote", "get-url", "--all", name), ("remote", "get-url", "--push", "--all", name)):
            res = _git(repo, *args)
            if res.returncode != 0:
                return None
            for url in res.stdout.splitlines():
                url = url.strip()
                if url and (name, url) not in out:
                    out.append((name, url))
    return out


def skill_repo_access(repo: Path, confirm_private=None):
    """Return (allowed, message). A public remote is always refused."""
    repo = Path(repo)
    if isinstance(confirm_private, str):
        confirmations = [confirm_private]
    else:
        confirmations = list(confirm_private or [])
    if not repo.exists() or not repo.is_dir():
        return False, "Refused: the skill repo does not exist. Nothing was saved."
    if not (repo / ".git").exists():
        enclosing = _git(repo, "rev-parse", "--show-toplevel")
        if enclosing.returncode == 0 and Path(enclosing.stdout.strip()).resolve() != repo.resolve():
            return False, "Refused: this folder is inside a git repo. Pass the root of that repo. Nothing was saved."
        if confirmations:
            return False, "Refused: --confirm-private does not match a remote of this folder. Nothing was saved."
        return True, ""
    remotes = skill_repo_remotes(repo)
    if remotes is None:
        return False, "Refused: could not read the skill repo remotes. Nothing was saved."
    urls = list(dict.fromkeys(url for _name, url in remotes))
    if not urls:
        if confirmations:
            return False, "Refused: --confirm-private does not match a remote of this repo. Nothing was saved."
        return True, ""
    states = {url: remote_visibility(url, repo) for url in urls}
    public = [url for url in urls if states[url] == "public"]
    if public:
        return False, "Refused: the skill repo is public (" + ", ".join(_display_remote(u) for u in public) + "). Nothing was saved."
    mismatched = [c for c in confirmations if c not in urls]
    if mismatched:
        return False, (
            "Refused: --confirm-private does not match the skill repo remote. Nothing was saved.\n"
            + "Remote URL(s): " + ", ".join(_display_remote(u) for u in urls)
        )
    unknown = [url for url in urls if states[url] == "unknown" and url not in confirmations]
    if unknown:
        message = (
            "Stopped: could not check whether the skill repo is private. No supported CLI is installed and signed in, "
            "the check failed, or the host is not GitHub or GitLab. Nothing was saved.\n"
            "If you have checked that this repo is private, re-run with:"
        )
        for url in unknown:
            message += "\n  --confirm-private " + shlex.quote(_display_remote(url))
        return False, message
    return True, ""


def _display_remote(url: str) -> str:
    return re.sub(r"^([a-z][a-z0-9+.-]*://)([^/@]+)@", lambda m: m.group(1) + "[credentials]@", url, flags=re.IGNORECASE) if re.match(r"^https?://[^/@]+@", url, re.IGNORECASE) else url


def skill_repo_status(repo: Path) -> str:
    return "private" if skill_repo_access(repo)[0] else "unknown"


def save_skills_on_new_branch(repo: Path, offered: list) -> int:
    """Create a new branch, write the approved skills, and commit only those files. Never push."""
    repo = Path(repo).resolve()
    status = _git(repo, "status", "--porcelain")
    if status.returncode != 0:
        print("Refused: could not read the skill repo status. Nothing was saved.")
        return 3
    if status.stdout.strip():
        print("Refused: the skill repo has uncommitted changes. Commit or set them aside first. Nothing was saved.")
        return 3

    ident = _git(repo, "var", "GIT_COMMITTER_IDENT")
    author = _git(repo, "var", "GIT_AUTHOR_IDENT")
    if ident.returncode != 0 or author.returncode != 0:
        print("Refused: git has no commit author. Set user.name and user.email in the skill repo. Nothing was saved.")
        return 3

    paths = []
    for dom, _text in offered:
        slug = dom.lower().replace(" ", "-") + "-floor"
        rel = slug + "/SKILL.md"
        target = repo / rel
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug)
            or (repo / slug).is_symlink()
            or target.is_symlink()
        ):
            print("Refused: unsafe skill path for " + dom + ". Nothing was saved.")
            return 3
        paths.append(rel)

    base = "taste-skills-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    branch = base
    n = 2
    while _git(repo, "show-ref", "--verify", "--quiet", "refs/heads/" + branch).returncode == 0:
        branch = base + "-" + str(n)
        n += 1

    original_branch = _git(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    original_head = _git(repo, "rev-parse", "--verify", "--quiet", "HEAD")
    previous = {}
    for rel in paths:
        target = repo / rel
        previous[rel] = target.read_bytes() if target.is_file() else None

    created = _git(repo, "switch", "-c", branch)
    if created.returncode != 0:
        print("Refused: could not create a new branch. Nothing was saved. " + created.stderr.strip())
        return 3

    def rollback(reason: str) -> int:
        for rel in paths:
            target = repo / rel
            old = previous[rel]
            if old is None:
                if target.exists():
                    target.unlink()
                _git(repo, "rm", "--cached", "--quiet", "--ignore-unmatch", "--", rel)
                if target.parent.is_dir() and not any(target.parent.iterdir()):
                    target.parent.rmdir()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(old)
                _git(repo, "add", "--", rel)
        if original_branch.returncode == 0 and original_branch.stdout.strip():
            restored = _git(repo, "switch", original_branch.stdout.strip())
        elif original_head.returncode == 0 and original_head.stdout.strip():
            restored = _git(repo, "switch", "--detach", original_head.stdout.strip())
        else:
            restored = None
        if restored is not None and restored.returncode == 0:
            _git(repo, "branch", "-D", branch)
            print("Failed: " + reason + ". Restored the previous branch.")
        else:
            print("Failed: " + reason + ". The new branch " + branch + " was left in place.")
        return 1

    try:
        for (dom, text), rel in zip(offered, paths):
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    except OSError as exc:
        return rollback("could not write skills (" + str(exc) + ")")

    added = _git(repo, "add", "--", *paths)
    if added.returncode != 0:
        return rollback("could not stage skills: " + added.stderr.strip())
    unchanged = _git(repo, "diff", "--cached", "--quiet", "--", *paths)
    if unchanged.returncode == 0 and all(previous[rel] is not None for rel in paths):
        # Nothing to commit: return to the original branch rather than leave an empty branch.
        return rollback("the skills are identical to the saved versions, so no commit was made")
    committed = _git(
        repo, "commit", "--only", "-m",
        "Add or update taste skills: " + ", ".join(rel.split("/")[0] for rel in paths),
        "--", *paths,
    )
    if committed.returncode != 0:
        return rollback("could not commit skills: " + (committed.stderr.strip() or committed.stdout.strip()))

    commit = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    for rel in paths:
        print("Saved " + str(repo / rel))
    print("Committed " + commit + " on new branch " + branch + ". Nothing was pushed.")
    shown = _git(repo, "show", "--stat", "--oneline", "HEAD")
    if shown.returncode == 0:
        print(shown.stdout.rstrip())
    remotes = skill_repo_remotes(repo) or []
    names = list(dict.fromkeys(remote for remote, _url in remotes))
    if names:
        remote = "origin" if "origin" in names else names[0]
        print("To push yourself:")
        print("  git -C " + shlex.quote(str(repo)) + " push -u " + shlex.quote(remote) + " " + shlex.quote(branch))
    else:
        print("This repo has no remote, so there is no push command.")
    return 0



def cmd_skills_draft(root: Path, domain: str, skill_repo: str, yes: bool, confirm_private=None) -> int:
    profile_dir = root / PROFILE_DIR_REL
    decisions = load_existing_decisions(profile_dir)
    if not decisions and not load_references(profile_dir):
        print("No decision profile found. Run build first, or add cold-start references.")
        return 1
    references = load_references(profile_dir)
    counts = domain_pick_counts(decisions)
    score_info = score_held_out(decisions) if decisions else {}
    domains = [domain] if domain else sorted(counts, key=lambda k: (-counts[k], k))
    offered = []
    for dom in domains:
        n = counts.get(dom, 0)
        ref_n = sum(1 for r in references if r.get("domain") == dom)
        if n < STRONG_PICKS_FOR_SKILL and ref_n < STRONG_PICKS_FOR_SKILL:
            print(dom + ": fewer than 3 strong picks (" + str(n) + "). No skill offered.")
            continue
        text = draft_floor_skill(dom, decisions, references, score_info)
        label, detail = _domain_score_label(score_info, dom)
        print("Draft skill for " + dom + " (" + label + "; " + detail + "):")
        print(text)
        offered.append((dom, text))
    if not offered:
        print("No domain has at least 3 strong picks.")
        return 0
    if not yes:
        print("Preview only. Nothing was saved. Re-run with --yes to save.")
        return 0

    if confirm_private and not skill_repo:
        print("Refused: --confirm-private requires --skill-repo. Nothing was saved.")
        return 3
    if skill_repo:
        dest_root = Path(skill_repo).expanduser()
        allowed, message = skill_repo_access(dest_root, confirm_private)
        if not allowed:
            print(message)
            return 3
    else:
        dest_root = skills_dir(root)
        dest_root.mkdir(parents=True, exist_ok=True)
        print("No skill repo given. Saving to the local skills folder.")

    if skill_repo and (dest_root / ".git").exists():
        rc = save_skills_on_new_branch(dest_root, offered)
        if rc != 0:
            return rc
    else:
        for dom, text in offered:
            slug = dom.lower().replace(" ", "-") + "-floor"
            folder = dest_root / slug
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "SKILL.md").write_text(text, encoding="utf-8")
            print("Saved " + str(folder / "SKILL.md"))
    print("Link commands (not run):")
    for dom, _text in offered:
        slug = dom.lower().replace(" ", "-") + "-floor"
        src = dest_root / slug
        print("  Claude Code: ln -s " + str(src) + " ~/.claude/skills/" + slug)
        print("  Cursor: check Cursor docs for the skills folder, then link " + str(src))
        print("  Codex: check Codex docs for the skills folder, then link " + str(src))
    return 0


def cmd_cold_start(root: Path) -> int:
    profile_dir = root / PROFILE_DIR_REL
    decisions = load_existing_decisions(profile_dir)
    n = len(_active_picks(decisions))
    counts = domain_pick_counts(decisions)
    thin = [d for d, c in sorted(counts.items()) if c < STRONG_PICKS_FOR_SKILL]
    print("Recorded decisions: " + str(n))
    if n < COLD_START_MIN_DECISIONS:
        print("Fewer than about 30 decisions. Ask for reference material.")
    elif thin:
        print("Some domains are thin. Ask for reference material for those domains.")
    else:
        print("History is enough to draft from recorded picks. References are optional.")
    if thin:
        print("Thin domains: " + ", ".join(thin))
    print("Ask for:")
    print("- a tasteboard or mood board")
    print("- links or screenshots of work they like")
    print("- their own work they are proud of, such as repos, sites, app screens, or writing")
    print("- names or products they admire")
    print("- short this-or-that picks")
    print("Reference signals stay separate from real picks and never count toward held-out accuracy.")
    print("Reading a URL is opt-in and shown in a preview first. Images are described locally. Nothing is uploaded.")
    return 0


def cmd_reference_add(root: Path, source: str, domain: str, text: str, url: str, yes: bool) -> int:
    if source not in REFERENCE_SOURCES:
        print("Source must be reference, own-work, or stated.")
        return 2
    if not text and not url:
        print("Provide --text or --url.")
        return 2
    if url:
        print("URL preview (not fetched): " + url)
        if not yes:
            print("Reading a URL is opt-in. Nothing was read or saved. Re-run with --yes to record this URL as a reference.")
            return 0
        print("URL recorded as a reference note. The page was not fetched and nothing was uploaded.")
    profile_dir = root / PROFILE_DIR_REL
    profile_dir.mkdir(parents=True, exist_ok=True)
    domains = load_domains(root)
    names = {}
    for d in domains:
        names[d["id"].lower()] = d["name"]
        names[d["name"].lower()] = d["name"]
    canon = names.get((domain or "").lower(), domain or "Other")
    clean, _tags = redact_text(text or "")
    record = {
        "source": source,
        "domain": canon,
        "text": clean,
        "url": url or None,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "counts_toward_score": False,
    }
    with (profile_dir / REFERENCES_NAME).open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print("Reference signal saved separately from real picks.")
    return 0


def cmd_this_or_that(root: Path, question: str, option_a: str, option_b: str, pick: str, domain: str) -> int:
    if not question or not option_a or not option_b or pick not in ("a", "b", "A", "B"):
        print("Provide --question, --option-a, --option-b, and --pick a|b.")
        return 2
    profile_dir = root / PROFILE_DIR_REL
    profile_dir.mkdir(parents=True, exist_ok=True)
    chosen = option_a if pick.lower() == "a" else option_b
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    did = "tot-" + hashlib.sha256((question + "|" + option_a + "|" + option_b + "|" + chosen + "|" + now).encode()).hexdigest()[:12]
    record = {
        "id": did,
        "date": now,
        "source": "this-or-that",
        "kind": "other",
        "product_type": "general",
        "question": question,
        "options": [option_a, option_b],
        "recommended": None,
        "picked": chosen,
        "pick_text": None,
        "confidence": "high",
        "superseded_by": None,
    }
    if domain:
        record["row_type"] = None
    with (profile_dir / LOCAL_PICKS_NAME).open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    existing = load_existing_decisions(profile_dir)
    merged = merge_local_picks(list(existing), [record])
    edits = load_edits(profile_dir)
    merged, custom_prefs = apply_edits(merged, edits)
    tag_decision_domains(merged, load_domains(root), edits)
    if domain:
        names = domain_names(root)
        canon = names.get(domain.lower())
        if canon:
            for d in merged:
                if d.get("id") == did:
                    d["domain"] = canon
    with (profile_dir / "decisions.jsonl").open("w", encoding="utf-8") as f:
        for d in merged:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    print("This-or-that pick saved as a real decision: " + did)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Local decision profile for Loops with Receipts.")
    parser.add_argument(
        "command",
        choices=["preview", "build", "refresh", "show", "edit", "retag", "delete", "score", "predict", "prompts", "prompts-show", "domains", "skills-draft", "cold-start", "reference-add", "this-or-that"],
    )
    parser.add_argument("--project", default=".")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--claude-dir", default=None)
    parser.add_argument("--codex-dir", default=None)
    parser.add_argument("--cursor-db", default=None)
    parser.add_argument("--cursor-cli-dir", default=None)
    parser.add_argument("--no-receipts", action="store_true")
    parser.add_argument("--min-held-out", type=int, default=MIN_HELD_OUT_DEFAULT)
    # edit options
    parser.add_argument("--decision-id", default=None)
    parser.add_argument("--picked", default=None)
    parser.add_argument("--kind", default=None)
    parser.add_argument("--drop-decision", default=None)
    parser.add_argument("--set-preference", nargs=2, metavar=("KIND", "TEXT"), default=None)
    # predict options
    parser.add_argument("--product-type", default="general")
    parser.add_argument("--options", default="")
    parser.add_argument("--recommended", default=None)
    parser.add_argument("--domain", default=None, help="Domain for predict, prompts-show, prompts output, or retag.")
    parser.add_argument("--secondary", default=None, help="Comma-separated secondary domains for retag.")
    parser.add_argument("--prompts-path", action="append", default=[], help="Prompt library file or folder to index (repeatable).")
    parser.add_argument("--no-sessions", action="store_true", help="Index saved prompt files only, not session history.")
    parser.add_argument("--text", default=None, help="Classify this text by domain (domains command).")
    parser.add_argument("--skill-repo", default=None, help="Private skill repo or local folder for saved floor skills.")
    parser.add_argument("--confirm-private", action="append", default=None, metavar="REMOTE_URL", help="Confirm a remote is private when visibility cannot be checked. Must exactly match the remote URL.")
    parser.add_argument("--source", default=None, help="Reference source: reference, own-work, or stated.")
    parser.add_argument("--url", default=None, help="Optional reference URL. Shown in a preview and not fetched.")
    parser.add_argument("--question", default=None)
    parser.add_argument("--option-a", default=None)
    parser.add_argument("--option-b", default=None)
    parser.add_argument("--pick", default=None, help="This-or-that pick: a or b.")

    args = parser.parse_args(argv)
    root = Path(args.project).resolve()
    overrides = {
        "claude_dir": args.claude_dir,
        "codex_dir": args.codex_dir,
        "cursor_db": args.cursor_db,
        "cursor_cli_dir": args.cursor_cli_dir,
        "no_receipts": args.no_receipts,
    }

    if args.command == "preview":
        return cmd_preview(root, overrides)
    if args.command == "build":
        return cmd_build(root, overrides, args.yes, args.dry_run)
    if args.command == "refresh":
        return cmd_refresh(root, overrides, args.yes, args.dry_run)
    if args.command == "show":
        return cmd_show(root)
    if args.command == "edit":
        pk = args.set_preference[0] if args.set_preference else None
        pt = args.set_preference[1] if args.set_preference else None
        return cmd_edit(root, args.decision_id, args.picked, args.kind, args.drop_decision, pk, pt)
    if args.command == "retag":
        return cmd_retag(root, args.decision_id, args.domain, args.secondary)
    if args.command == "delete":
        return cmd_delete(root, args.yes)
    if args.command == "score":
        return cmd_score(root, args.min_held_out)
    if args.command == "prompts":
        return cmd_prompts(root, overrides, args.prompts_path, not args.no_sessions, args.yes, args.dry_run, args.domain)
    if args.command == "prompts-show":
        return cmd_prompts_show(root, args.domain)
    if args.command == "domains":
        return cmd_domains(root, args.text)
    if args.command == "skills-draft":
        return cmd_skills_draft(root, args.domain, args.skill_repo, args.yes, args.confirm_private)
    if args.command == "cold-start":
        return cmd_cold_start(root)
    if args.command == "reference-add":
        return cmd_reference_add(root, args.source, args.domain, args.text, args.url, args.yes)
    if args.command == "this-or-that":
        return cmd_this_or_that(root, args.question, args.option_a, args.option_b, args.pick, args.domain)
    if args.command == "predict":
        return cmd_predict(root, args.kind or "other", args.product_type, args.options, args.recommended, domain=args.domain)
    return 1


if __name__ == "__main__":
    sys.exit(main())
