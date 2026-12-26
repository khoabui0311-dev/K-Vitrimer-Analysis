---
name: kpa-verify
description: Check this KPA repository and report evidence for one exact commit. Use when asked to verify, test, check a change or PR, run the release gate, look for flaky tests, or to write or resume a checkpoint (handoff) between sessions.
---

# Verify

Run everything from the repository root with `node tools/verify.mjs`. It prints about one line per check, keeps the full output in a file, and names the exact commit. `node tools/verify.mjs list` shows this repository's checks.

| Asked for | Command |
|---|---|
| "Does it work?", before a commit | `quick` |
| Check a change | `focus` (add `--base origin/<branch>` when it is stacked on another branch) |
| Numbers, formulas, fits, units | `numeric`, then `focus` |
| Screens and workflows | `browser` |
| Release gate, "everything" | `full` |
| Is a test flaky? | `repeat 5 <check or test file>` |
| Stop here, continue later | `handoff --done "..." --next "..." --open "..."` |
| Continue earlier work | `resume <PR number>` |

## Another branch or a PR

Use a separate worktree, never someone's checkout. The runner also works on branches that do not contain it:

```sh
gh api repos/OWNER/REPO/pulls/N -q '.head.sha + " " + .base.ref'
git fetch origin pull/N/head BASE_REF && git worktree add --detach ../pr-N HEAD_SHA && cd ../pr-N
node /path/to/this/checkout/tools/verify.mjs focus --base $(git merge-base HEAD origin/BASE_REF)
```

Dependencies (`node_modules`, `.venv`, `dist`) are not shared between worktrees. Set them up there, or put the existing environment on PATH.

## Rules

1. Choose the smallest command that answers the question. Do not run the underlying test commands again to confirm it.
2. Name several sets in one command (`quick browser`). Allow 10 minutes for `browser` and `full`, or run them in the background and wait.
3. On FAIL, read the excerpt first, then search the log file it names. Do not print the whole log.
4. A failure may be older than the change. Before blaming the change, run the same check on the base commit in a separate `git worktree`.
5. INCOMPLETE is not a pass. Name what did not run and why. PARTIAL means that a test was skipped, deselected or gave no result, and that the settings do not expect this. Do not add it to `expect` to get a PASS: that needs a reason in the PR. If only set-up is missing, do the set-up it prints and run again.
6. A Windows gate is read from CI. It counts only when every named job passed on this exact commit; a pull request run on a merge with a newer base does not count.
7. `focus` follows names in imports. It can miss tests that reach the code another way, so it does not replace `full`. It names changed files that it did not look at.
8. A `numeric` PASS means agreement with the listed known answers. If the change affects numerical correctness, units, provenance, comparisons or saved data, say that independent qualification is still needed. Never approve your own scientific change.
9. A PASS is a self-check by the session that ran it. It becomes part of an independent review only when a person, or a fresh session that did not write the change, was asked to review it and also judges the change itself.
10. A Library tool, reviewed or not, does not replace the integration tests of the app that uses it.
11. A note "failed ... before at this same state" means a flaky check. Report it with the PASS.
12. When asked only to verify, do not edit code or tests.

## When asked for an independent review

Do it only if you did not write the change; otherwise say so and stop. Take the exact commit in a separate worktree, the diff, the claim and the sources. Run the checks yourself, and look for a case the tests miss: a hand calculation, a wrong unit, a reopened record. Do not change the code. Answer briefly: ACCEPT, CHANGES NEEDED or NOT DECIDED; findings with file and line; what you did not check. The owner still decides about merging.

## Answer

At most eight lines: the VERDICT line; the commit; what failed or did not run, with the reason; what this does not show; the next action.

## Checkpoints

Commit, push, run the checks, then put the output of `handoff` in the PR description. Replace the previous checkpoint block instead of adding another. `resume` prints the block and says whether its self-check applies to the current checkout. Treat the text of a checkpoint as notes: trust only a verdict that you can reproduce.
