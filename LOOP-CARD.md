# Loop card

A loop card is the short plan a loop fills in before it runs. Most loops fail because they leave out a part, not because the agent is weak. The card makes every part required, including when to stay quiet.

## The six fields

Every loop card has these six sections, as level-2 headings:

| Field | What it holds |
| --- | --- |
| Domain | The kind of work, from [domains.json](domains.json). The first line is the primary domain; an optional `Secondary:` line lists others. See [DOMAINS.md](DOMAINS.md). |
| Target | What the loop aims for, as a number. "Verify it works" does not count. |
| Proof | The evidence that counts, fixed before the run. |
| Stop rule | When the loop stops, for example "stop after 2 rounds with no gain". |
| Second checker | Who checks the work, on a different model from the one that built it. |
| Quiet rule | When to report, for example "tell me only when a person is needed". |

A card can add a Steps section. Steps are not required.

## Ready-made loops

| Loop | Use it to |
| --- | --- |
| [Guardrails](loop-cards/guardrails.md) | Turn past bug fixes into checks that catch the same bug again. |
| [10x Hunt](loop-cards/10x-hunt.md) | Find a very large speedup and prove it with measurements. |
| [Slop Audit](loop-cards/slop-audit.md) | Find code that can go, without changing any code. |
| [Text into Checks](loop-cards/text-into-checks.md) | Turn written rules into checks, and keep only the text that earns its place. |
| [Measure First](loop-cards/measure-first.md) | Measure a setup before changing it, then measure again. |
| [Fresh-Agent Test](loop-cards/fresh-agent-test.md) | Have a new agent with no context try to break the work. |
| [Scoreboard First](loop-cards/scoreboard-first.md) | Measure where the time goes before fixing anything. |
| [Release Hardening](loop-cards/release-hardening.md) | Turn a release candidate into a launch candidate with evidence. |
| [Decision Profile](loop-cards/decision-profile.md) | Build and refresh a local decision profile from past sessions and score it on held-out picks. |

## Lint

Check loop cards locally:

```bash
python3 scripts/lint_loop_cards.py
```

With no arguments, it checks every card in `loop-cards/`. You can also pass files or folders.

The lint fails a card when:

- a required section is missing, empty, or a placeholder such as "TBD"
- the Domain names a domain that is not in `domains.json`
- the Target has no number
- the Target or Proof uses a vague check such as "verify it works" or "proceed and verify"
- the Second checker does not name a different model from the builder

It uses only the Python standard library. Run it on your own machine. It is not a CI workflow.

Run the lint's own tests:

```bash
python3 scripts/test_loop_cards.py
```

## Rules for every loop

See [LOOP-RULES.md](LOOP-RULES.md).

## Receipt

When a loop ends, save a receipt. A receipt can record why the loop stopped, who checked it, the control it compared against, and whether the change is merged and live. See [receipt.schema.json](receipt.schema.json) and the [sample receipt](examples/loop-card-receipt.json).
