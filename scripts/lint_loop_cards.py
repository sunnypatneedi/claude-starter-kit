#!/usr/bin/env python3
"""Lint loop cards.

A loop card is a Markdown file with five required sections:
Target, Proof, Stop rule, Second checker, Quiet rule.

The lint fails a card when:
- a required section is missing, empty, or a placeholder such as TBD or None
- the Target has no number ("verify it works" does not count)
- the Target or Proof uses a vague check such as "verify it works" or
  "proceed and verify"
- the Second checker does not name a different model from the builder

Usage:
  python3 scripts/lint_loop_cards.py                 # lint loop-cards/*.md
  python3 scripts/lint_loop_cards.py path [path ...] # lint files or folders

Exit code 0 when every card passes, 1 when any card fails, 2 on a usage error.
Uses only the Python standard library. Run it locally. It is not a CI workflow.
"""
import re
import sys
from pathlib import Path

REQUIRED = ["Target", "Proof", "Stop rule", "Second checker", "Quiet rule"]

PLACEHOLDERS = {"", "-", "tbd", "todo", "none", "n/a", "na", "?", "..."}

# A number: digits (including 10x, 90%, 9/10) or a number word.
NUMBER = re.compile(
    r"\d|\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand)\b",
    re.IGNORECASE,
)

# Vague checks that let the agent choose its own proof.
VAGUE = [
    r"\bverify (?:that )?(?:it|this|everything|things|the \w+)(?:'s| is| are)? (?:works?|working)\b",
    r"\bverify (?:it|this|everything) thoroughly\b",
    r"\bproceed and verify\b",
    r"\bmake sure (?:it|this|everything) works\b",
    r"\bensure (?:it|this|everything) works\b",
    r"\bcheck (?:that )?(?:it|everything) works\b",
    r"\btest (?:that )?(?:it|everything) works\b",
    r"\bconfirm (?:that )?(?:it|everything) works\b",
]
VAGUE = [re.compile(p, re.IGNORECASE) for p in VAGUE]

DIFFERENT_MODEL = re.compile(
    r"\b(different|another|other|separate|second) model\b|\bmodel (?:other|different) than\b",
    re.IGNORECASE,
)

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def sections(text):
    """Return {heading: body} for level-2 headings, ignoring fenced code."""
    found = {}
    current = None
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else HEADING.match(line)
        if m and len(m.group(1)) <= 2:
            current = m.group(2).strip().lower() if len(m.group(1)) == 2 else None
            if current is not None:
                found.setdefault(current, [])
            continue
        if current is not None:
            found[current].append(line)
    return {k: "\n".join(v).strip() for k, v in found.items()}


def is_placeholder(body):
    stripped = re.sub(r"^[\s*\-]+", "", body).strip().strip(".").lower()
    return stripped in PLACEHOLDERS


def lint_text(text):
    errors = []
    secs = sections(text)
    for name in REQUIRED:
        key = name.lower()
        if key not in secs:
            errors.append("missing section: " + name)
        elif is_placeholder(secs[key]):
            errors.append("empty section: " + name)

    target = secs.get("target", "")
    if target and not is_placeholder(target) and not NUMBER.search(target):
        errors.append("target has no number")

    for key in ("target", "proof"):
        body = secs.get(key, "")
        for pat in VAGUE:
            m = pat.search(body)
            if m:
                errors.append('vague check in %s: "%s"' % (key, m.group(0)))
                break

    checker = secs.get("second checker", "")
    if checker and not is_placeholder(checker) and not DIFFERENT_MODEL.search(checker):
        errors.append("second checker does not name a different model from the builder")
    return errors


def collect(paths):
    files = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files.extend(sorted(f for f in p.glob("*.md") if f.name.lower() != "readme.md"))
        elif p.is_file():
            files.append(p)
        else:
            print("not found: " + str(p), file=sys.stderr)
            return None
    return files


def main(argv):
    paths = argv[1:] or [str(Path(__file__).resolve().parent.parent / "loop-cards")]
    files = collect(paths)
    if files is None:
        return 2
    if not files:
        print("no loop cards found")
        return 2
    failed = 0
    for f in files:
        errors = lint_text(f.read_text(encoding="utf-8"))
        if errors:
            failed += 1
            print("FAIL " + str(f))
            for e in errors:
                print("  - " + e)
        else:
            print("PASS " + str(f))
    total = len(files)
    print("%d of %d loop cards passed" % (total - failed, total))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
