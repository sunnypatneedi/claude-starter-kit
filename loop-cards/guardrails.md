# Guardrails

Turn past bug fixes into checks that catch the same bug if it comes back.

## Domain

Tests
Secondary: Security

## Target

Checks that catch at least 90% of past breakages. List every miss.

## Proof

For each check, put the bug back on its own. The check must fail before the fix and pass after it. Record the count caught out of the total, and the list of misses.

## Stop rule

Stop when every past bug fix has been tried and the count is recorded. Stop and ask when a check needs a person's decision.

## Second checker

A reviewer on a different model from the builder puts a sample of the bugs back and confirms each check fails.

## Quiet rule

Tell me only when a person is needed. Stay quiet if nothing meaningful changed.

## Steps

1. List past bug fixes from the repo history and issue tracker.
2. For each bug, add the simplest check that would have caught it. Try types first, then lint, then a test.
3. Put the bug back alone and run the check. Keep the check only if it fails with the bug and passes without it.
4. Repeat until the checks catch the target share of past breakages, then list the misses.
5. Run the checks locally, for example in a pre-commit hook. Do not add a CI workflow for them.
6. Save a receipt with the count, the misses, and the checker result.
