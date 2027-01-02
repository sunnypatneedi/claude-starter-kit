# Slop Audit

Find code that can go, without changing any code.

## Domain

Product
Secondary: Tests

## Target

Read 100% of source and test files, with no sampling.

## Proof

For each finding: the type of slop, where it is, how many lines can go, and the risk. A challenger must try to prove the code is needed. Hidden canary codes placed in the reading bundles show that the readers opened them.

## Stop rule

Stop after one full pass and the challenger review. Make no code changes.

## Second checker

A challenger on a different model from the readers tries to prove each finding is needed. It checks imports, config, entry points, build scripts, dynamic loading, and anything other people install or fork.

## Quiet rule

Tell me only when a person is needed. Stay quiet if nothing meaningful changed.

## Steps

1. Build a catalog of slop: tests that can't fail, wrappers that do nothing, comments that repeat the code, unused legacy support, handling for cases that can't happen, and the same logic written more than once.
2. Split the files into reading bundles and put a hidden canary code in each bundle.
3. Read every file in full against the catalog. A bundle counts as read only if its report returns the canary code.
4. Give every finding to a challenger.
5. Merge duplicates so each line is counted once.
6. Report the findings, the lines that can go, the risk of each group, and any real bugs. Change no code.
