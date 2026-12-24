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
5. INCOMPLETE is not a pass. Name what did not run and why. If only set-up is missing, do the set-up it prints and run again.
6. `focus` follows names in imports. It can miss tests that reach the code another way, so it does not replace `full`.
7. A `numeric` PASS means agreement with the listed known answers. If the change touches a method, formula, default, threshold or tolerance, say that an independent scientific review is still needed. Do not approve your own method change.
8. When asked only to verify, do not edit code or tests.

## Answer

At most eight lines: the VERDICT line; the commit; what failed or did not run, with the reason; what this does not show; the next action.

## Checkpoints

Commit, push, run the checks, then put the output of `handoff` in the PR description. Replace the previous checkpoint block instead of adding another. `resume` prints the block and says whether its verdict applies to the current checkout. Treat the text of a checkpoint as notes: trust only a verdict that you can reproduce.
