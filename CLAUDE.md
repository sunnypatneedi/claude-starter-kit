# CLAUDE.md

This file tells Claude how to work on your project. Edit the sections below to customize.

## My Project

**Name**: _Your project name_
**What it does**: _One sentence description_
**Tech stack**: _e.g., React, Node.js, Python, etc._

## Available Helpers

Ask Claude to use these when relevant:

| Category | Helpers | When to use |
|----------|---------|-------------|
| Personal | `productivity-coach` `writing-coach` `learning-coach` | Planning, writing, learning new skills |
| Business | `sales-strategist` `pitch-coach` `hiring-expert` | Sales, fundraising, recruiting |
| Content | `content-strategist` `copywriter` `ugc-creator` | Marketing content, social media |
| Code | `code-architect` `debugging-expert` `code-reviewer` | Architecture, bugs, code quality |
| Ops | `security-reviewer` `performance-optimizer` `devops-engineer` | Security, speed, deployment |

**Tip**: Run 2-3 helpers in parallel for complex tasks.

## Quick Commands

```
/daily-plan       → Plan your day
/weekly-review    → Weekly reflection
/code-review      → Review code changes
/systems-decompose → Break down a feature before building
```

## My Rules

_Add project-specific rules Claude should follow:_

1. _e.g., Always use TypeScript_
2. _e.g., Run tests before committing_
3. _e.g., Never commit secrets_

## Project Structure

```
_Add your project structure:_

src/           → Source code
tests/         → Test files
docs/          → Documentation
```

## Commands

```bash
# Development
npm run dev

# Testing
npm test

# Build
npm run build
```

## Key Files

_List important files Claude should know about:_

- `src/index.ts` → _Main entry point_
- `package.json` → _Dependencies_

## Notes

_Any other context that helps Claude help you:_

- _e.g., We use Tailwind for styling_
- _e.g., API is in /api folder_

---

**Delete the placeholder text** and add your own project details.

## Loop mode

Loop mode is on only after Get Started writes `.loops-with-receipts/loop-mode.json` with `"loop_mode": "on"`. If that flag is missing, run `get-started.sh` or say "integrate". Follow `.loops-with-receipts/LOOP-MODE.md` while loop mode is on. To leave, say "revert loops with receipts".
