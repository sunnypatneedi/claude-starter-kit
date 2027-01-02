# Principles

## Fix the root cause
Do the hard, right thing. Reject workarounds and fix the root cause.
Caching, timeouts, limits and caps are a crutch until the code is fast.
Exception: safety stops (approval gates, spend caps, runaway-loop limits)
are guardrails, not speed crutches. Keep them.

## Push to the limits of physics on hot paths
On hot paths and at scale, never accept the first working result.
1. Compute the hardware limit: bandwidth, cycles, cores or frame time.
2. Measure where the code is now.
3. Iterate until it is near the limit.
4. Keep only measured gains, with the before and after numbers in a receipt.
Leave cold bug fixes simple.
