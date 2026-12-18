---
description: Build one step of docs/BUILD_PLAN.md end to end (implement, test, gate, report, commit)
argument-hint: <step number 1-8>
---

Build **step $ARGUMENTS** of BusTruth.

1. Read `CLAUDE.md`, `PROGRESS.md`, and the "Step $ARGUMENTS" section of `docs/BUILD_PLAN.md`.
   Then read every doc that section points to (METHODOLOGY / API / SIMULATOR / FRONTEND /
   DATA_MODEL). If an earlier step isn't ticked in PROGRESS.md, stop and tell me.
2. Restate the goal and the "done when" list in 2–3 lines. List the files you'll touch.
3. Implement only this step. Keep existing stub signatures. Follow every hard rule in CLAUDE.md.
4. Write the tests the step lists.
5. Run `make gate`, then `make up` and the step's "done when" checks. Paste the real outputs
   (summaries, row counts, curl results). If something fails, fix it. Don't hand-wave.
6. Write `docs/reports/STEP-$ARGUMENTS.md` with these sections: Built · Deviations from docs (and why)
   · Known gaps · Gate output · Real numbers. Tick `PROGRESS.md` and fill the real-numbers table
   where relevant.
7. Commit with the message given in BUILD_PLAN for this step.
8. Stop. Summarise in ≤ 8 lines and wait for me.
