# INTEGRATE.md

For agents. Trigger: the user pastes the Loops with Receipts repo link and says "integrate".

This is the same path as Get Started. It installs the kit and turns loop mode on. Installing without turning loop mode on is not a finished Get Started.

1. **Detect the host.** Look for `CLAUDE.md`, `AGENTS.md`, and `.cursor/rules/`. If none exists, plan to create `AGENTS.md`. If the host is unclear, ask.
2. **Check if already on.** If `.loops-with-receipts/loop-mode.json` says `"loop_mode": "on"` and the manifest is present, say loop mode is already on and stop.
3. **Plan.** Run `python3 scripts/loops_mode.py integrate --dry-run` from the kit, with `--project` set to the user's project. Show every file to add or modify. Secret files (`.env`, keys, tokens, credentials) are skipped and listed as skipped.
4. **Ask.** Show that list and wait for an explicit yes. Silence or a general "sounds good" is not a yes.
5. **Install and turn on.** After the yes, run `python3 scripts/loops_mode.py integrate --yes --project <project>`. That command:
   - snapshots each file it will modify, with sha256, under `.loops-with-receipts/snapshot/<timestamp>/`
   - writes `.loops-with-receipts/LOOP-MODE.md`
   - appends the pointer block to each host instruction file
   - creates `receipts/` with `loops.json`, `display.json`, and `receipt.schema.json` (data structure 0.3.0), without overwriting files already there
   - writes `.loops-with-receipts/loop-mode.json` with `"loop_mode": "on"`
   - writes the manifest
   - appends the first install receipt to `receipts/<YYYY-MM>.jsonl`
6. **Confirm.** Run `./verify-install.sh` in the project only if that script is the project's copy. Prefer `python3 scripts/loops_mode.py status --project <project>` from the kit. It must report loop mode on. If the kit is installed but the flag is missing or not on, the check fails.
7. **Tell the user** what changed, where the snapshot is, and: "To go back, say: revert loops with receipts."

Optional step (off by default): after install finishes, offer **Learn from past sessions**. Run `python3 scripts/decision_profile.py preview --project <project>` first so the user sees what will be read, and build the profile only after a separate explicit yes. See [DECISION-PROFILE.md](DECISION-PROFILE.md).

Running integrate again when loop mode is already on changes nothing.
