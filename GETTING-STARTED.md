# Getting Started

Get Started installs Loops with Receipts in your project and turns loop mode on.

Loop mode is on only when `.loops-with-receipts/loop-mode.json` exists and says `"loop_mode": "on"`. Copying files without that flag does not finish Get Started.

## 1. Get the kit

Download this repository to a folder outside your project, for example `/tmp/loops-with-receipts`.

## 2. Run Get Started in your project

From your project folder:

```bash
/tmp/loops-with-receipts/get-started.sh
```

The script shows the plan: which files it will add or change, the snapshot, the on flag, and `receipts/`. It waits for you to type `yes`.

If you already reviewed the plan and want to approve it in the same command:

```bash
/tmp/loops-with-receipts/get-started.sh --yes
```

You can also paste the repo link to your agent and say "integrate". The agent follows [INTEGRATE.md](INTEGRATE.md), which runs the same steps and also ends with loop mode on.

`install.sh` still copies the older starter-kit files into `.claude/`. At the end it runs this same Get Started step, so that path also ends with loop mode on.

## 3. Check

```bash
/tmp/loops-with-receipts/verify-install.sh
```

Run that from your project folder. It passes only when loop mode is on and the first receipt is present. It fails if the kit is installed but loop mode is off.

## 4. What you should see

- `.loops-with-receipts/loop-mode.json` with `"loop_mode": "on"`
- `.loops-with-receipts/LOOP-MODE.md`
- a short pointer in `CLAUDE.md`, `AGENTS.md`, or `.cursor/rules/`
- `receipts/` with the first install receipt
- a snapshot under `.loops-with-receipts/snapshot/`

## Optional: learn from past sessions

After Get Started turns loop mode on, you can opt in to building a local decision profile from your Claude Code, Codex, and Cursor sessions. It previews what will be read first and asks for a separate yes. Pass `--learn-sessions` to `get-started.sh` or run `python3 scripts/decision_profile.py build`. See [DECISION-PROFILE.md](DECISION-PROFILE.md) and [TASTE-SKILLS.md](TASTE-SKILLS.md).

## 5. Go back

Say "revert loops with receipts", or run:

```bash
python3 /tmp/loops-with-receipts/scripts/loops_mode.py revert
```

Revert asks for a yes, restores files that were changed, removes starter-kit files the install added (for example under `.claude/`), restores any file the install overwrote, removes the loop-mode flag, keeps `receipts/` as history, and keeps `.loops-with-receipts/profile/` by default (asking before deleting it). User files that already existed and were not overwritten stay untouched. If an added file was edited after install, revert refuses and shows the diff. See [REVERT.md](REVERT.md).

Running Get Started again when loop mode is already on changes nothing.
