#!/usr/bin/env python3
"""Tests for the loop card lint and the receipt schema.

Runs locally with the Python standard library. The schema checks also need
Node.js and Ajv 8; set AJV_PATH to an installed ajv folder if Ajv is not
found. If they are missing, the schema checks are reported as skipped.

Usage: python3 scripts/test_loop_cards.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINT = ROOT / "scripts" / "lint_loop_cards.py"
CARDS = ROOT / "loop-cards"
EXAMPLES = Path(__file__).resolve().parent / "fixtures" / "receipts"

BASE = """# Sample

## Target

Find a speedup of 10x or more.

## Proof

Before and after numbers for the whole user action.

## Stop rule

Stop after 2 rounds with no gain.

## Second checker

A tester on a different model from the builder.

## Quiet rule

Tell me only when a person is needed.
"""

GOOD = BASE.replace("## Target", "## Domain\n\nPerformance\n\n## Target", 1)

failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ((" (" + detail + ")") if detail and not ok else ""))
    if not ok:
        failures.append(name)


def run_lint(*paths):
    p = subprocess.run([sys.executable, str(LINT), *map(str, paths)], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def write(folder, name, text):
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    return path


def lint_tests(tmp):
    cards = sorted(c for c in CARDS.glob("*.md") if c.name.lower() != "readme.md")
    check("9 ready-made loop cards exist", len(cards) == 9, "found %d" % len(cards))
    code, out = run_lint()
    check("lint passes all ready-made loop cards", code == 0, out.strip())

    code, out = run_lint(write(tmp, "good.md", GOOD))
    check("lint passes a complete card", code == 0, out.strip())

    broken = {
        "missing quiet rule": GOOD.replace("## Quiet rule\n\nTell me only when a person is needed.\n", ""),
        "missing stop rule": GOOD.replace("## Stop rule\n\nStop after 2 rounds with no gain.\n\n", ""),
        "empty proof": GOOD.replace("Before and after numbers for the whole user action.", "TBD"),
        "target with no number": GOOD.replace("Find a speedup of 10x or more.", "Make the app faster."),
        "target says verify it works": GOOD.replace("Find a speedup of 10x or more.", "Verify it works."),
        "vague target with a number": GOOD.replace("Find a speedup of 10x or more.", "Do 3 things and verify it works."),
        "proof says proceed and verify": GOOD.replace("Before and after numbers for the whole user action.", "Proceed and verify."),
        "second checker on the same model": GOOD.replace("A tester on a different model from the builder.", "The builder checks its own work."),
    }
    for name, text in broken.items():
        path = write(tmp, "broken.md", text)
        code, out = run_lint(path)
        check("lint fails: " + name, code == 1, out.strip())

    good_domain = BASE.replace("## Target", "## Domain\n\nTests\nSecondary: Security\n\n## Target", 1)
    code, out = run_lint(write(tmp, "good-domain.md", good_domain))
    check("lint passes a card with a valid Domain and secondary domain", code == 0, out.strip())

    domain_broken = {
        "missing domain": BASE,
        "empty domain": BASE.replace("## Target", "## Domain\n\nTBD\n\n## Target", 1),
        "unknown domain": BASE.replace("## Target", "## Domain\n\nCopywriting\n\n## Target", 1),
        "unknown secondary domain": BASE.replace("## Target", "## Domain\n\nDesign\nSecondary: Vibes\n\n## Target", 1),
    }
    for name, text in domain_broken.items():
        code, out = run_lint(write(tmp, "broken-domain.md", text))
        check("lint fails: " + name, code == 1, out.strip())

    # Put an unknown domain back in a real card and confirm the lint fails.
    real_g = (CARDS / "guardrails.md").read_text(encoding="utf-8")
    code, out = run_lint(write(tmp, "mutated-guardrails.md", real_g.replace("\nTests\n", "\nKitchen\n", 1)))
    check("lint fails a real card whose domain was changed to an unknown one", code == 1, out.strip())

    # Put the vague phrase back in a real card and confirm the lint fails.
    real = (CARDS / "10x-hunt.md").read_text(encoding="utf-8")
    lines = real.splitlines()
    i = lines.index("## Target")
    j = next(k for k in range(i + 1, len(lines)) if lines[k].startswith("## "))
    mutated = "\n".join(lines[:i + 1] + ["", "Verify it works.", ""] + lines[j:]) + "\n"
    code, out = run_lint(write(tmp, "mutated-10x-hunt.md", mutated))
    check("lint fails a real card whose target was changed to 'Verify it works.'", code == 1, out.strip())


skipped = []

NODE_CHECK = r"""
const fs = require("fs");
const path = require("path");
const [schemaPath, ajvHint, ...files] = process.argv.slice(1);
let Ajv2020;
for (const c of [ajvHint, "ajv"].filter(Boolean)) {
  try { Ajv2020 = require(c.startsWith("/") ? path.join(c, "dist/2020.js") : c + "/dist/2020"); break; } catch (_) {}
}
if (!Ajv2020) { console.log("SKIP Ajv 8 not found. Set AJV_PATH."); process.exit(3); }
const schema = JSON.parse(fs.readFileSync(schemaPath, "utf8"));
const ajv = new Ajv2020({allErrors: true, strict: true, strictTypes: false, strictRequired: false});
const validDate = s => { const d = new Date(s + "T00:00:00Z"); return !Number.isNaN(d.valueOf()) && d.toISOString().slice(0, 10) === s; };
ajv.addFormat("date", s => typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s) && validDate(s));
ajv.addFormat("date-time", s => typeof s === "string" && /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?Z$/.test(s) && validDate(s.slice(0, 10)));
const validate = ajv.compile(schema);
let bad = 0;
const load = f => JSON.parse(fs.readFileSync(f, "utf8"));
for (const f of files) {
  const r = load(f);
  if (r.type !== "receipt") { console.log("SKIP " + path.basename(f) + " (" + r.type + ", not a receipt)"); continue; }
  if (validate(r)) console.log("PASS schema " + path.basename(f) + " (" + r.schema_version + ")");
  else { bad++; console.log("FAIL schema " + path.basename(f) + ": " + ajv.errorsText(validate.errors)); }
}
const sample = load(files.find(f => path.basename(f) === "loop-card-receipt.json"));
const clone = x => JSON.parse(JSON.stringify(x));
const reject = (name, change) => {
  const x = clone(sample); change(x);
  if (validate(x)) { bad++; console.log("FAIL " + name); } else console.log("PASS " + name);
};
const accept = (name, change) => {
  const x = clone(sample); change(x);
  if (validate(x)) console.log("PASS " + name); else { bad++; console.log("FAIL " + name + ": " + ajv.errorsText(validate.errors)); }
};
accept("accept 0.4.0 receipt without the new fields", x => { for (const k of ["stop_reason", "checker", "control", "live"]) delete x[k]; });
accept("accept 0.3.0 receipt with the new fields", x => { x.schema_version = "0.3.0"; });
reject("reject unknown schema version", x => { x.schema_version = "0.5.0"; });
reject("reject undeclared field", x => { x.unknown_field = true; });
reject("reject checker without independent", x => { delete x.checker.independent; });
reject("reject checker independent as text", x => { x.checker.independent = "yes"; });
reject("reject live without confirmed_live", x => { delete x.live.confirmed_live; });
reject("reject live checked_on that is not a date", x => { x.live.checked_on = "yesterday"; });
reject("reject empty stop_reason", x => { x.stop_reason = ""; });
reject("reject control without description", x => { delete x.control.description; });
accept("accept 0.4.0 receipt with optional domain", x => { x.domain = { primary: "Security", secondary: ["Authentication"] }; });
accept("accept 0.3.0 receipt with optional domain", x => { x.schema_version = "0.3.0"; x.domain = { primary: "Design" }; });
reject("reject domain without primary", x => { x.domain = { secondary: ["Design"] }; });
reject("reject domain with undeclared field", x => { x.domain = { primary: "Design", extra: 1 }; });
accept("accept 0.4.0 receipt with optional prediction", x => {
  x.prediction = {
    decision_kind: "taste",
    options: ["Swiss minimal", "Heavy gradient"],
    predicted_pick: "Swiss minimal",
    confidence: 0.82,
    evidence_ids: ["dec-111111111111"],
    baseline_pick: "Heavy gradient",
    profile_version: "0.1.0"
  };
});
reject("reject prediction with fewer than 2 options", x => {
  x.prediction = {
    decision_kind: "taste",
    options: ["Only one"],
    predicted_pick: "Only one",
    confidence: 0.8,
    evidence_ids: []
  };
});
reject("reject prediction confidence out of range", x => {
  x.prediction = {
    decision_kind: "taste",
    options: ["A", "B"],
    predicted_pick: "A",
    confidence: 1.5,
    evidence_ids: []
  };
});
const validateFollowup = ajv.compile({ $ref: schema.$id + "#/$defs/followup" });
const baseFollowup = {
  schema_version: "0.4.0",
  type: "followup",
  id: "fu-1",
  receipt_id: sample.id,
  sequence: 1,
  date: "2027-01-02",
  timezone: "UTC",
  kind: "confirmation",
  summary: "Human picked Swiss minimal.",
  status: null,
  confirmation: { date: "2027-01-02", note: "Human picked Swiss minimal." },
  privacy: { visibility: "private", redacted_fields: [] },
  prediction_outcome: {
    actual_pick: "Swiss minimal",
    matched_prediction: true,
    matched_baseline: false
  }
};
const domainFollowup = clone(baseFollowup);
domainFollowup.domain = { primary: "Release" };
if (validateFollowup(domainFollowup)) console.log("PASS accept followup with optional domain");
else { bad++; console.log("FAIL accept followup with optional domain: " + ajv.errorsText(validateFollowup.errors)); }
if (validateFollowup(baseFollowup)) console.log("PASS accept 0.4.0 followup with prediction_outcome");
else { bad++; console.log("FAIL accept 0.4.0 followup with prediction_outcome: " + ajv.errorsText(validateFollowup.errors)); }
const badFollowup = clone(baseFollowup);
delete badFollowup.prediction_outcome.matched_prediction;
if (!validateFollowup(badFollowup)) console.log("PASS reject followup prediction_outcome without matched_prediction");
else { bad++; console.log("FAIL reject followup prediction_outcome without matched_prediction"); }
process.exit(bad ? 1 : 0);
"""


def schema_tests():
    node = shutil.which("node")
    if not node:
        print("SKIP schema checks: Node.js not found")
        skipped.append("schema checks")
        return
    files = [ROOT / "examples" / "loop-card-receipt.json"]
    files += sorted(EXAMPLES.glob("*.json"))
    ajv = os.environ.get("AJV_PATH", "")
    p = subprocess.run([node, "-e", NODE_CHECK, str(ROOT / "receipt.schema.json"), ajv, *map(str, files)],
                       capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    print(out)
    if p.returncode == 3:
        print("SKIP schema checks")
        skipped.append("schema checks")
        return
    check("schema checks", p.returncode == 0)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        lint_tests(tmp)
    schema_tests()
    if failures:
        print("Tests failed: %d" % len(failures))
    elif skipped:
        print("Lint tests passed. Skipped: " + ", ".join(skipped) + ".")
    else:
        print("All tests passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
