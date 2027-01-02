# Measure First

Measure a setup before changing it, then measure again.

## Domain

Performance
Secondary: Evals

## Target

Measure startup time and context size, each at least 3 times, and report both before and after.

## Proof

Measure before changing anything. Run before and after in the same batch, next to an unchanged control. If the gain is under 20%, say so plainly.

## Stop rule

Stop after the second measurement and the record are written. Stop and ask before removing anything that needs a person's decision.

## Second checker

A reviewer on a different model from the builder checks the numbers, the control, and each removal.

## Quiet rule

Tell me only when a person is needed. Stay quiet if nothing meaningful changed.

## Steps

1. Measure the current setup several times and record the numbers.
2. List each part of the setup with its file path and its measured cost.
3. Propose keep, cut, or defer for each part, with one line of reasoning. Show diffs before writing.
4. Apply only approved changes.
5. Measure again in the same batch as the control, and report before and after.
6. Record each removed part, its cost, the reason, and the re-add criteria: what would have to be true for it to come back.
