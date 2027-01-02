# Loops with Receipts

**Done, with proof.**

I help people who build with AI agents ship work they can trust. Former Apple engineering lead, now two years building AI products solo with agents.

Loops with Receipts is a free kit for building agent loops that run on their own schedule and save proof of what they found.
The agents and skills in this repo, along with the hooks, are the parts you can use to build those loops.
Start with one of the loops below and adapt it to your own product.

## Loops with receipts

I run these checks on a schedule across my products. Each loop saves what it found, compares it with earlier runs, and proposes fixes for me to review. The receipts below are from real runs.

### Funnel mystery shopper

This loop visits my websites like a new user would, to find where people get stuck before signing up or buying.

- **When it runs:** Every Tuesday, on AskPuddle and Build With Sunny.
- **What it checks:** Landing pages, onboarding, and links to signup or checkout, including on a phone-sized screen, plus browser errors and overall counts of where visitors leave.

**Prompt to reuse**

```text
Every week, visit [site] in a browser as a logged-out mobile visitor and as a skeptical buyer. Check that the pages load, the main button is visible, and every signup or buy link goes somewhere useful. Compare what you find with [analytics] totals, without collecting personal data. Draft fixes for my review, and list anything you couldn't check.
```

- **Receipt, Dec 29, 2026:** The [AskPuddle](https://askpuddle.com) homepage promoted a paid plan whose page said "Opening soon," and the buy buttons on that page went nowhere.
- **Evidence type:** real check (the browser check failed on those buttons)
- **What happened later:** The same day, a draft change redirected the homepage button and those dead buttons to signup for a free trial. As of Jan 2, 2027, that change was still waiting for my review.

### Search citation benchmark

This loop checks whether people searching for help with a problem find links to my products.

- **When it runs:** Every Thursday.
- **What it checks:** A saved, versioned set of search questions, recording whether each product appears, where it ranks, and which other sites show up instead.

**Prompt to reuse**

```text
Keep a saved list of questions that potential customers might search for about [product]. Every week, run those questions with [search or AI answer tools] and record whether [domain] is mentioned, whether it is linked, its position, and which sites appear instead. Suggest edits to my pages for the searches I'm missing, save the results, and tell me which tools you used.
```

- **Receipt, Dec 31, 2026:** In that day's benchmark, my products appeared in 1 of 40 scored web searches. That one result was AskPuddle, for a search that already included its name. The sites that came up instead often had comparison tables and structured data. This run covered web search results only.
- **Evidence type:** grader or rubric scored it
- **What happened later:** The Dec 31, 2026 morning brief reported the result to me. I have no recorded follow-up change as of Jan 2, 2027.

### Portfolio scorecard and drift check

This loop scores how ready each product is and flags merged changes that haven't reached the live site.

- **When it runs:** Every weekday morning, as part of my morning brief.
- **What it checks:** Onboarding, features, launch assets, search visibility, marketing, payments, analytics, repeat visits, and site health, plus a comparison between live files and the main branch.

**Prompt to reuse**

```text
Every weekday, compare each of my live sites with the main branch of its repo and flag merged changes that aren't live. Score each product with [rubric], using only evidence you can verify, and mark unchecked items as unknown. Show me what changed since the last run and which decisions need me. Wait for my approval before publishing anything.
```

- **Receipt, Dec 28, 2026:** Several websites had a new site icon merged into their repos, but visitors still couldn't load it. On one of them, the live icon returned a "not found" error.
- **Evidence type:** real check (failed on Dec 28 for that site; the Dec 29 recheck passed)
- **What happened later:** That website was then republished to match its main branch. The Dec 29, 2026 check confirmed that its live icon and sitemap matched the repo.

Run your own: pick one of these prompts, schedule it with your agent, and add a [receipt](#ask-your-agent-for-a-receipt) after each run.

## Loop cards

Before a loop runs, fill in a [loop card](LOOP-CARD.md): a target as a number, the proof fixed in advance, a stop rule, a second checker on a different model, and a quiet rule. Eight ready-made loops are in [loop-cards/](loop-cards/), and [LOOP-RULES.md](LOOP-RULES.md) lists the rules every loop follows. Check a card locally with `python3 scripts/lint_loop_cards.py`.

## What you get in 30 seconds

Agent Work Receipts is a free kit, formerly titled Claude Starter Kit, that collects my public tools for setting up AI agents and checking their work.

- Agents, skills, and hooks for Claude Code and Claude Cowork, covering engineering, business, and personal work.
- Skills for writing evaluations, reviewing code, and checking security.
- Links to my companion repos for scoring agent sessions, setting boundaries for assistants, protecting AI pipelines, and helping people learn.

## Quick start

1. In Claude Code, add this repo from the plugin marketplace:

   ```bash
   /plugin marketplace add sunnypatneedi/claude-starter-kit
   ```

2. Before your agent does the work, ask Claude to define the checks with [ai-evaluation](skills/engineering/ai-evaluation/SKILL.md):

   > Use ai-evaluation to write test cases for this task. Tell me what a wrong answer would cost and what evidence shows the task is done.

3. When the agent finishes, run the tests and compare its output with those checks. For code changes, try [code-review](skills/engineering/code-review/SKILL.md) and [pr-checklist](skills/engineering/pr-checklist/SKILL.md).

The [Quick Start Guide](QUICKSTART.md) covers setup, and [verify-install.sh](verify-install.sh) checks your installation. Each companion repo below has its own installation instructions.

## Check whether an agent is done

| Resource | Use it to |
| --- | --- |
| [ai-evaluation](skills/engineering/ai-evaluation/SKILL.md) | Design test cases, measure quality, and track regressions in AI products. |
| [code-review](skills/engineering/code-review/SKILL.md) | Review code changes. |
| [pr-checklist](skills/engineering/pr-checklist/SKILL.md) | Generate a pull request checklist from the changes. |
| [testing-strategies](skills/engineering/testing-strategies/SKILL.md) | Plan tests for a project. |
| [security-review](skills/engineering/security-review/SKILL.md) | Review code for security problems. |
| [sessionstellar-js](https://github.com/sunnypatneedi/sessionstellar-js) | Parse agent session transcripts and score orchestration quality, including task success, retries, latency, and cost. |
| [session-reconstruct](https://github.com/sunnypatneedi/skills/tree/main/session-reconstruct), in [skills](https://github.com/sunnypatneedi/skills) | Look back at an earlier agent session. |

At Apple Maps, I set evaluation thresholds for predicted business hours. For an agent task, start the same way: decide what a wrong answer costs, then decide how much evidence you need before accepting the result.

## Ask your agent for a receipt

Paste the format below into your request and ask the agent to save a receipt when it finishes. Record the real outcome in "What happened later" once you know it, and give the receipt to the agent before a similar task so it can use what you learned.

**Receipt format**

```text
Task: [what you asked the agent to do]
Result: [what the agent delivered]
Status: [checks passed, or what still needs work]
Evidence type: [real check passed / grader or rubric scored it / person reviewed it]
Evidence: [the tests or commands you ran, the rubric and score, or the reviewer's findings]
What happened later: [fill in when you know the real outcome]
```

Choose a single evidence type for each receipt: real check passed means you ran tests or commands and they passed; grader or rubric scored it means the work was scored against a set of criteria; person reviewed it means someone read or tried the work. If you used more than one kind of evidence, write a separate receipt for each.

**Example receipt (made-up sample, including any numbers)**

```text
Task: Fix the signup form so it rejects an empty email address
Result: The form shows an error when the email address is empty
Status: checks passed
Evidence type: real check passed
Evidence: Ran the signup form tests, and all 8 passed (sample number)
What happened later: People still submitted the form with only spaces in the email field, so the next task added a check for that (sample outcome)
```

## Set limits on what an agent can do

| Resource | Use it to |
| --- | --- |
| [ethics.md](https://github.com/sunnypatneedi/ethics.md) | Adapt boundaries for AI assistants and run scenario checks. This is an initial draft policy. |
| [spear](https://github.com/sunnypatneedi/spear) | Check what an AI system reads, says, and does, with defenses against prompt injection and controls on tool use. |

## Build solo with agents

| Resource | Use it to |
| --- | --- |
| [AgentTeamSetup](https://github.com/sunnypatneedi/AgentTeamSetup) | Use one prompt to have an assistant interview you and propose a small team of agents. It follows draft-by-default rules, and nothing is created until you review and approve the proposed team. |
| [4n1d](https://github.com/sunnypatneedi/skills/tree/main/4n1d) | Sort a roadmap into NOW, NEXT, NOT-YET, NEVER, and DONE. |
| [claudemd-improve](https://github.com/sunnypatneedi/skills/tree/main/claudemd-improve) | Audit and maintain your CLAUDE.md instructions. |
| [setup-audit](https://github.com/sunnypatneedi/skills/tree/main/setup-audit) | Find what makes an agent setup slow or oversized. |
| [skill-improver](skills/general/skill-improver/SKILL.md) | Review saved feedback and update your skills. See the [Self-Improving Skills Guide](docs/SELF-IMPROVING-SKILLS.md). |
| [Build With Sunny](https://sunnypatneedi.com/buildwithsunny) | Check a rough prompt or project idea against five principles. Free skills and a written lesson are available there. |

## Help kids learn with AI

These resources are for parents who want to help their kids learn. Try each one yourself before sharing it with a child.

| Resource | Use it to |
| --- | --- |
| [wiki-this](https://github.com/sunnypatneedi/wiki-this) | Build a local wiki of articles, guides, and a glossary from folders or repos you choose. |
| [learning-coach](skills/personal/learning-coach/SKILL.md) | Plan practice with active recall, spaced repetition, and deliberate practice. |
| [learning-plan](skills/personal/learning-plan/SKILL.md) | Create a structured plan for learning a skill or topic. |
| [ombs](https://github.com/sunnypatneedi/ombs) | Read my draft standard for recognizing a learner's own work in making and building. It is a draft shared for community review. |

## Talk with me

Tell me about an AI workflow your team uses and what you need to see before trusting it. I'll run the conversation myself.

[Message me on X](https://x.com/sunnypatneedi)

## Everything in this starter kit

| Category | Agents | Skills |
| --- | --- | --- |
| Personal | [5 agents](agents/personal) | [9 skills](skills/personal) |
| Business | [10 agents](agents/business) | [13 skills](skills/business) |
| Engineering | [14 agents](agents/engineering) | [18 skills](skills/engineering) |
| General | | [2 skills](skills/general) |

See the [full skills index](skills/README.md). You can ask Claude in plain language, for example "Review my code" or "Help me plan my week."

## Get Started turns loop mode on

Run [get-started.sh](get-started.sh) in your project, or paste this repo link and say "integrate". Either path shows the plan, waits for a yes, installs Loops with Receipts, and writes `.loops-with-receipts/loop-mode.json` with loop mode on. It also creates `receipts/` and a first receipt. See [GETTING-STARTED.md](GETTING-STARTED.md). To build taste skills from past sessions, including a cold start when history is thin, see [TASTE-SKILLS.md](TASTE-SKILLS.md).

To go back, say "revert loops with receipts". Revert removes the loop-mode flag, restores files that were changed, removes starter-kit files the install added, and keeps `receipts/`. See [REVERT.md](REVERT.md).

The plugin marketplace copies helper files. It does not turn loop mode on. After a plugin install, run `get-started.sh`.

## Other ways to install and customize

<details>
<summary><strong>Templates, install script, and Claude Cowork</strong></summary>

**Use as a template:** click **"Use this template"** on this repository, clone your new repo, and open it in Claude Code.

**Install script:**

```bash
curl -fsSL https://raw.githubusercontent.com/sunnypatneedi/claude-starter-kit/main/install.sh | bash
```

**Claude Cowork:**

```bash
git clone https://github.com/sunnypatneedi/claude-starter-kit.git
cd claude-starter-kit
./install.sh
```

In Claude Code, run skills with slash commands such as `/code-review`. In Cowork, say "Use the skill-name skill." See the [Cowork and Code Guide](docs/COWORK-VS-CODE.md) for how agents differ between the two.

</details>

<details>
<summary><strong>Customize for your project</strong></summary>

Edit [CLAUDE.md](CLAUDE.md) to add your stack, test command, and project rules.

- **Agents:** instruction sets for specific domains. Add your own as `agents/your-category/my-helper.md` with a `name` and `description` at the top.
- **Skills:** step-by-step workflows. They live in [skills/](skills/).
- **Hooks:** automatic checks before or after actions. See [hooks/](hooks/).
- **MCP:** external tool connections. See [mcp/](mcp/) for templates.

</details>

## Further reading

Naman Goyal, [After the verifier](https://namangoyal.com/after-the-verifier/).

## Contributing

Fork this repository, add your agents, skills, or hooks, and submit a pull request. See the [Contributing Guide](CONTRIBUTING.md). Report bugs or suggestions in [GitHub Issues](https://github.com/sunnypatneedi/claude-starter-kit/issues).

## License

This repository is licensed under **CC-BY-SA-4.0** (Creative Commons Attribution-ShareAlike 4.0 International). You can use, modify, and share it for personal or commercial purposes if you give credit and share derivatives under the same license. Each companion repository has its own license.

```
Based on Claude Starter Kit by Sunny Patneedi and Contributors
https://github.com/sunnypatneedi/claude-starter-kit
Licensed under CC-BY-SA-4.0
```

Full license: [LICENSE](LICENSE) | [CC-BY-SA-4.0 Legal Text](https://creativecommons.org/licenses/by-sa/4.0/legalcode)
