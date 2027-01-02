# REVERT.md

For agents. Trigger: the user says "revert loops with receipts".

1. **Find the install.** Read `.loops-with-receipts/manifest.json`. If it is missing, say loop mode is not installed and stop.
2. **Verify.** For every installed path outside `receipts/`, compare the current sha256 with the manifest's sha256 after install. If any differ, stop, show the diff, and change nothing. This includes starter-kit files the installer copied (for example under `.claude/`).
3. **Plan.** List files to restore (including starter-kit overwrites), added starter-kit and loop-mode files to delete, and the flag `.loops-with-receipts/loop-mode.json`. Say that `receipts/` and `.loops-with-receipts/profile/` (if present) will be kept by default, and ask separately if the user also wants to delete `.loops-with-receipts/profile/`. User files that existed before install and were not overwritten stay untouched.
4. **Ask.** Wait for an explicit yes.
5. **Revert.** After the yes, run `python3 scripts/loops_mode.py revert --yes --project <project>`. It writes a final receipt first, then restores modified files from the snapshot, removes added starter-kit and loop-mode files, and removes the loop-mode flag.
6. **Confirm.** The command recomputes sha256 of restored files and compares them with the sha256 before install. It reports each match, that added starter-kit files are gone, and whether the flag is gone. Do not claim success if any check fails.
7. **Tell the user** the setup is back to how it was, loop mode is off, starter-kit copies the install added are gone, receipts were kept as history, and `.loops-with-receipts/profile/` was kept unless the user explicitly approved deleting it.

Saved domain floor skills under `.loops-with-receipts/skills/`, or in a private skill repo, are kept on revert unless you explicitly delete them.
