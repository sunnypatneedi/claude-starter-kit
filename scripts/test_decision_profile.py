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


def main():
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        test_readers_redaction_dedupe_reversals(tmp)
        test_weekly_refresh_preview_then_write(tmp)
        test_held_out_scoring(tmp)
        test_integrate_and_revert_keeps_profile(tmp)
    if failures:
        print(f"Tests failed: {len(failures)}")
        return 1
    print("All decision profile tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
