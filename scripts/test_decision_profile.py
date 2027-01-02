#!/usr/bin/env python3
"""Unit tests for the local decision profile using synthetic fixtures only.

No real user session data is used or stored here.
Uses only the Python standard library.

Usage: python3 scripts/test_decision_profile.py
"""
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import decision_profile as dp  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ((" (" + str(detail) + ")") if detail and not ok else ""))
    if not ok:
        failures.append(name)


def run_py(script, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *map(str, args)],
        capture_output=True,
        text=True,
    )


def make_claude_fixture(folder: Path):
    f = folder / "session-1.jsonl"
    lines = [
        # 1. AskUserQuestion tool card with (Recommended) overridden by user
        {
            "type": "assistant",
            "version": "2.1.350",
            "timestamp": "2026-12-10T10:00:00Z",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "AskUserQuestion",
                        "input": {
                            "questions": [
                                {
                                    "question": "Which visual style should we use for the landing page?",
                                    "options": [
                                        {"label": "Heavy gradient (Recommended)", "description": "Default vibrant look"},
                                        {"label": "Swiss minimal", "description": "Clean grid, high contrast"},
                                        {"label": "Terminal retro", "description": "Monospace dark"},
                                    ],
                                }
                            ]
                        },
                    }
                ]
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-10T10:01:00Z",
            "toolUseResult": {
                "answers": {
                    "Which visual style should we use for the landing page?": "Swiss minimal"
                }
            },
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "toolu_1",
                        "content": "User has answered your questions.",
                    }
                ]
            },
        },
        # 2. AskUserQuestion with "Other" free-text answer + secret & email to redact
        {
            "type": "assistant",
            "timestamp": "2026-12-11T10:00:00Z",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_2",
                        "name": "AskUserQuestion",
                        "input": {
                            "questions": [
                                {
                                    "question": "Which product name should we pick for the CLI kit? Contact test@example.com",
                                    "options": [
                                        {"label": "LoopBox", "description": "Short name"},
                                        {"label": "ProofKit", "description": "Focus on proof"},
                                    ],
                                }
                            ]
                        },
                    }
                ]
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-11T10:01:00Z",
            "toolUseResult": {
                "answers": {
                    "Which product name should we pick for the CLI kit? Contact test@example.com": "ReceiptLoop with key sk-proj-1234567890abcdefghij and phone 555-123-4567"
                }
            },
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": "toolu_2", "content": "answered"}
                ]
            },
        },
        # 3. Personal-topic decision (family) -> must be dropped completely
        {
            "type": "assistant",
            "timestamp": "2026-12-12T10:00:00Z",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_3",
                        "name": "AskUserQuestion",
                        "input": {
                            "questions": [
                                {
                                    "question": "Which pediatrician should we book for my daughter?",
                                    "options": [
                                        {"label": "Clinic A", "description": "Near home"},
                                        {"label": "Clinic B", "description": "Downtown"},
                                    ],
                                }
                            ]
                        },
                    }
                ]
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-12T10:01:00Z",
            "toolUseResult": {
                "answers": {"Which pediatrician should we book for my daughter?": "Clinic A"}
            },
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "toolu_3", "content": "answered"}]
            },
        },
        # 4. Numbered list + short user reply
        {
            "type": "assistant",
            "timestamp": "2026-12-13T10:00:00Z",
            "message": {
                "content": "Which database stack for the web app?\n1. Supabase Postgres (Recommended)\n2. Local SQLite\n3. Flat JSON"
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-13T10:01:00Z",
            "message": {"content": "2"},
        },
        # 5. Reversal on the same visual style question on a later date
        {
            "type": "assistant",
            "timestamp": "2026-12-20T10:00:00Z",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_4",
                        "name": "AskUserQuestion",
                        "input": {
                            "questions": [
                                {
                                    "question": "Which visual style should we use for the landing page?",
                                    "options": [
                                        {"label": "Heavy gradient (Recommended)", "description": "Default vibrant look"},
                                        {"label": "Swiss minimal", "description": "Clean grid, high contrast"},
                                        {"label": "Terminal retro", "description": "Monospace dark"},
                                    ],
                                }
                            ]
                        },
                    }
                ]
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-20T10:01:00Z",
            "toolUseResult": {
                "answers": {
                    "Which visual style should we use for the landing page?": "Terminal retro"
                }
            },
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "toolu_4", "content": "answered"}]
            },
        },
        # 6. Unknown event type -> skipped and counted
        {"type": "mystery-event-v99", "timestamp": "2026-12-21T10:00:00Z"},
    ]
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n{not valid json\n", encoding="utf-8")
    return f


def make_codex_fixtures(folder: Path):
    sdir = folder / "sessions" / "2026" / "12" / "15"
    sdir.mkdir(parents=True, exist_ok=True)
    f = sdir / "rollout-2026-12-15T10-00-00-abc.jsonl"
    lines = [
        {"type": "session_meta", "timestamp": "2026-12-15T10:00:00Z", "payload": {"id": "abc", "cli_version": "0.148.0", "cwd": "/tmp/demo"}},
        # Sync request_user_input answered
        {
            "type": "response_item",
            "timestamp": "2026-12-15T10:01:00Z",
            "payload": {
                "type": "function_call",
                "call_id": "call_1",
                "name": "request_user_input",
                "arguments": json.dumps({
                    "questions": [{
                        "id": "q1",
                        "question": "Which build tooling for the Python CLI kit?",
                        "options": [
                            {"label": "Poetry + deps (Recommended)", "description": "Managed env"},
                            {"label": "Python stdlib only", "description": "Zero deps"},
                        ],
                    }]
                }),
            },
        },
        {
            "type": "response_item",
            "timestamp": "2026-12-15T10:01:30Z",
            "payload": {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": json.dumps({"answers": {"q1": {"answers": ["Python stdlib only"]}}}),
            },
        },
        # Async question with NO user reply -> must NOT count
        {
            "type": "response_item",
            "timestamp": "2026-12-15T10:02:00Z",
            "payload": {
                "type": "function_call",
                "call_id": "call_async_1",
                "name": "request_user_input_async",
                "arguments": json.dumps({
                    "questions": [{
                        "id": "qa1",
                        "question": "Auto-resolved async question?",
                        "options": [{"label": "Opt A"}, {"label": "Opt B"}],
                    }]
                }),
            },
        },
        {
            "type": "response_item",
            "timestamp": "2026-12-15T10:02:01Z",
            "payload": {"type": "function_call_output", "call_id": "call_async_1", "output": json.dumps({"accepted": True})},
        },
        # Duplicate of sync question (resumed session) -> should dedupe
        {
            "type": "response_item",
            "timestamp": "2026-12-15T10:05:00Z",
            "payload": {
                "type": "function_call",
                "call_id": "call_2",
                "name": "request_user_input",
                "arguments": json.dumps({
                    "questions": [{
                        "id": "q1",
                        "question": "Which build tooling for the Python CLI kit?",
                        "options": [
                            {"label": "Poetry + deps (Recommended)", "description": "Managed env"},
                            {"label": "Python stdlib only", "description": "Zero deps"},
                        ],
                    }]
                }),
            },
        },
        {
            "type": "response_item",
            "timestamp": "2026-12-15T10:05:10Z",
            "payload": {
                "type": "function_call_output",
                "call_id": "call_2",
                "output": json.dumps({"answers": {"q1": {"answers": ["Python stdlib only"]}}}),
            },
        },
    ]
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    # Compressed .jsonl.zst placeholder (skipped cleanly when no stdlib zstd)
    zst = sdir / "rollout-2026-12-01T00-00-00-old.jsonl.zst"
    zst.write_bytes(b"\x28\xb5\x2f\xfdnot-real-zst")
    return f, zst


def make_cursor_desktop_fixture(db_path: Path):
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value TEXT)")
    comp = {
        "_v": 13,
        "composerId": "comp-1",
        "createdAt": "2026-12-16T09:00:00Z",
        "fullConversationHeadersOnly": [
            {"bubbleId": "b1", "type": 2},
            {"bubbleId": "b2", "type": 1},
        ],
    }
    b1 = {"_v": 3, "type": 2, "text": "Which iOS app icon direction?\nA. Flat brand mark\nB. 3D glass icon (Recommended)", "createdAt": "2026-12-16T09:00:01Z"}
    b2 = {"_v": 3, "type": 1, "text": "A", "createdAt": "2026-12-16T09:00:30Z"}
    conn.execute("INSERT INTO cursorDiskKV VALUES (?, ?)", ("composerData:comp-1", json.dumps(comp)))
    conn.execute("INSERT INTO cursorDiskKV VALUES (?, ?)", ("bubbleId:comp-1:b1", json.dumps(b1)))
    conn.execute("INSERT INTO cursorDiskKV VALUES (?, ?)", ("bubbleId:comp-1:b2", json.dumps(b2)))
    conn.commit()
    conn.close()


def make_cursor_cli_fixture(cli_dir: Path):
    sdir = cli_dir / "deadbeef" / "agent-1"
    sdir.mkdir(parents=True, exist_ok=True)
    db_path = sdir / "store.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("CREATE TABLE blobs (id TEXT PRIMARY KEY, data BLOB)")

    m1 = json.dumps({"role": "assistant", "content": "Pick a naming style for the macOS app:\n1. Two-word compound\n2. Single plain word (Recommended)"}).encode("utf-8")
    m2 = json.dumps({"role": "user", "content": "Single plain word"}).encode("utf-8")
    h1 = hashlib.sha256(m1).hexdigest()
    h2 = hashlib.sha256(m2).hexdigest()
    # Protobuf-framed root node: 0x0a 0x20 <32-byte sha256> for each child
    root_blob = b"\x0a\x20" + bytes.fromhex(h1) + b"\x0a\x20" + bytes.fromhex(h2)
    hroot = hashlib.sha256(root_blob).hexdigest()

    meta_json = json.dumps({"agentId": "agent-1", "latestRootBlobId": hroot, "createdAt": "2026-12-17T12:00:00Z"})
    conn.execute("INSERT INTO meta VALUES (?, ?)", ("0", meta_json.encode("utf-8").hex()))
    conn.execute("INSERT INTO blobs VALUES (?, ?)", (h1, m1))
    conn.execute("INSERT INTO blobs VALUES (?, ?)", (h2, m2))
    conn.execute("INSERT INTO blobs VALUES (?, ?)", (hroot, root_blob))
    conn.commit()
    conn.close()
    return db_path


def make_bad_sqlite(db_path: Path):
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE unrelated_table (x INTEGER)")
    conn.execute("INSERT INTO unrelated_table VALUES (42)")
    conn.commit()
    conn.close()


def test_readers_redaction_dedupe_reversals(tmp: Path):
    proj = tmp / "proj1"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)

    claude_dir = tmp / "claude"
    claude_dir.mkdir()
    make_claude_fixture(claude_dir)

    codex_dir = tmp / "codex"
    codex_dir.mkdir()
    make_codex_fixtures(codex_dir)

    cursor_db = tmp / "state.vscdb"
    make_cursor_desktop_fixture(cursor_db)

    cursor_cli_dir = tmp / "cursor_cli"
    cursor_cli_dir.mkdir()
    make_cursor_cli_fixture(cursor_cli_dir)

    # Preview must not create profile directory
    p = run_py(
        "decision_profile.py", "preview",
        "--project", proj,
        "--claude-dir", claude_dir,
        "--codex-dir", codex_dir,
        "--cursor-db", cursor_db,
        "--cursor-cli-dir", cursor_cli_dir,
        "--no-receipts",
    )
    check("preview exits 0", p.returncode == 0, p.stderr)
    check("preview lists all sources", all(k in p.stdout for k in ("claude-code", "codex", "cursor-desktop", "cursor-cli")), p.stdout)
    check("preview writes nothing", not (proj / ".loops-with-receipts").exists())

    # Build with --yes
    p = run_py(
        "decision_profile.py", "build", "--yes",
        "--project", proj,
        "--claude-dir", claude_dir,
        "--codex-dir", codex_dir,
        "--cursor-db", cursor_db,
        "--cursor-cli-dir", cursor_cli_dir,
        "--no-receipts",
    )
    check("build exits 0", p.returncode == 0, p.stdout + p.stderr)

    pdir = proj / ".loops-with-receipts" / "profile"
    for fname in ("sources.json", "decisions.jsonl", "taste.md", "naming.md", "build-patterns.md", "decision-profile.md", "profile.json", "edits.jsonl"):
        check(f"profile file exists: {fname}", (pdir / fname).is_file())

    decs = [json.loads(l) for l in (pdir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    sources_seen = {d["source"] for d in decs}
    check("all 4 source adapters produced decisions", sources_seen == {"claude-code", "codex", "cursor-desktop", "cursor-cli"}, sources_seen)

    # Redaction check: no raw secret, email, phone, or personal topic anywhere in profile files
    all_profile_text = "\n".join(f.read_text(encoding="utf-8") for f in pdir.iterdir() if f.is_file())
    check("secret redacted from profile", "sk-proj-1234567890" not in all_profile_text and "[REDACTED_SECRET]" in all_profile_text)
    check("email redacted from profile", "test@example.com" not in all_profile_text and "[REDACTED_EMAIL]" in all_profile_text)
    check("phone redacted from profile", "555-123-4567" not in all_profile_text and "[REDACTED_PHONE]" in all_profile_text)
    check("personal family decision dropped completely", "pediatrician" not in all_profile_text and "daughter" not in all_profile_text)

    pj = json.loads((pdir / "profile.json").read_text(encoding="utf-8"))
    check("dropped_personal family count == 1", pj["dropped_personal"].get("family") == 1, pj["dropped_personal"])

    # Codex async unanswered question must NOT be present
    check("codex async question ignored", not any("Auto-resolved async" in d["question"] for d in decs))

    # Codex duplicate deduped to 1
    codex_build = [d for d in decs if d["source"] == "codex" and "Python CLI kit" in d["question"]]
    check("codex duplicate deduped to 1", len(codex_build) == 1, len(codex_build))

    # Reversal marked superseded_by
    style_decs = [d for d in decs if "visual style" in d["question"].lower()]
    check("reversal kept both decisions and marked earlier superseded_by",
          len(style_decs) == 2 and any(d["superseded_by"] is not None for d in style_decs),
          style_decs)

    # Codex .zst note recorded
    sj = json.loads((pdir / "sources.json").read_text(encoding="utf-8"))
    check("codex .zst skipped with clear note", any(".zst" in n for n in sj.get("notes", [])), sj.get("notes"))

    # Git exclude verified via git check-ignore
    gi = subprocess.run(["git", "-C", str(proj), "check-ignore", "-q", ".loops-with-receipts/profile/profile.json"])
    check("profile excluded via .git/info/exclude", gi.returncode == 0)

    # Fail-soft on unrecognized Cursor DB
    bad_db = tmp / "bad.vscdb"
    make_bad_sqlite(bad_db)
    decs_bad, sk_bad, _, notes_bad = dp.read_cursor_desktop_db(bad_db)
    check("cursor desktop fails soft on unrecognized schema", decs_bad == [] and sk_bad >= 1 and len(notes_bad) >= 1, notes_bad)
    decs_bad_cli, sk_bad_cli, _, notes_bad_cli = dp.read_cursor_cli_db(bad_db)
    check("cursor cli fails soft on unrecognized schema", decs_bad_cli == [] and sk_bad_cli >= 1 and len(notes_bad_cli) >= 1, notes_bad_cli)

    # User edits survive rebuild
    p_edit = run_py("decision_profile.py", "edit", "--project", proj, "--set-preference", "taste", "Crisp Swiss grid")
    check("profile edit exits 0", p_edit.returncode == 0, p_edit.stderr)
    check("user edit appears in taste.md", "Crisp Swiss grid" in (pdir / "taste.md").read_text(encoding="utf-8"))
    p_rebuild = run_py(
        "decision_profile.py", "build", "--yes",
        "--project", proj,
        "--claude-dir", claude_dir,
        "--codex-dir", codex_dir,
        "--cursor-db", cursor_db,
        "--cursor-cli-dir", cursor_cli_dir,
        "--no-receipts",
    )
    check("user edit survives rebuild", p_rebuild.returncode == 0 and "Crisp Swiss grid" in (pdir / "taste.md").read_text(encoding="utf-8"))

    # Predict output has required label and never_auto_approve
    p_pred = run_py(
        "decision_profile.py", "predict",
        "--project", proj,
        "--kind", "build",
        "--options", "Poetry + deps|Python stdlib only",
        "--recommended", "Poetry + deps",
    )
    pred_obj = json.loads(p_pred.stdout)
    check("predict labels 'Predicted from your past picks'", pred_obj.get("label") == "Predicted from your past picks")
    check("predict sets never_auto_approve True", pred_obj.get("never_auto_approve") is True)
    check("predict picks user preference over recommended", pred_obj.get("predicted_pick") == "Python stdlib only", pred_obj)


def test_weekly_refresh_preview_then_write(tmp: Path):
    proj = tmp / "proj_refresh"
    proj.mkdir()
    cdir = tmp / "claude_ref"
    cdir.mkdir()
    f = make_claude_fixture(cdir)

    # Initial build
    p = run_py("decision_profile.py", "build", "--yes", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    check("refresh setup build ok", p.returncode == 0)

    # Refresh with no changes -> stays quiet
    p_quiet = run_py("decision_profile.py", "refresh", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    check("refresh with no changes stays quiet", p_quiet.returncode == 0 and "Staying quiet" in p_quiet.stdout, p_quiet.stdout)

    # Append a new decision to the session
    new_turn = [
        {"type": "assistant", "timestamp": "2026-12-28T10:00:00Z", "message": {"content": "Pick a new CLI tagline?\n1. Fast builds (Recommended)\n2. Done, with proof."}},
        {"type": "user", "timestamp": "2026-12-28T10:01:00Z", "message": {"content": "2"}},
    ]
    with f.open("a", encoding="utf-8") as fh:
        for obj in new_turn:
            fh.write(json.dumps(obj) + "\n")

    pdir = proj / ".loops-with-receipts" / "profile"
    before_text = (pdir / "decisions.jsonl").read_text(encoding="utf-8")

    # Refresh WITHOUT --yes (non-tty) must preview and NOT write silently
    p_prev = run_py("decision_profile.py", "refresh", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    after_prev = (pdir / "decisions.jsonl").read_text(encoding="utf-8")
    check("refresh without yes refuses silent write", p_prev.returncode == 2 and before_text == after_prev, p_prev.stdout)
    check("refresh preview shows new decisions count", "New decisions: 1" in p_prev.stdout, p_prev.stdout)

    # Refresh WITH --yes writes updated profile
    p_yes = run_py("decision_profile.py", "refresh", "--yes", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    after_yes = (pdir / "decisions.jsonl").read_text(encoding="utf-8")
    check("refresh with yes writes new decision", p_yes.returncode == 0 and "Done, with proof." in after_yes, p_yes.stdout)


def test_held_out_scoring(tmp: Path):
    # Fewer than 30 held-out picks -> not_enough_evidence
    small = []
    for i in range(20):
        small.append({
            "id": f"dec-s-{i:03d}",
            "date": f"2026-11-{(i % 28) + 1:02d}",
            "kind": "taste",
            "product_type": "web-app",
            "options": ["Heavy gradient", "Swiss minimal"],
            "recommended": "Heavy gradient",
            "picked": "Swiss minimal",
            "confidence": "high",
            "superseded_by": None,
        })
    res_small = dp.score_held_out(small, min_held_out=30)
    check("score <30 held-out returns not_enough_evidence", res_small["status"] == "not_enough_evidence", res_small)

    # 160 decisions -> 32 held-out (>=30), user consistently overrides recommended
    large = []
    for i in range(160):
        month = "10" if i < 60 else ("11" if i < 120 else "12")
        day = (i % 28) + 1
        kind = "taste" if i % 2 == 0 else "build"
        if kind == "taste":
            opts = ["Heavy gradient", "Swiss minimal"]
            rec = "Heavy gradient"
            picked = "Swiss minimal" if i % 10 != 0 else "Heavy gradient"
        else:
            opts = ["Heavy framework", "Python stdlib"]
            rec = "Heavy framework"
            picked = "Python stdlib" if i % 10 != 0 else "Heavy framework"
        large.append({
            "id": f"dec-l-{i:03d}",
            "date": f"2026-{month}-{day:02d}",
            "kind": kind,
            "product_type": "cli-kit",
            "options": opts,
            "recommended": rec,
            "picked": picked,
            "confidence": "high",
            "superseded_by": None,
        })
    res_large = dp.score_held_out(large, min_held_out=30)
    check("score >=30 held-out passes target (>=10 pp over baseline)",
          res_large["status"] == "passed" and res_large["held_out_count"] >= 30 and res_large["gap_pp"] >= 10.0,
          res_large)


def test_integrate_and_revert_keeps_profile(tmp: Path):
    proj = tmp / "proj_revert"
    proj.mkdir()
    (proj / "CLAUDE.md").write_text("# My Project\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(proj)], check=True)

    # 1. Integrate (loop mode on; learn step is opt-in so profile not created yet)
    p_int = run_py("loops_mode.py", "integrate", "--yes", "--project", proj)
    check("integrate --yes exits 0", p_int.returncode == 0, p_int.stdout + p_int.stderr)
    check("learn step is off by default on integrate --yes", not (proj / ".loops-with-receipts" / "profile").exists())

    # 2. Build a profile manually
    cdir = tmp / "claude_rev"
    cdir.mkdir()
    make_claude_fixture(cdir)
    p_bld = run_py("decision_profile.py", "build", "--yes", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    check("profile build inside installed project exits 0", p_bld.returncode == 0, p_bld.stdout + p_bld.stderr)
    check("profile exists before revert", (proj / ".loops-with-receipts" / "profile" / "profile.json").is_file())

    # 3. Revert without --delete-profile -> byte-identical restore AND profile is KEPT
    p_rev = run_py("loops_mode.py", "revert", "--yes", "--project", proj)
    check("revert exits 0 with profile present", p_rev.returncode == 0, p_rev.stdout + p_rev.stderr)
    check("revert reports BYTE-IDENTICAL RESTORE: True", "BYTE-IDENTICAL RESTORE: True" in p_rev.stdout, p_rev.stdout)
    check("revert keeps profile by default", (proj / ".loops-with-receipts" / "profile" / "profile.json").is_file())
    check("CLAUDE.md restored identically", (proj / "CLAUDE.md").read_text(encoding="utf-8") == "# My Project\n")

    # 4. Re-integrate and revert WITH --delete-profile --yes -> profile is DELETED
    p_int2 = run_py("loops_mode.py", "integrate", "--yes", "--project", proj)
    check("re-integrate exits 0", p_int2.returncode == 0)
    p_rev2 = run_py("loops_mode.py", "revert", "--yes", "--delete-profile", "--project", proj)
    check("revert --delete-profile --yes exits 0", p_rev2.returncode == 0, p_rev2.stdout + p_rev2.stderr)
    check("revert --delete-profile --yes deletes profile", not (proj / ".loops-with-receipts" / "profile").exists())


def test_domain_classification(tmp: Path):
    domains = dp.load_domains()
    ids = {d["id"] for d in domains}
    for need in ("design", "brand", "marketing", "seo", "geo", "aeo", "security", "authentication",
                 "performance", "caching", "evals", "tests", "onboarding", "naming", "pricing",
                 "release", "accessibility", "data", "infrastructure", "copy", "product", "other"):
        check("taxonomy has domain: " + need, need in ids)
    cases = {
        "Make the layout minimal with a serif font and a warm palette": "Design",
        "Rotate the leaked API key and fix the security headers": "Security",
        "Improve SEO with Search Console keywords and a sitemap": "SEO",
        "Get cited by AI answers: answer engine optimization": "AEO",
        "Add a cache with a TTL and cache invalidation": "Caching",
        "Add unit tests and run the test suite on the simulator": "Tests",
        "Fix the sign-in flow and OAuth login session": "Authentication",
        "Speed up startup latency and reduce bundle size": "Performance",
        "Improve the first run onboarding and get started trial": "Onboarding",
        "Rename the repo and pick a product name": "Naming",
        "Keep the offer unpriced and change the founding price": "Pricing",
        "zzz qqq": "Other",
    }
    for text, want in cases.items():
        got = dp.classify_domains(text, domains)
        check("classify '%s' -> %s" % (text[:40], want), got["primary"] == want, got)
    seo = dp.classify_domains("Improve SEO with Search Console keywords and a sitemap", domains)
    check("subdomain SEO lists Marketing as secondary", "Marketing" in seo["secondary"], seo)
    check("unknown text has low confidence", dp.classify_domains("zzz qqq", domains)["confidence"] == "low")

    # User-added domain
    proj = tmp / "proj_domains"
    (proj / ".loops-with-receipts" / "profile").mkdir(parents=True)
    (proj / ".loops-with-receipts" / "profile" / "domains.local.json").write_text(
        json.dumps({"domains": [{"id": "research", "name": "Research", "definition": "Reading sources.", "keywords": ["research", "sources"]}]}),
        encoding="utf-8",
    )
    local = dp.load_domains(proj)
    check("user-added domain is loaded", any(d["name"] == "Research" for d in local))
    check("user-added domain classifies", dp.classify_domains("Do research and compare sources", local)["primary"] == "Research")
    check("Other stays last with user domains", local[-1]["id"] == "other")


def _dom_decision(i, domain, opts, rec, picked, day):
    return {
        "id": "dec-d-%03d" % i,
        "date": "2026-%02d-%02d" % (10 + day // 28, day % 28 + 1),
        "kind": "other",
        "product_type": "general",
        "options": opts,
        "recommended": rec,
        "picked": picked,
        "confidence": "high",
        "superseded_by": None,
        "domain": domain,
        "secondary_domains": [],
    }


def test_per_domain_prediction_and_scoring(tmp: Path):
    train = []
    i = 0
    # Security: user always picks "Rotate keys" over recommended "Ignore"
    for k in range(8):
        i += 1
        train.append(_dom_decision(i, "Security", ["Ignore", "Rotate keys"], "Ignore", "Rotate keys", i))
    # Design: user always picks "Bold gradient" over recommended "Swiss minimal"
    for k in range(8):
        i += 1
        train.append(_dom_decision(i, "Design", ["Swiss minimal", "Bold gradient"], "Swiss minimal", "Bold gradient", i))

    sec = dp.predict_from_decisions(train, "other", "general", ["Ignore", "Rotate keys"], recommended="Ignore", domain="Security")
    check("same-domain prediction uses Security evidence", sec["predicted_pick"] == "Rotate keys" and sec["evidence_scope"] == "same-domain" and sec["fallback"] is False, sec)
    des = dp.predict_from_decisions(train, "other", "general", ["Swiss minimal", "Bold gradient"], recommended="Swiss minimal", domain="Design")
    check("same-domain prediction uses Design evidence", des["predicted_pick"] == "Bold gradient" and des["fallback"] is False, des)
    fb = dp.predict_from_decisions(train, "other", "general", ["A", "B"], recommended="A", domain="Caching")
    check("domain with too little evidence falls back and says so", fb["fallback"] is True and fb["evidence_scope"].startswith("overall (fallback"), fb)
    check("prediction stays labeled and never approves", sec["label"] == "Predicted from your past picks" and sec["never_auto_approve"] is True)

    # Held-out scoring with per-domain report
    data = []
    i = 0
    for k in range(100):
        i += 1
        data.append(_dom_decision(i, "Security", ["Ignore", "Rotate keys"], "Ignore", "Rotate keys" if k % 10 else "Ignore", i))
    for k in range(100):
        i += 1
        data.append(_dom_decision(i, "Design", ["Swiss minimal", "Bold gradient"], "Swiss minimal", "Bold gradient" if k % 10 else "Swiss minimal", i))
    for k in range(3):
        i += 1
        data.append(_dom_decision(i, "Caching", ["No cache", "Cache"], "No cache", "Cache", i))
    res = dp.score_held_out(data, min_held_out=30)
    check("overall held-out bar still reported", res["status"] in ("passed", "below_target") and res["held_out_count"] >= 30, res.get("status"))
    bd = res.get("by_domain", {})
    check("per-domain scores present", "Design" in bd, list(bd))
    check("domain with few held-out picks says not enough evidence", bd.get("Caching", {}).get("status") == "not_enough_evidence", bd.get("Caching"))
    scored = [v for v in bd.values() if v.get("status") == "scored"]
    check("scored domains beat baseline", scored and all(v["gap_pp"] > 0 for v in scored), bd)


def test_domains_on_built_profile(tmp: Path):
    proj = tmp / "proj_dom_build"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    cdir = tmp / "claude_dom"
    cdir.mkdir()
    make_claude_fixture(cdir)
    p = run_py("decision_profile.py", "build", "--yes", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    check("domain build exits 0", p.returncode == 0, p.stdout + p.stderr)
    pdir = proj / ".loops-with-receipts" / "profile"
    decs = [json.loads(l) for l in (pdir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    check("every decision has a domain", decs and all(d.get("domain") and isinstance(d.get("secondary_domains"), list) and d.get("domain_confidence") for d in decs))
    style = [d for d in decs if "visual style" in d["question"].lower()]
    check("visual style decision tagged Design", style and all(d["domain"] == "Design" for d in style), [d["domain"] for d in style])
    name = [d for d in decs if "product name" in d["question"].lower()]
    check("product name decision tagged Naming", name and name[0]["domain"] == "Naming", [d["domain"] for d in name])
    md = (pdir / "decision-profile.md").read_text(encoding="utf-8")
    check("profile summary grouped by domain", "## By domain" in md and "- **Design**" in md, md[:600])
    pj = json.loads((pdir / "profile.json").read_text(encoding="utf-8"))
    check("profile.json counts by domain", isinstance(pj.get("counts_by_domain"), dict) and sum(pj["counts_by_domain"].values()) == len(decs), pj.get("counts_by_domain"))


def test_prompt_index(tmp: Path):
    proj = tmp / "proj_prompts"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    cmds = proj / ".claude" / "commands"
    cmds.mkdir(parents=True)
    (cmds / "security-review.md").write_text("Review the code for security issues, leaked secrets and missing permissions.\n", encoding="utf-8")
    (cmds / "design-polish.md").write_text("Polish the layout, font and color palette of this mock.\n", encoding="utf-8")
    (proj / "AGENTS.md").write_text(
        "# Agent instructions\n\n## Testing\n\nRun the unit tests and the UI test suite before merging.\n\n## Caching\n\nUse a cache with a TTL and clear invalidation rules.\n",
        encoding="utf-8",
    )
    lib = tmp / "prompt_lib"
    lib.mkdir()
    (lib / "seo.md").write_text("Audit SEO keywords and the Search Console sitemap.\n", encoding="utf-8")
    (lib / "contact.md").write_text("Email the report to owner@example.com and call 555-987-6543 about onboarding.\n", encoding="utf-8")
    (lib / "family.md").write_text("Plan the pediatrician visit for my daughter.\n", encoding="utf-8")

    cdir = tmp / "claude_prompts"
    cdir.mkdir()
    lines = [
        {"type": "user", "timestamp": "2026-12-20T10:00:00Z", "message": {"content": "Speed up the startup latency of the app and measure performance."}},
        {"type": "assistant", "timestamp": "2026-12-20T10:00:10Z", "message": {"content": "Working on it."}},
        {"type": "user", "timestamp": "2026-12-20T10:01:00Z", "message": {"content": [{"type": "tool_result", "tool_use_id": "x", "content": "security security security output"}]}},
        {"type": "user", "timestamp": "2026-12-20T10:02:00Z", "message": {"content": "Speed up the startup latency of the app and measure performance."}},
    ]
    (cdir / "s.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    args = ["--project", proj, "--prompts-path", lib, "--claude-dir", cdir, "--no-receipts"]
    p = run_py("decision_profile.py", "prompts", *args)
    check("prompts without yes writes nothing", p.returncode == 2 and not (proj / ".loops-with-receipts" / "profile" / "prompts-index.jsonl").exists(), p.stdout)

    p = run_py("decision_profile.py", "prompts", "--yes", *args)
    check("prompts --yes exits 0", p.returncode == 0, p.stdout + p.stderr)
    pdir = proj / ".loops-with-receipts" / "profile"
    idx = [json.loads(l) for l in (pdir / "prompts-index.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    by_title = {e.get("title"): e for e in idx if e.get("title")}
    check("saved command tagged Security", by_title.get("security-review", {}).get("domain") == "Security", by_title.get("security-review"))
    check("saved command tagged Design", by_title.get("design-polish", {}).get("domain") == "Design", by_title.get("design-polish"))
    check("library prompt tagged SEO", by_title.get("seo", {}).get("domain") == "SEO", by_title.get("seo"))
    sections = {e.get("title"): e.get("domain") for e in idx if e["source"] == "instructions-section"}
    check("AGENTS.md Testing section tagged Tests", sections.get("Testing") == "Tests", sections)
    check("AGENTS.md Caching section tagged Caching", sections.get("Caching") == "Caching", sections)
    sess = [e for e in idx if e["source"] == "session-claude-code"]
    check("session user prompt indexed once and tagged Performance", len(sess) == 1 and sess[0]["domain"] == "Performance", sess)
    check("tool results are not indexed as prompts", not any("output" in e["excerpt"] for e in idx))
    all_text = (pdir / "prompts-index.jsonl").read_text(encoding="utf-8") + (pdir / "prompts-index.md").read_text(encoding="utf-8")
    check("prompt index redacts email and phone", "owner@example.com" not in all_text and "555-987-6543" not in all_text and "[REDACTED_EMAIL]" in all_text)
    check("prompt index drops personal topic", "pediatrician" not in all_text)
    gi = subprocess.run(["git", "-C", str(proj), "check-ignore", "-q", ".loops-with-receipts/profile/prompts-index.jsonl"])
    check("prompt index excluded from git", gi.returncode == 0)
    p = run_py("decision_profile.py", "prompts-show", "--project", proj, "--domain", "Security")
    check("prompts-show filters by domain", p.returncode == 0 and "security-review" in p.stdout and "design-polish" not in p.stdout, p.stdout)



def test_fixed_domain_patterns(tmp: Path):
    domains = dp.load_domains()
    naming_email = dp.classify_decision_domains(
        "Which email address should we use as the product name?",
        ["hello@example.com", "team@example.com"],
        "hello@example.com",
        row_type="naming",
        domains=domains,
    )
    check("naming question that mentions an email address is Naming", naming_email["primary"] == "Naming", naming_email)
    tagline = dp.classify_decision_domains(
        "Which tagline should go on the landing page?",
        ["Short and plain", "Long and playful"],
        "Short and plain",
        row_type="naming",
        domains=domains,
    )
    check("tagline question is Copy", tagline["primary"] == "Copy", tagline)
    call_it = dp.classify_decision_domains(
        "What should we call it?",
        ["Northstar", "Fieldnote"],
        "Fieldnote",
        row_type="naming",
        domains=domains,
    )
    check("call it question is Naming", call_it["primary"] == "Naming", call_it)
    domain_name = dp.classify_decision_domains(
        "Which domain name should the sign-in address use?",
        ["app.example", "hello.example"],
        "app.example",
        row_type="naming",
        domains=domains,
    )
    check("domain name question is Naming", domain_name["primary"] == "Naming", domain_name)
    check("domain name question is not Authentication", domain_name["primary"] != "Authentication", domain_name)


def test_retag_survives_rebuild_and_hints(tmp: Path):
    proj = tmp / "proj_retag"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    cdir = tmp / "claude_retag"
    cdir.mkdir()
    make_claude_fixture(cdir)
    p = run_py("decision_profile.py", "build", "--yes", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    check("retag fixture build exits 0", p.returncode == 0, p.stdout + p.stderr)
    pdir = proj / ".loops-with-receipts" / "profile"
    decs = [json.loads(l) for l in (pdir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    target = next(d for d in decs if "visual style" in d["question"].lower())
    p = run_py("decision_profile.py", "retag", "--project", proj, "--decision-id", target["id"], "--domain", "Brand")
    check("retag exits 0", p.returncode == 0, p.stdout + p.stderr)
    edits = [json.loads(l) for l in (pdir / "edits.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    check("retag is stored in edits.jsonl", any(e.get("type") == "retag" and e.get("decision_id") == target["id"] and e.get("domain") == "Brand" for e in edits), edits)
    after = [json.loads(l) for l in (pdir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    got = next(d for d in after if d["id"] == target["id"])
    check("retag updates the decision domain", got["domain"] == "Brand" and got.get("domain_corrected_by_user") is True, got)

    p = run_py("decision_profile.py", "build", "--yes", "--project", proj, "--claude-dir", cdir, "--no-receipts")
    check("rebuild after retag exits 0", p.returncode == 0, p.stdout + p.stderr)
    rebuilt = [json.loads(l) for l in (pdir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    got = next(d for d in rebuilt if d["id"] == target["id"])
    check("retag survives rebuild", got["domain"] == "Brand" and got.get("domain_corrected_by_user") is True, got)

    hints = dp._retag_hints(rebuilt, dp.load_edits(pdir))
    similar = dp.classify_decision_domains(
        "Which visual style should we use for the settings page?",
        ["Swiss minimal", "Terminal retro"],
        "Swiss minimal",
        row_type="visual",
        domains=dp.load_domains(proj),
        hints=hints,
    )
    plain = dp.classify_decision_domains(
        "Which visual style should we use for the settings page?",
        ["Swiss minimal", "Terminal retro"],
        "Swiss minimal",
        row_type="visual",
        domains=dp.load_domains(proj),
    )
    check("user correction is used as a hint for a similar question", similar["scores"].get("Brand", 0) > plain["scores"].get("Brand", 0), {"similar": similar, "plain": plain})


def _write_profile_decisions(proj: Path, rows: list):
    pdir = proj / ".loops-with-receipts" / "profile"
    pdir.mkdir(parents=True, exist_ok=True)
    with (pdir / "decisions.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    return pdir


def _design_rows(n: int):
    rows = []
    for i in range(n):
        rows.append({
            "id": "dec-skill-%03d" % i,
            "date": "2026-12-%02d" % (i + 1),
            "source": "synthetic",
            "kind": "taste",
            "product_type": "web-app",
            "question": "Which layout option should the sample page use?",
            "options": ["Grid", "Stack"],
            "recommended": "Grid",
            "picked": "Stack",
            "confidence": "high",
            "superseded_by": None,
            "domain": "Design",
            "secondary_domains": [],
            "domain_confidence": "high",
        })
    return rows


def test_skill_draft_and_public_repo_refusal(tmp: Path):
    proj = tmp / "proj_skills"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    _write_profile_decisions(proj, _design_rows(3))
    p = run_py("decision_profile.py", "skills-draft", "--project", proj, "--domain", "Design")
    check("skill draft preview exits 0", p.returncode == 0, p.stdout + p.stderr)
    check("skill draft shows full text", "name: design-floor" in p.stdout and "## In one screen" in p.stdout and "## Evidence" in p.stdout, p.stdout)
    check("skill draft shows held-out status", "draft, not yet proven" in p.stdout or "proven" in p.stdout, p.stdout)
    check("skill draft without yes saves nothing", not (proj / ".loops-with-receipts" / "skills" / "design-floor" / "SKILL.md").exists())

    p = run_py("decision_profile.py", "skills-draft", "--project", proj, "--domain", "Design", "--yes")
    skill = proj / ".loops-with-receipts" / "skills" / "design-floor" / "SKILL.md"
    check("skill draft --yes saves to local skills folder", p.returncode == 0 and skill.is_file(), p.stdout + p.stderr)
    text = skill.read_text(encoding="utf-8") if skill.is_file() else ""
    for heading in ("## In one screen", "## Avoid", "## Starting defaults", "## How to present options", "## Still open", "## Evidence"):
        check("saved skill has " + heading, heading in text, text)
    check("unproven skill is labeled draft, not yet proven", "draft, not yet proven" in text, text)
    check("skill draft prints link commands and does not claim to run them", "Link commands (not run)" in p.stdout and "check Cursor docs" in p.stdout, p.stdout)

    remote_repo = tmp / "skill_repo_with_remote"
    remote_repo.mkdir()
    subprocess.run(["git", "init", "-q", str(remote_repo)], check=True)
    subprocess.run(["git", "-C", str(remote_repo), "remote", "add", "origin", "https://example.com/skills.git"], check=True)
    p = run_py("decision_profile.py", "skills-draft", "--project", proj, "--domain", "Design", "--skill-repo", remote_repo, "--yes")
    check("skill repo with unknown visibility is refused without confirmation", p.returncode == 3 and "--confirm-private" in p.stdout, p.stdout + p.stderr)
    check("refused skill repo was not written", not (remote_repo / "design-floor" / "SKILL.md").exists())

    local_repo = tmp / "skill_repo_local"
    local_repo.mkdir()
    subprocess.run(["git", "init", "-q", str(local_repo)], check=True)
    subprocess.run(["git", "-C", str(local_repo), "config", "user.name", "Sample User"], check=True)
    subprocess.run(["git", "-C", str(local_repo), "config", "user.email", "sample@example.com"], check=True)
    p = run_py("decision_profile.py", "skills-draft", "--project", proj, "--domain", "Design", "--skill-repo", local_repo, "--yes")
    check("local skill repo with no remote is accepted", p.returncode == 0 and (local_repo / "design-floor" / "SKILL.md").is_file(), p.stdout + p.stderr)


def test_cold_start_signals_stay_out_of_scoring(tmp: Path):
    proj = tmp / "proj_cold"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    pdir = _write_profile_decisions(proj, _design_rows(2))
    p = run_py("decision_profile.py", "cold-start", "--project", proj)
    check("cold start asks for reference material", p.returncode == 0 and "tasteboard" in p.stdout and "proud of" in p.stdout, p.stdout)
    p = run_py("decision_profile.py", "reference-add", "--project", proj, "--source", "reference", "--domain", "Design", "--text", "A quiet editorial layout")
    check("reference signal saved", p.returncode == 0, p.stdout + p.stderr)
    p = run_py("decision_profile.py", "reference-add", "--project", proj, "--source", "own-work", "--domain", "Design", "--text", "A portfolio screen")
    check("own-work signal saved", p.returncode == 0, p.stdout + p.stderr)
    p = run_py("decision_profile.py", "reference-add", "--project", proj, "--source", "stated", "--domain", "Naming", "--text", "Short plain names")
    check("stated signal saved", p.returncode == 0, p.stdout + p.stderr)
    refs = [json.loads(l) for l in (pdir / "references.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    check("reference sources are tagged", {r["source"] for r in refs} == {"reference", "own-work", "stated"}, refs)
    check("reference signals are marked out of scoring", all(r.get("counts_toward_score") is False for r in refs), refs)
    decs = [json.loads(l) for l in (pdir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    check("reference signals are not stored as decisions", all(d.get("source") not in ("reference", "own-work", "stated") for d in decs), decs)

    p = run_py("decision_profile.py", "reference-add", "--project", proj, "--source", "reference", "--domain", "Design", "--url", "https://example.com/mood")
    check("URL preview does not save without yes", p.returncode == 0 and "not fetched" in p.stdout and len(refs) == 3, p.stdout)
    refs2 = [json.loads(l) for l in (pdir / "references.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    check("URL without yes is not saved", len(refs2) == 3, refs2)

    before = dp.score_held_out(decs)
    mixed = list(decs) + [{"id": "ref-x", "date": "2026-12-20", "source": "reference", "options": ["A", "B"], "picked": "A", "recommended": "B", "confidence": "high", "superseded_by": None, "domain": "Design"}]
    after = dp.score_held_out(mixed)
    check("reference source does not change held-out counts", before.get("scorable_count") == after.get("scorable_count"), {"before": before.get("scorable_count"), "after": after.get("scorable_count")})

    p = run_py("decision_profile.py", "this-or-that", "--project", proj, "--question", "Grid or stack for the sample card?", "--option-a", "Grid", "--option-b", "Stack", "--pick", "b", "--domain", "Design")
    check("this-or-that saves a real pick", p.returncode == 0, p.stdout + p.stderr)
    decs2 = [json.loads(l) for l in (pdir / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    check("this-or-that pick is a decision", any(d.get("source") == "this-or-that" and d.get("picked") == "Stack" for d in decs2), decs2)


def test_revert_keeps_skills(tmp: Path):
    proj = tmp / "proj_revert_skills"
    proj.mkdir()
    (proj / "CLAUDE.md").write_text("# Sample\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    p_int = run_py("loops_mode.py", "integrate", "--yes", "--project", proj)
    check("integrate for skill revert exits 0", p_int.returncode == 0, p_int.stdout + p_int.stderr)
    skill = proj / ".loops-with-receipts" / "skills" / "design-floor" / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text("---\nname: design-floor\ndescription: Sample.\n---\n", encoding="utf-8")
    p_rev = run_py("loops_mode.py", "revert", "--yes", "--project", proj)
    check("revert with skills exits 0", p_rev.returncode == 0, p_rev.stdout + p_rev.stderr)
    check("revert keeps saved skills", skill.is_file(), p_rev.stdout)


def test_skill_repo_visibility_and_branches(tmp: Path):
    import os
    import shutil

    proj = tmp / "proj_visibility"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    _write_profile_decisions(proj, _design_rows(3))

    bindir = tmp / "visibility_stubs"
    bindir.mkdir()
    (bindir / "git").symlink_to(shutil.which("git"))
    log = tmp / "visibility_calls.jsonl"
    stub = (
        "#!" + sys.executable + "\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "with open(os.environ['STUB_LOG'], 'a') as f:\n"
        "    f.write(json.dumps([Path(sys.argv[0]).name] + sys.argv[1:]) + '\\n')\n"
        "state = os.environ.get('STUB_VISIBILITY', 'unknown')\n"
        "if sys.argv[1:3] == ['auth', 'status']:\n"
        "    sys.exit(1 if state == 'signed-out' else 0)\n"
        "if state in ('unknown', 'offline', 'signed-out'):\n"
        "    sys.exit(1)\n"
        "print(json.dumps({'visibility': state.upper() if Path(sys.argv[0]).name == 'gh' else state}))\n"
    )
    for cli in ("gh", "glab"):
        f = bindir / cli
        f.write_text(stub, encoding="utf-8")
        f.chmod(0o755)

    def git(repo, *args, checked=True):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=checked)

    def make_repo(name, remote, initial=True):
        repo = tmp / ("visibility_" + name)
        repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        git(repo, "config", "user.name", "Sample User")
        git(repo, "config", "user.email", "sample@example.com")
        git(repo, "config", "commit.gpgsign", "false")
        if initial:
            (repo / "README.md").write_text("Sample skill repo\n", encoding="utf-8")
            git(repo, "add", "README.md")
            git(repo, "commit", "-qm", "Initial")
        if remote:
            git(repo, "remote", "add", "origin", remote)
        return repo

    def run(repo, state="unknown", extra=(), path=None):
        env = dict(os.environ)
        env["PATH"] = str(path or bindir)
        env["STUB_LOG"] = str(log)
        env["STUB_VISIBILITY"] = state
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "decision_profile.py"), "skills-draft",
             "--project", str(proj), "--domain", "Design", "--skill-repo", str(repo),
             "--yes", *extra],
            capture_output=True, text=True, env=env,
        )

    github = "git@github.com:sample-owner/skills.git"
    gitlab = "https://gitlab.com/sample-group/subgroup/skills.git"

    def untouched(repo):
        return (
            not (repo / "design-floor" / "SKILL.md").exists()
            and git(repo, "branch", "--show-current").stdout.strip() == "main"
            and git(repo, "branch", "--list").stdout.count("\n") == 1
        )

    repo = make_repo("private", github)
    before = git(repo, "rev-parse", "main").stdout.strip()
    p = run(repo, "private")
    branch = git(repo, "branch", "--show-current").stdout.strip()
    check("private GitHub repo is allowed", p.returncode == 0 and (repo / "design-floor" / "SKILL.md").is_file(), p.stdout + p.stderr)
    check("skill is committed on a new branch", branch.startswith("taste-skills-") and git(repo, "show", "--name-only", "--format=", "HEAD").stdout.strip() == "design-floor/SKILL.md", p.stdout + p.stderr)
    check("original branch is unchanged", git(repo, "rev-parse", "main").stdout.strip() == before)
    check("repo is clean after skill commit", git(repo, "status", "--porcelain").stdout == "")
    check("push command is printed and nothing is pushed", ("push -u origin " + branch) in p.stdout and "Nothing was pushed." in p.stdout and git(repo, "branch", "-r").stdout == "", p.stdout)
    calls = [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
    check("GitHub visibility uses gh repo view", ["gh", "repo", "view", "github.com/sample-owner/skills", "--json", "visibility"] in calls, calls)

    p = run(make_repo("internal", github), "internal")
    check("internal GitHub repo is allowed", p.returncode == 0, p.stdout + p.stderr)

    repo = make_repo("public", github)
    p = run(repo, "public")
    check("public repo is refused", p.returncode == 3 and "public" in p.stdout and untouched(repo), p.stdout + p.stderr)
    p = run(repo, "public", ("--confirm-private", github))
    check("confirmation cannot override a public repo", p.returncode == 3 and untouched(repo), p.stdout + p.stderr)

    repo = make_repo("unknown", github)
    p = run(repo, "offline")
    check("unknown visibility without flag is refused", p.returncode == 3 and "--confirm-private" in p.stdout and untouched(repo), p.stdout + p.stderr)
    p = run(repo, "offline", ("--confirm-private", "git@github.com:sample-owner/other.git"))
    check("mismatched confirmation flag is refused", p.returncode == 3 and "does not match" in p.stdout and untouched(repo), p.stdout + p.stderr)
    p = run(repo, "offline", ("--confirm-private", github))
    check("matching confirmation flag allows unknown repo", p.returncode == 0 and (repo / "design-floor" / "SKILL.md").is_file(), p.stdout + p.stderr)

    p = run(make_repo("signed_out", github), "signed-out")
    check("signed-out CLI asks for confirmation", p.returncode == 3 and "--confirm-private" in p.stdout, p.stdout + p.stderr)

    empty_bin = tmp / "visibility_no_cli"
    empty_bin.mkdir()
    (empty_bin / "git").symlink_to(shutil.which("git"))
    p = run(make_repo("missing_cli", github), "private", path=empty_bin)
    check("missing CLI asks for confirmation", p.returncode == 3 and "--confirm-private" in p.stdout, p.stdout + p.stderr)

    p = run(make_repo("gitlab_private", gitlab), "private")
    calls = [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
    check("private GitLab repo is allowed", p.returncode == 0, p.stdout + p.stderr)
    check("GitLab visibility uses glab", ["glab", "api", "--hostname", "gitlab.com", "projects/sample-group%2Fsubgroup%2Fskills"] in calls, calls)
    p = run(make_repo("gitlab_public", gitlab), "public")
    check("public GitLab repo is refused", p.returncode == 3 and "public" in p.stdout, p.stdout + p.stderr)

    other = "https://example.com/skills.git"
    log.write_text("", encoding="utf-8")
    repo = make_repo("other", other)
    p = run(repo, "private")
    check("other host asks for confirmation without calling visibility CLI", p.returncode == 3 and "--confirm-private" in p.stdout and log.read_text() == "", p.stdout + p.stderr)

    repo = make_repo("push_public", github)
    git(repo, "remote", "set-url", "--push", "origin", "https://github.com/sample-owner/public.git")
    original = dp.remote_visibility
    try:
        dp.remote_visibility = lambda url, _repo: "public" if "public" in url else "private"
        allowed, _msg = dp.skill_repo_access(repo, [github])
    finally:
        dp.remote_visibility = original
    check("public push URL is refused", not allowed)

    repo = make_repo("dirty", github)
    (repo / "README.md").write_text("Uncommitted change\n", encoding="utf-8")
    p = run(repo, "private")
    check("dirty skill repo is refused", p.returncode == 3 and untouched(repo) and (repo / "README.md").read_text() == "Uncommitted change\n", p.stdout + p.stderr)

    repo = make_repo("empty", github, initial=False)
    p = run(repo, "private")
    check("initial skill commit works in an empty repo", p.returncode == 0 and git(repo, "log", "--oneline").stdout.count("\n") == 1, p.stdout + p.stderr)

    repo = make_repo("local", None)
    p = run(repo, "unknown", path=empty_bin)
    check("local repo without remote commits on a new branch", p.returncode == 0 and git(repo, "branch", "--show-current").stdout.strip().startswith("taste-skills-"), p.stdout + p.stderr)



def main():
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        test_readers_redaction_dedupe_reversals(tmp)
        test_weekly_refresh_preview_then_write(tmp)
        test_held_out_scoring(tmp)
        test_integrate_and_revert_keeps_profile(tmp)
        test_domain_classification(tmp)
        test_per_domain_prediction_and_scoring(tmp)
        test_domains_on_built_profile(tmp)
        test_prompt_index(tmp)
        test_fixed_domain_patterns(tmp)
        test_retag_survives_rebuild_and_hints(tmp)
        test_skill_draft_and_public_repo_refusal(tmp)
        test_cold_start_signals_stay_out_of_scoring(tmp)
        test_revert_keeps_skills(tmp)
        test_skill_repo_visibility_and_branches(tmp)
    if failures:
        print(f"Tests failed: {len(failures)}")
        return 1
    print("All decision profile tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
