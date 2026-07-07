---
name: commit
description: >
  Stage changes in the target repo and write a clean conventional-commit message.
  Use when the user asks to commit, save work, or "wrap this up" -- not for pushing
  or opening a PR (that needs the github MCP server instead).
---

# Commit workflow

1. Run the relevant test command with `run_command` first. If it fails, stop and
   report the failure -- do not commit broken code.
2. Run `git status` and `git diff` (via `run_command`) to see what's actually changing.
   Do not assume; read the real diff.
3. Stage only the files relevant to this task. Ask before `git add -A`.
4. Write a conventional-commit message: `type(scope): summary`, imperative mood,
   under 72 characters for the summary line. Common types: feat, fix, refactor,
   test, docs, chore.
5. Show the message and the file list to the user, then run the commit via
   `run_command`. This is a write-adjacent action -- the approval prompt from
   tools/safety.py will fire; that is expected, not a failure.
6. After committing, run `git log -1 --stat` to confirm and report the commit hash.
