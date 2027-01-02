# Text into Checks

Turn written rules into checks, and keep only the text that earns its place.

## Domain

Tests
Secondary: Evals

## Target

Review 100% of doc, rule, and skill files.

## Proof

A scorecard from 3 replicates per condition, on clean commits that differ only in the text under test. The prune rule is written down before any run. A blind judge on a different model grades diffs and built output with branch names, commit ids, and notes removed.

## Stop rule

Stop when every condition has 3 replicates and the scorecard is done. List what fails the pre-registered prune rule. Delete nothing without approval.

## Second checker

A blind judge on a different model from the builder grades the results.

## Quiet rule

Tell me only when a person is needed. Stay quiet if nothing meaningful changed.

## Steps

1. List every doc, rule, and skill file with its size. Sort each claim into: restates code or types, can be enforced by a check, or a judgment call.
2. Write the prune rule before running anything.
3. Move rules that can be enforced into types, lints, or tests.
4. Pick 1 or 2 real tasks with a clear rubric. Run 3 fresh replicates per condition.
5. Check which files were actually opened.
6. Report the scorecard and which files fail the prune rule. Turn repeat failures into checks, not new prose.
