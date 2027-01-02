# Release Hardening

Turn a release candidate into a launch candidate with evidence.

## Domain

Release
Secondary: Tests

## Target

Evidence for 100% of the acceptance criteria, then a go or no-go.

## Proof

Evidence for every acceptance criterion, real-device measurements where they apply, and the remaining blockers. After merge, check that the change is live.

## Stop rule

Stop at a go or no-go. A draft change is not done. Done means merged and live.

## Second checker

A reviewer on a different model from the builder checks the evidence for each criterion and the live check.

## Quiet rule

Tell me only when a person is needed. Stay quiet if nothing meaningful changed.

## Steps

1. List the acceptance criteria before starting.
2. Do not add new features. Do not weaken existing safety guards.
3. Make the work in small, reviewable changes.
4. Collect evidence for every criterion and list the blockers.
5. Give a go or no-go.
6. After merge, check the live product and record whether the change is live.
