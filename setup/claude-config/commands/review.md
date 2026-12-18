---
description: Review the current step's diff against the specs using the spec-reviewer agent
argument-hint: [step number]
---

Use the `spec-reviewer` subagent to review `git diff HEAD~1` (or the uncommitted changes, if
there are any) for step $ARGUMENTS against CLAUDE.md and the docs that step references.
Show me its findings ranked by severity. Don't apply fixes until I approve them.
