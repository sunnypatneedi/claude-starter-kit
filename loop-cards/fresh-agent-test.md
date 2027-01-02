# Fresh-Agent Test

Have a new agent with no context try to break the work.

## Domain

Tests

## Target

1 fresh agent with no context tries to break the feature across the main user types and scenarios. Count the bugs it reproduces.

## Proof

Each bug or edge case with the steps to reproduce it, and whether it reproduced.

## Stop rule

Stop when the fresh agent has tried the main paths and edge cases, and every reported bug is marked reproduced or not reproduced. Stop and ask when a fix needs a person's decision.

## Second checker

The fresh agent is the second checker. It runs on a different model from the builder and gets no context from the build.

## Quiet rule

Tell me only when a person is needed. Stay quiet if nothing meaningful changed.

## Steps

1. Give the fresh agent the feature and the user scenarios, and nothing about how it was built.
2. Ask it to use the feature end to end and try to break it.
3. Reproduce each reported bug before fixing it.
4. After fixes, run the fresh agent again on the fixed build.
5. Save a receipt with the bugs found, which ones reproduced, and which are fixed.
