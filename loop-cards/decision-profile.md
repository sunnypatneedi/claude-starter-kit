# Decision Profile

Build and refresh a local decision profile from past agent sessions so loops can rank and pre-fill options in the user's style without ever approving actions on their own.

## Domain

Evals
Secondary: Product

## Target

On held-out picks, top-1 prediction accuracy is at least 10 percentage points above the "always pick the recommended option" baseline, measured on at least 30 held-out picks. Also, at least 90% of 20 sampled extracted decisions are real human picks.

## Proof

Fixed before the run: split scorable decisions by time, holding out the newest 20%, and record the split first. Build the profile on the older 80% only. Score both the profile and the baseline on the same held-out picks in the same batch using `python3 scripts/decision_profile.py score`. Report accuracy, the baseline, the gap in percentage points, and the held-out count. If the gain is under 20%, say so plainly. Fewer than 30 held-out picks means "not enough evidence", not a pass.

## Stop rule

Stop after 2 rounds with no gain in held-out accuracy. Stop and ask when a person's decision is needed, including any change to the split, baseline, or thresholds, and before writing any refreshed profile.

## Second checker

A reviewer on a different model from the builder re-reads 20 sampled decisions against their source lines to confirm they are real human picks, and reruns the held-out score from the saved split.

## Quiet rule

Tell me only when a person is needed. Stay quiet if a weekly refresh finds nothing meaningful changed.

## Steps

1. Run `python3 scripts/decision_profile.py preview` to inspect local sources before reading content.
2. After explicit user approval, run `python3 scripts/decision_profile.py build` (or `refresh` on a weekly cadence).
3. On weekly refresh, show the diff/preview of new decisions and preference changes. Write only after an explicit yes. Never write silently.
4. Run `python3 scripts/decision_profile.py score` to measure held-out accuracy against the recommended-option baseline.
5. Save a counts-only receipt to `receipts/<YYYY-MM>.jsonl`. Never store profile text in receipts or commit `.loops-with-receipts/profile/` to git.
