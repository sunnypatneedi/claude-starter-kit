# Build my taste skills from my past sessions

Paste this into any coding agent (Claude Code, Codex, Cursor, or another). It works from my own history on this machine and saves skills only to my private skill repo, or to the local profile folder if I have no skill repo.

Kit commands below are run from the project, with `scripts/decision_profile.py` from the Loops with Receipts kit.

---

You are going to learn how I make decisions from my past agent sessions, then turn that into short starter skills that any agent can load. Work in this order and stop at every "wait for my yes".

## 0. Ask first
1. Ask me for my private skill repo (a git URL or a local path). If I have none, say the skills will be saved to `.loops-with-receipts/skills/`. If I give a repo, ask for a local clone or path. Check visibility as described in step 7. If it is public, stop and tell me.
2. Ask where my agent history lives if you can't find it. Check these places, and tell me which ones exist:
   - Claude Code: `~/.claude/projects/*/*.jsonl`
   - Codex: `~/.codex/sessions/**/*.jsonl`
   - Cursor: its local chat database (check Cursor's docs for the current path)
   - Any saved prompts: `.claude/commands`, `AGENTS.md`, `CLAUDE.md`, `.cursor/rules`, or a folder I name
3. Show me the list of files you will read, with counts and dates. Wait for my yes.
   - Preview: `python3 scripts/decision_profile.py preview --project .`
   - Build after yes: `python3 scripts/decision_profile.py build --project . --yes`

## 1. Read and extract (read only, nothing leaves this machine)
- Find every decision where I was offered options and picked one: choice cards, numbered options, "A or B" questions, and mock or design sets. For each, record: date, question, options offered, which one the agent recommended, what I picked, whether I skipped, and whether I changed my mind later.
- Count only words I typed. Agent text is context, not a pick.
- Also note plain preferences I stated ("too busy", "simpler", "I like number four").
- Redact secrets, emails, and phone numbers. Drop any decision about family, health, money, or legal matters, and keep only a count of them.
- The kit writes the local profile under `.loops-with-receipts/profile/`, outside git.

## 2. Sort by domain
Tag each decision with one main domain and any secondary ones: Design, Brand, Naming, Copy, Marketing (SEO, GEO, AEO), Product, Pricing, Onboarding, Security, Authentication, Performance, Caching, Data, Infrastructure, Evals, Tests, Release, Accessibility, or Other. Read the question and the options, not just keywords. Give each tag a confidence.
- If a tag is wrong, correct it with `python3 scripts/decision_profile.py retag --project . --decision-id <id> --domain <Domain>`. The correction is stored in `edits.jsonl`, survives a rebuild, and is used as a hint for similar questions.

## 3. Cold start, if history is thin
Run `python3 scripts/decision_profile.py cold-start --project .`
When sessions give fewer than about 30 decisions, or a domain has fewer than 3 picks, ask me for reference material:
- a tasteboard or mood board;
- links or screenshots of work I like;
- my own work I am proud of, such as repos, sites, app screens, or writing;
- names or products I admire;
- short "this or that" picks.

Extract signals from that material and tag each one with a source of `reference`, `own-work`, or `stated`. Keep them separate from real picks:
`python3 scripts/decision_profile.py reference-add --project . --source reference --domain Design --text "..."`

These signals can seed the skills, but they never count toward held-out accuracy.

Reading a URL is opt-in. Show the URL in a preview first, and record it only after my yes. Do not fetch it unless I say yes. Images are described locally by the agent running the kit. Nothing is uploaded.

Offer an optional quick this-or-that round. Those answers are real picks:
`python3 scripts/decision_profile.py this-or-that --project . --question "..." --option-a "..." --option-b "..." --pick a`

## 4. Find the patterns
For each domain, list what I consistently pick and what I reject, with an evidence count and example rows. Call it a strong signal only with 3 or more picks. Mark anything guessed as a guess. Never invent a pick.

## 5. Test before trusting it
Hold out my newest 20% of picks. Using only the older picks, predict each held-out pick. Compare against a baseline of "always pick the agent's recommended option". Report both numbers.
`python3 scripts/decision_profile.py score --project .`
A domain skill counts as proven only if it beats the baseline by 10 or more points on 30 or more picks. Otherwise label it "draft, not yet proven". Don't tune until it passes. Reference signals never count toward this score.

## 6. Draft one skill per domain with enough evidence
Offer a skill once a domain has at least 3 strong picks:
`python3 scripts/decision_profile.py skills-draft --project . --domain Design`

Use the standard skill format: a folder per skill containing `SKILL.md`, with YAML frontmatter (`name`, and a `description` that says when to load it), then a short body:
- **In one screen:** my strong preferences, as plain bullets.
- **Avoid:** what I reject.
- **Starting defaults:** concrete defaults to begin from, not rigid rules. Say "push past these when the work calls for it".
- **How to present options:** how many, in what format, and whether to recommend one.
- **Still open:** things the evidence doesn't settle.
- **Evidence:** counts and dates only. No private text.

Keep each skill under about one page. Name them `<domain>-floor`, for example `design-floor` or `naming-floor`.

## 7. Show me, then save
Show me each skill's full text and its held-out score. Wait for my yes on each one. Then save:
`python3 scripts/decision_profile.py skills-draft --project . --domain Design --skill-repo /path/to/private-skill-repo --yes`
If I have no skill repo, omit `--skill-repo` and save to `.loops-with-receipts/skills/`.
For a GitHub or GitLab remote, the command checks visibility with `gh repo view --json visibility` or `glab api`, if that CLI is installed and signed in. Private and internal repos are allowed. Public repos are refused, even with a confirmation flag. A local repo with no remote is allowed.
If visibility cannot be checked (no CLI, not signed in, offline, or another host), stop and ask me. Only after I confirm the repo is private, add `--confirm-private <remote-url>`. The URL must exactly match the remote. Repeat the flag for each remote that needs confirmation.
Never write to a public repo. Never put `decisions.jsonl` or raw session text in the repo.
After my yes, the command creates a new branch in the skill repo and commits only the approved skills there. The repo must have no uncommitted changes. Show me the diff. The command never pushes; it prints the push command. Push or open a pull request only after a separate yes.

## 8. Make them load everywhere
Tell me the exact command to link the skill folders into each agent I use. Check each tool's current docs for its skill folder. For example, Claude Code often uses `~/.claude/skills/`. Cursor and Codex skill folders are whatever those tools document now. Print the commands. Run them only after my yes.

## 9. Keep it fresh
Offer a weekly refresh. It re-reads new sessions, shows me what changed in each skill, and saves only after my yes. Reply only when something changed; otherwise stay quiet.
`python3 scripts/decision_profile.py refresh --project . --dry-run`

## 10. Revert
Reverting loop mode keeps saved skills unless I explicitly delete them. It also keeps the local profile unless I approve deleting it.

## 11. Receipt
End with a short receipt: sources read (counts), decisions found per domain, reference signals kept separate, held-out score against baseline, the skills saved, and anything you could not verify.
