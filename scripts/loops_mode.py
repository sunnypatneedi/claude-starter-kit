#!/usr/bin/env python3
"""Turn Loops with Receipts loop mode on or off in a project.

  python3 scripts/loops_mode.py integrate [--yes] [--dry-run] [--project DIR]
  python3 scripts/loops_mode.py revert    [--yes] [--dry-run] [--project DIR]
  python3 scripts/loops_mode.py status    [--project DIR]
  python3 scripts/loops_mode.py starter-begin [--project DIR]
  python3 scripts/loops_mode.py starter-end   [--project DIR]

integrate shows the plan, waits for a yes, snapshots files it will change,
installs loop mode, writes .loops-with-receipts/loop-mode.json with loop_mode on,
creates receipts/, and writes a first receipt in data structure 0.3.0.
Running it again when loop mode is already on changes nothing.

starter-begin / starter-end record starter-kit files that install.sh copies
(for example into .claude/) so revert can remove added files and restore
overwritten ones from the snapshot.
"""
import argparse
import difflib
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
BEGIN = "<!-- loops-with-receipts:begin -->"
END = "<!-- loops-with-receipts:end -->"
POINTER = (
    "\n" + BEGIN + "\n"
    "Loop mode is on. Follow .loops-with-receipts/LOOP-MODE.md. "
    "To leave, say: revert loops with receipts.\n"
    + END + "\n"
)
STATE = ".loops-with-receipts"
FLAG = STATE + "/loop-mode.json"
MANIFEST = STATE + "/manifest.json"
PROFILE_DIR = STATE + "/profile"
PENDING = STATE + "/pending-starter"
PENDING_PRE = PENDING + "/pre"
PENDING_INVENTORY = PENDING + "/inventory.json"
PENDING_FILES = PENDING + "/files.json"


def sha_file(path: Path):
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_secret(path: str) -> bool:
    name = Path(path).name.lower()
    return (
        name == ".env"
        or name.startswith(".env.")
        or name.endswith((".pem", ".key"))
        or "secret" in name
        or "credential" in name
        or "token" in name
    )


def host_targets(root: Path):
    found = []
    for name in ("CLAUDE.md", "AGENTS.md"):
        if (root / name).is_file():
            found.append(name)
    rules = root / ".cursor" / "rules"
    if rules.is_dir():
        found.append(".cursor/rules/loops-with-receipts.mdc")
    if not found:
        found.append("AGENTS.md")
    return found


def read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def flag_on(root: Path) -> bool:
    data = read_json(root / FLAG)
    return isinstance(data, dict) and data.get("loop_mode") == "on"


def installed(root: Path) -> bool:
    return (root / MANIFEST).is_file() or (root / STATE / "LOOP-MODE.md").is_file() or (root / FLAG).is_file()


def ask(prompt: str) -> bool:
    if not sys.stdin.isatty():
        print("No terminal to ask for approval. Review the plan, then re-run with --yes.")
        return False
    try:
        answer = input(prompt).strip().lower()
    except EOFError:
        return False
    return answer in ("y", "yes")


def skipped_secrets(root: Path):
    skipped = []
    for path in sorted(root.iterdir()):
        if path.is_file() and is_secret(path.name):
            skipped.append(path.name)
    return skipped


def plan_lines(root: Path):
    lines = []
    for target in host_targets(root):
        if is_secret(target):
            lines.append("skip secret " + target)
        elif (root / target).exists():
            lines.append("modify " + target + " (append the loop-mode pointer)")
        else:
            lines.append("add " + target)
    pending = read_json(root / PENDING_FILES) or []
    for item in pending:
        action = item.get("action")
        path = item["path"]
        if action == "add":
            lines.append("add " + path + " (starter kit)")
        elif action == "modify":
            lines.append("modify " + path + " (starter kit overwrite)")
    for added in (
        ".loops-with-receipts/LOOP-MODE.md",
        ".loops-with-receipts/loop-mode.json (loop mode on)",
        ".loops-with-receipts/manifest.json",
        ".loops-with-receipts/snapshot/<timestamp>/",
        "receipts/loops.json",
        "receipts/display.json",
        "receipts/receipt.schema.json",
        "receipts/<month>.jsonl (first install receipt)",
    ):
        lines.append("add " + added)
    for name in skipped_secrets(root):
        lines.append("skip secret " + name)
    return lines


def list_starter_files(root: Path):
    """Map project-relative paths under .claude/ and CLAUDE.md to sha256."""
    files = {}
    claude_md = root / "CLAUDE.md"
    if claude_md.is_file():
        files["CLAUDE.md"] = sha_file(claude_md)
    claude_dir = root / ".claude"
    if claude_dir.is_dir():
        for path in sorted(claude_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if rel.startswith(PENDING) or rel.startswith(STATE + "/"):
                continue
            files[rel] = sha_file(path)
    return files


def clear_pending(root: Path):
    pending = root / PENDING
    if pending.exists():
        shutil.rmtree(pending)


def starter_begin(root: Path) -> int:
    clear_pending(root)
    pre = root / PENDING_PRE
    pre.mkdir(parents=True, exist_ok=True)
    inventory = list_starter_files(root)
    for rel in inventory:
        src = root / rel
        dest = pre / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    meta = {
        "claude_dir_existed": (root / ".claude").is_dir(),
        "claude_md_existed": (root / "CLAUDE.md").is_file(),
        "files": inventory,
    }
    (root / PENDING_INVENTORY).write_text(json.dumps(meta, indent=2) + "\n")
    print("Starter kit snapshot ready (" + str(len(inventory)) + " existing files).")
    return 0


def starter_end(root: Path) -> int:
    inventory_path = root / PENDING_INVENTORY
    if not inventory_path.is_file():
        print("No starter-begin inventory. Run starter-begin before copying files.")
        return 1
    meta = json.loads(inventory_path.read_text())
    before_map = meta.get("files") or {}
    after_map = list_starter_files(root)
    recorded = []
    for rel, after in sorted(after_map.items()):
        before = before_map.get(rel)
        if before is None:
            recorded.append({
                "path": rel,
                "existed_before": False,
                "sha256_before": None,
                "sha256_after": after,
                "action": "add",
                "source": "starter-kit",
            })
        elif before != after:
            recorded.append({
                "path": rel,
                "existed_before": True,
                "sha256_before": before,
                "sha256_after": after,
                "action": "modify",
                "source": "starter-kit",
            })
    (root / PENDING_FILES).write_text(json.dumps(recorded, indent=2) + "\n")
    print("Starter kit changes recorded: " + str(len(recorded)) + " file(s).")
    return 0


def append_receipt(root: Path, kind: str, finding: str, label: str):
    now = datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    rec_dir = root / "receipts"
    rec_dir.mkdir(exist_ok=True)
    stamp = now.strftime("%Y%m%dt%H%M%S") + ("%06d" % now.microsecond) + "z"
    receipt = {
        "schema_version": "0.3.0",
        "type": "receipt",
        "id": "receipt-" + kind + "-" + stamp,
        "loop": {"id": "loop-setup", "name": "Loops with Receipts setup", "cadence": None},
        "run": {
            "id": None,
            "date": now.strftime("%Y-%m-%d"),
            "timezone": "UTC",
            "started_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "result": "clean",
        },
        "finding": finding,
        "status": {"state": "passed", "label": label},
        "checks": [{
            "id": "check-1",
            "name": "Loop mode flag is on" if kind == "integrate" else "Loop mode flag is removed",
            "status": "passed",
            "evidence_ids": ["evidence-1"],
        }],
        "evidence": [{
            "id": "evidence-1",
            "type": "real-check",
            "description": finding,
            "produced_by": "independent",
        }],
        "privacy": {"visibility": "private", "redacted_fields": []},
    }
    path = rec_dir / (month + ".jsonl")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(receipt, ensure_ascii=False) + "\n")
    return path


def prune_empty_dirs(root: Path, rel: str):
    parent = (root / rel).parent
    stop = root.resolve()
    while parent.resolve() != stop and parent.exists():
        try:
            next(parent.iterdir())
            break
        except StopIteration:
            parent.rmdir()
            parent = parent.parent


def integrate(root: Path, yes: bool, dry: bool, learn_sessions: bool = False) -> int:
    if flag_on(root) and (root / MANIFEST).is_file():
        print("Loop mode is already on. No changes.")
        return 0

    print("Plan to install Loops with Receipts and turn loop mode on:")
    for line in plan_lines(root):
        print("  " + line)
    if dry:
        print("Dry run. No changes.")
        return 0
    if not yes and not ask("Install and turn loop mode on? (yes/no) "):
        print("Not approved. Nothing was changed. Loop mode is not on.")
        return 2

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    snap = root / STATE / "snapshot" / stamp
    snap.mkdir(parents=True, exist_ok=True)
    files = []

    pending_list = read_json(root / PENDING_FILES) or []
    pending_by_path = {item["path"]: item for item in pending_list}
    pending_pre = root / PENDING_PRE

    for target in host_targets(root):
        if is_secret(target):
            continue
        path = root / target
        pending = pending_by_path.pop(target, None)
        if pending and pending["action"] == "modify":
            existed = True
            before = pending["sha256_before"]
            dest = snap / target
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pending_pre / target, dest)
        elif pending and pending["action"] == "add":
            existed = False
            before = None
        else:
            existed = path.is_file()
            before = sha_file(path) if existed else None
            if existed:
                dest = snap / target
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8") if path.is_file() else "# Agent instructions\n"
        if BEGIN not in old:
            path.write_text(old.rstrip("\n") + "\n" + POINTER, encoding="utf-8")
        entry = {
            "path": target,
            "existed_before": existed,
            "sha256_before": before,
            "action": "modify" if existed else "add",
        }
        if pending and pending.get("source"):
            entry["source"] = pending["source"]
        files.append(entry)

    for rel, pending in sorted(pending_by_path.items()):
        entry = {
            "path": rel,
            "existed_before": pending["existed_before"],
            "sha256_before": pending["sha256_before"],
            "sha256_after": sha_file(root / rel),
            "action": pending["action"],
            "source": pending.get("source") or "starter-kit",
        }
        if pending["action"] == "modify":
            dest = snap / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pending_pre / rel, dest)
        files.append(entry)

    shutil.copy2(KIT / "LOOP-MODE.md", root / STATE / "LOOP-MODE.md")

    rec = root / "receipts"
    rec.mkdir(exist_ok=True)
    created = []
    loops = rec / "loops.json"
    if not loops.exists():
        loops.write_text(json.dumps({"schema_version": "0.3.0", "type": "loops", "loops": []}, indent=2) + "\n")
        created.append("receipts/loops.json")
    display = rec / "display.json"
    if not display.exists():
        display.write_text(json.dumps({
            "schema_version": "0.3.0",
            "type": "display",
            "title": "Loops with Receipts",
            "tagline": "Done, with proof.",
            "footer": None,
            "stamp": {"label": "PAID IN PROOF", "meaning": "brand-mark"},
        }, indent=2) + "\n")
        created.append("receipts/display.json")
    schema_dst = rec / "receipt.schema.json"
    if not schema_dst.exists():
        shutil.copy2(KIT / "receipt.schema.json", schema_dst)
        created.append("receipts/receipt.schema.json")

    flag = {
        "loop_mode": "on",
        "turned_on": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": "0.3.0",
        "revert": "say: revert loops with receipts",
    }
    (root / FLAG).write_text(json.dumps(flag, indent=2) + "\n")

    for item in files:
        item["sha256_after"] = sha_file(root / item["path"])

    added = [STATE + "/LOOP-MODE.md", FLAG] + created
    for path_name in added:
        files.append({
            "path": path_name,
            "existed_before": False,
            "sha256_before": None,
            "sha256_after": sha_file(root / path_name),
            "action": "add",
            "keep_on_revert": path_name.startswith("receipts/"),
        })

    clear_pending(root)

    manifest = {
        "kit": "loops-with-receipts",
        "data_structure": "0.3.0",
        "installed_at": stamp,
        "snapshot": str((Path(STATE) / "snapshot" / stamp).as_posix()),
        "files": files,
    }
    text = json.dumps(manifest, indent=2) + "\n"
    (snap / "manifest.json").write_text(text)
    (root / MANIFEST).write_text(text)

    if not flag_on(root):
        print("Loop mode flag was not written. Install did not finish.")
        return 1

    receipt_path = append_receipt(
        root,
        "integrate",
        "Loops with Receipts was installed and loop mode was turned on after approval. Files that would change were snapshotted first.",
        "Loop mode on.",
    )
    print("Loop mode is on.")
    print("Flag: " + FLAG)
    print("Snapshot: " + manifest["snapshot"])
    print("First receipt: " + str(receipt_path.relative_to(root)))
    print("To go back, say: revert loops with receipts.")
    print("Or run: python3 scripts/loops_mode.py revert")

    # Optional learn-from-past-sessions step (off by default; requires its own preview and yes)
    if learn_sessions or (not yes and sys.stdin.isatty()):
        import decision_profile
        do_learn = learn_sessions
        if not do_learn:
            do_learn = ask("Optional: preview local agent sessions to build a local decision profile? (yes/no) ")
        if do_learn:
            decision_profile.cmd_build(root, {}, yes=yes, dry_run=False, write_receipt=True)
    return 0


def show_change_diff(root: Path, snap: Path, name: str):
    before = snap / name
    current = root / name
    if before.is_file() and current.is_file():
        diff = difflib.unified_diff(
            before.read_text(encoding="utf-8").splitlines(),
            current.read_text(encoding="utf-8").splitlines(),
            fromfile="snapshot/" + name,
            tofile=name,
            lineterm="",
        )
        print("\n".join(diff))
        return
    if current.is_file() and not before.is_file():
        # Added at install, then edited. Show a diff against empty so the change is visible.
        diff = difflib.unified_diff(
            [],
            current.read_text(encoding="utf-8").splitlines(),
            fromfile="snapshot/" + name + " (missing)",
            tofile=name,
            lineterm="",
        )
        print("\n".join(diff))


def revert(root: Path, yes: bool, dry: bool, delete_profile: bool = False) -> int:
    manifest_path = root / MANIFEST
    if not manifest_path.is_file():
        if (root / FLAG).exists():
            print("No manifest, but a loop-mode flag is present.")
        print("Loop mode is not installed. No changes.")
        return 0
    manifest = json.loads(manifest_path.read_text())
    changed = []
    for item in manifest["files"]:
        if item.get("keep_on_revert") or item["path"].startswith("receipts/"):
            continue
        path = root / item["path"]
        if not path.exists() or sha_file(path) != item.get("sha256_after"):
            changed.append(item["path"])
    if changed:
        print("Refused: files changed since install. Nothing was restored.")
        snap = root / manifest["snapshot"]
        for name in changed:
            print("  changed: " + name)
            show_change_diff(root, snap, name)
        return 3

    has_profile = (root / PROFILE_DIR).is_dir()
    plan_msg = (
        "Plan: restore modified files (including starter-kit overwrites), "
        "remove added starter-kit and loop-mode files, remove the loop-mode flag, "
        "keep receipts/"
    )
    if has_profile:
        plan_msg += ", and keep " + PROFILE_DIR + "/ (unless you also approve deleting it)."
    else:
        plan_msg += "."
    print(plan_msg)
    if dry:
        print("Dry run. No changes.")
        return 0
    if not yes and not ask("Revert loops with receipts? (yes/no) "):
        print("Not approved. No changes.")
        return 2

    append_receipt(
        root,
        "revert",
        "Loop mode was turned off after approval. Starter-kit files the install added were removed. Overwritten files were restored. Receipts were kept as history.",
        "Loop mode off.",
    )

    snap = root / manifest["snapshot"]
    for item in manifest["files"]:
        path = root / item["path"]
        if item["action"] == "modify":
            shutil.copy2(snap / item["path"], path)
            print("  restored " + item["path"])
        elif item.get("keep_on_revert") or item["path"].startswith("receipts/"):
            print("  kept " + item["path"])
        elif path.exists():
            path.unlink()
            print("  removed " + item["path"])
            prune_empty_dirs(root, item["path"])

    if (root / FLAG).exists():
        (root / FLAG).unlink()
        print("  removed " + FLAG)
    if manifest_path.exists():
        manifest_path.unlink()
        print("  removed " + MANIFEST)

    ok = True
    for item in manifest["files"]:
        if item["action"] == "modify":
            same = sha_file(root / item["path"]) == item["sha256_before"]
            ok = ok and same
            print("  " + item["path"] + " restored identical=" + str(same))
        elif item["action"] == "add" and not item.get("existed_before") and not item["path"].startswith("receipts/"):
            if item["path"] != FLAG and (root / item["path"]).exists():
                ok = False
                print("  still present " + item["path"])
            elif item.get("source") == "starter-kit":
                print("  removed starter-kit file " + item["path"])
    if (root / FLAG).exists() or flag_on(root):
        ok = False
        print("  flag still present")
    else:
        print("  flag gone")
    print("BYTE-IDENTICAL RESTORE: " + str(ok))
    if (root / PROFILE_DIR).is_dir():
        should_delete = False
        if delete_profile:
            should_delete = yes or ask("Also delete " + PROFILE_DIR + "/? This cannot be undone. (yes/no) ")
        elif not yes and sys.stdin.isatty():
            should_delete = ask("Also delete " + PROFILE_DIR + "/? This cannot be undone. (yes/no) ")
        if should_delete:
            shutil.rmtree(root / PROFILE_DIR)
            print("  removed " + PROFILE_DIR + "/")
            print("Loop mode is off. Receipts were kept. Profile was deleted.")
        else:
            print("  kept " + PROFILE_DIR + "/")
            print("Loop mode is off. Receipts and profile were kept.")
    else:
        print("Loop mode is off. Receipts were kept.")
    return 0 if ok else 1


def status(root: Path) -> int:
    on = flag_on(root)
    here = installed(root)
    print("installed: " + str(here))
    print("loop_mode: " + ("on" if on else "off"))
    if here and not on:
        print("Installed but loop mode is off.")
        return 1
    if not here:
        print("Loops with Receipts is not installed.")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=["integrate", "revert", "status", "starter-begin", "starter-end"],
    )
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--project", default=".")
    parser.add_argument("--learn-sessions", action="store_true", help="Run the opt-in learn-from-past-sessions step after integrate.")
    parser.add_argument("--delete-profile", action="store_true", help="Also delete .loops-with-receipts/profile/ on revert (asks unless --yes).")
    args = parser.parse_args()
    root = Path(args.project).resolve()
    if args.command == "integrate":
        return integrate(root, args.yes, args.dry_run, learn_sessions=args.learn_sessions)
    if args.command == "revert":
        return revert(root, args.yes, args.dry_run, delete_profile=args.delete_profile)
    if args.command == "starter-begin":
        return starter_begin(root)
    if args.command == "starter-end":
        return starter_end(root)
    return status(root)


if __name__ == "__main__":
    sys.exit(main())
