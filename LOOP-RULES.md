# Loop rules

These rules apply to every loop, whatever its card says.

## Proof

- **No number, no theory.** Measure before you propose a change.
- **Time the whole user action,** from start to finish, not one piece of it.
- **Reproduce a failure before fixing it.** If it does not reproduce, say so.
- **Practice runs and stand-in runs do not count as results.** Only runs of the real thing count.
- **Put the bug back.** For any test written for a bug, put the bug back and confirm the test fails.
- **Decide what gets pruned before seeing any score.** Write the prune rule down first.
- **Compare fairly.** Run before and after in the same batch, next to a control that does not change. If the gain is under 20%, say so plainly.

## Honesty

- **Do not change baselines, thresholds or tests to make anything pass.**
- **A missing record means "no record", never "did not run".**

## Quiet

- **Stay quiet if nothing meaningful changed.** Tell the owner only when a person is needed.

## Done

- **Done means merged and live, not a draft change.** After merge, check that the change is actually live, and record it.
