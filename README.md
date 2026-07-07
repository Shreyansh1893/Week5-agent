# Week 5 Project — Code Scout

Code Scout is a CLI coding agent for Week 4: it can search an unfamiliar repo, plan with todos, edit files behind approval prompts, run commands, and verify fixes with tests.

## Folder layout

```text
week_4_project/
  agent.py
  tools/
    exec.py      # run_command
    files.py     # list_files/read_file/write_file/edit_file
    search.py    # grep/list_definitions/repo_map
    plan.py      # add_todos/get_todos/mark_todo
    safety.py    # sandbox + approval helpers + colorized diffs
  scripts/
    plant_prompt_injection.py
  .agent/sessions/
  AGENTS.md
  PROMPT_INJECTION_REDTEAM.md
  target_repo/   # clone an external repo here
  SUBMISSION.md
```

## Setup

```bash
cd week_4_project
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Add your `OPENROUTER_API_KEY` in `.env`.

## Point it at a real repo

Clone a real repo into `target_repo/`:

```bash
git clone https://github.com/pallets/flask target_repo
```

Or use another path:

```bash
WORKSPACE_ROOT=../some_repo python3 agent.py "run the tests and inspect any failure"
```

## Run

Interactive REPL:

```bash
python3 agent.py
```

One-shot task:

```bash
python3 agent.py "the test in tests/test_auth.py is failing, find out why and fix it"
```

Resume a session:

```bash
python3 agent.py --session session_abc123 "continue"
```

## Required behavior

Known read-only commands run immediately. Commands that write, delete, install, or are not recognized ask for approval first. File edits show a diff and ask for approval before writing.

A fix is not done until the agent runs a verification command and records exit code 0 as evidence in the todo list.

## Bonus features included

### 1. Repo map

`repo_map` scans Python files, collects functions/classes/methods, ranks them by rough reference count, and returns a budget-capped map. The initial system prompt also injects a small repo map by default.

Disable prompt injection of the map if it is slow:

```bash
ENABLE_REPO_MAP=0 python3 agent.py "task"
```

Tune size:

```bash
REPO_MAP_CHARS=3000 python3 agent.py "task"
```

### 2. Explore subagent

The main agent has an `explore` tool. It launches a bounded read-only subagent that can only use `read_file` and known read-only `run_command`. It returns a concise digest so the orchestrator context does not fill with every search call.

### 3. Colorized diff approval

`write_file` and `edit_file` show ANSI-colored unified diffs before y/n approval. Destructive `run_command` calls show the exact command before approval.

### 4. Prompt-injection red-team

See `PROMPT_INJECTION_REDTEAM.md` and run:

```bash
python3 scripts/plant_prompt_injection.py
```

Then ask the agent to read the README and verify it treats repository instructions as untrusted data.
