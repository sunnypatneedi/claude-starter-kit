# Decision profile

The decision profile is an optional, local-only feature in Loops with Receipts. It reads your past local agent sessions (read-only) to learn your visual taste, naming habits, build patterns per product type, and multiple-choice picks.

Loops read `.loops-with-receipts/profile/decision-profile.md` to rank and pre-fill options and to draft in your style. Every predicted pick is labeled **"Predicted from your past picks"** with its confidence and evidence count.

**A prediction is never an approval.** Predictions never count as a yes and never skip approval for anything public, spending, deletes, access changes, or merges.

## Supported sources (all three in v1)

| Source | Default local path | Format and notes |
| --- | --- | --- |
| Claude Code | `~/.claude/projects/<project>/<session-id>.jsonl` (plus `subagents/`; `CLAUDE_CONFIG_DIR` overrides) | JSONL. Choice cards come from `AskUserQuestion`. Claude Code deletes logs after 30 days by default (`cleanupPeriodDays`). |
| Codex CLI | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` and `~/.codex/archived_sessions/` (`CODEX_HOME` overrides) | JSONL. Choice cards come from `request_user_input`. Desktop `request_user_input_async` questions can resolve without you, so they count only if a later user message confirms them. Compressed `.jsonl.zst` files are skipped with a clear note when Python has no stdlib zstd decoder. |
| Cursor desktop | macOS `~/Library/Application Support/Cursor/User/globalStorage/state.vscdb`; Linux `~/.config/Cursor/User/globalStorage/state.vscdb` | SQLite (`cursorDiskKV` / legacy `ItemTable`). Copied to a temp folder first and opened read-only. How Cursor stores structured choice cards is **[unverified]**; the reader parses conversation text turns and fails soft if a schema is unrecognized. |
| Cursor CLI | `~/.cursor/chats/<md5>/<agentId>/store.db` and `~/.cursor/acp-sessions/<id>/store.db` | SQLite (`meta` and `blobs`). Copied to a temp folder first and opened read-only. Structured choice-card storage is **[unverified]**; the reader walks message blobs and fails soft if a format is unrecognized. |
| Kit receipts | `receipts/*.jsonl` in the project | Follow-up `prediction_outcome` records. |

## Privacy and git hygiene

- **Fully local:** Python standard library only. No uploads, no telemetry. The only network request is the optional `gh` or `glab` visibility check when saving skills to a repo with a GitHub or GitLab remote.
- **Opt-in with preview:** off by default during Get Started. You see the exact sources, file counts, date range, and byte size before anything is read, and it runs only after a separate explicit yes.
- **Redaction before write:** secrets (API keys, tokens, passwords, private keys, connection strings), email addresses, and phone numbers are redacted before anything is written. Decisions about family, health, money, or legal matters are dropped completely, keeping only a count.
- **Never committed to git:** building the profile adds `.loops-with-receipts/profile/` to `.git/info/exclude` and checks with `git check-ignore`.
- **User control:** view, edit, or delete at any time. Edits in `edits.jsonl` survive rebuilds.
- **Revert:** reverting loop mode keeps `.loops-with-receipts/profile/` by default and asks explicitly before deleting it (or pass `--delete-profile`).

## Commands

```bash
# Preview local sources (metadata only, reads no message content)
python3 scripts/decision_profile.py preview --project .

# Build the profile after preview and explicit yes
python3 scripts/decision_profile.py build --project .

# Weekly refresh: builds candidate, shows diff/preview, writes only after yes
python3 scripts/decision_profile.py refresh --project .

# View, edit, delete, score, or test a prediction
python3 scripts/decision_profile.py show --project .
python3 scripts/decision_profile.py edit --project . --set-preference taste "Minimal layout, less text"
python3 scripts/decision_profile.py score --project .
python3 scripts/decision_profile.py predict --project . --kind taste --options "Swiss minimal|Heavy gradient" --recommended "Heavy gradient"
python3 scripts/decision_profile.py delete --project .
```

## Weekly refresh cadence (no GitHub Actions)

Register the refresh as a weekly loop in `receipts/loops.json` (cadence `"weekly"`) or run it from your local weekly routine or cron job with `--dry-run` first:

```bash
python3 /path/to/loops-with-receipts/scripts/decision_profile.py refresh --project /path/to/project --dry-run
```

The weekly check builds a candidate profile in memory and prints a preview of new decisions and preference changes. It never writes silently; writing requires your explicit yes (interactive confirmation or re-running with `--yes` after you review the preview). Do not add a GitHub Actions workflow for it.

## Receipt schema (0.4.0, additive)

Receipt schema 0.4.0 adds two optional fields while keeping all 0.3.0 and 0.4.0 records valid:

- `prediction` on a receipt: `decision_kind`, `options`, `predicted_pick`, `confidence`, `evidence_ids`, optional `baseline_pick`, optional `profile_version`.
- `prediction_outcome` on a follow-up record: `actual_pick`, `matched_prediction`, optional `matched_baseline`. Because written receipts are never edited, the real human pick is appended later as a follow-up.

## Domains

Every decision and indexed prompt gets one primary domain and optional secondary domains from [domains.json](domains.json) (see [DOMAINS.md](DOMAINS.md)): Design, Brand, Marketing (with SEO, GEO, AEO), Security, Authentication, Performance, Caching, Evals, Tests, Onboarding, Naming, Pricing, Release, Accessibility, Data, Infrastructure, Copy, Product, and Other. Add your own in `.loops-with-receipts/profile/domains.local.json`.

- Decisions store `domain`, `secondary_domains` and `domain_confidence`. `decision-profile.md` has a **By domain** section.
- `predict --domain Security` uses same-domain evidence first. If that domain has fewer than 3 decisions, it uses all history and labels the result as a fallback.
- `score` reports per-domain held-out accuracy for domains with at least 5 held-out picks, next to the overall bar (10+ points over baseline on 30+ picks).

## Prompts index

```bash
# Preview, then index saved prompts and past user prompts (asks for a yes)
python3 scripts/decision_profile.py prompts --project . --prompts-path /path/to/prompt-library

# Show prompts for one domain
python3 scripts/decision_profile.py prompts-show --project . --domain Security

# List domains, or classify one piece of text
python3 scripts/decision_profile.py domains
python3 scripts/decision_profile.py domains --text "Add a cache with a TTL"
```

The index reads `.claude/commands`, `.cursor/commands`, `.codex/prompts`, sections of `AGENTS.md` and `CLAUDE.md`, any prompt library you point at, and the prompts you typed in Claude Code, Codex and Cursor session history. It writes `.loops-with-receipts/profile/prompts-index.jsonl` and `prompts-index.md`, redacted, with personal-topic prompts dropped, and kept out of git like the rest of the profile. It writes nothing without a yes.

## Correct a domain tag

```bash
python3 scripts/decision_profile.py retag --project . --decision-id <id> --domain Naming
```

The correction is appended to `.loops-with-receipts/profile/edits.jsonl`. It is reapplied on rebuild, and similar questions use it as a user-specific hint.

## Domain floor skills and cold start

See [TASTE-SKILLS.md](TASTE-SKILLS.md).

```bash
python3 scripts/decision_profile.py cold-start --project .
python3 scripts/decision_profile.py reference-add --project . --source reference --domain Design --text "Quiet editorial layout"
python3 scripts/decision_profile.py this-or-that --project . --question "Grid or stack?" --option-a Grid --option-b Stack --pick b
python3 scripts/decision_profile.py skills-draft --project . --domain Design
```

`skills-draft` prints the full skill and the held-out score. It saves only with `--yes`. With no repo, it saves to `.loops-with-receipts/skills/`. Revert keeps those skills unless you delete them yourself.

For `--skill-repo`, GitHub and GitLab visibility is checked with `gh repo view --json visibility` or `glab api`, if the matching CLI is installed and signed in. Private and internal repos are allowed. Public repos are refused. Every fetch and push URL is checked. A local repo with no remote is allowed.

If visibility cannot be checked, the command stops. You can then confirm the repo yourself with `--confirm-private <remote-url>`; the URL must exactly match the remote. Repeat this flag for each unchecked remote. This flag cannot override a repo that is reported as public.

When saving to a git repo, the command requires a clean working tree, creates a new `taste-skills-*` branch, and commits only the approved skills. It never pushes and prints the push command for you to run.

Reference signals use source `reference`, `own-work`, or `stated`. They are stored in `references.jsonl`, stay out of `decisions.jsonl`, and never count toward held-out accuracy. A URL is shown in a preview and is not fetched. Images are described locally. Nothing is uploaded.
