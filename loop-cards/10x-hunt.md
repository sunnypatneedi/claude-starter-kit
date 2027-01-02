# 10x Hunt

Look for a very large speedup and prove it with measurements.

## Domain

Performance

## Target

A speedup of 10x or more on the whole user action.

## Proof

No number, no theory. Measure what happens today before proposing anything. Time the whole user action, from start to finish, not one piece of it. Run before and after in the same batch, next to an unchanged control. Test bad conditions too: large accounts, slow networks, old devices, a dropped connection.

## Stop rule

Stop after 2 rounds with no gain. Stop and ask when a fix needs a person's decision.

## Second checker

A tester on a different model from the builder checks each win and looks for bugs the builder missed.

## Quiet rule

Tell me only when a person is needed. Stay quiet if nothing meaningful changed.

## Steps

1. Measure the whole user action today and record the numbers.
2. Hunt for wins across startup, rendering, network, database, memory, and background work.
3. Build each likely win on its own branch and measure before and after.
4. Have the tester check each win. Keep only measured gains.
5. Draft changes for review. Do not merge without approval.
6. Save a receipt with before and after numbers, the control, and the stop reason.
