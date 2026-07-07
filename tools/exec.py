"""run_command tool: safe-ish shell access for Code Scout."""

from __future__ import annotations

import subprocess

from .safety import WORKSPACE_ROOT, approve_action, is_within_path, paths_within_sandbox

TIMEOUT_DEFAULT = 10
MAX_OUTPUT_CHARS = 8_000

READ_ONLY_PREFIXES = (
    "grep", "find", "ls", "cat", "head", "tail", "wc",
    "git log", "git diff", "git status", "git blame", "git show",
    "pytest", "python -m pytest", "python3 -m pytest",
    "ruff", "flake8", "mypy",
)

DESTRUCTIVE_PATTERNS = (
    "rm ", "mv ", ">", ">>", "git commit", "git push", "git checkout --",
    "pip install", "npm install", "curl ", "sudo ", "chmod ", "python -c", "python3 -c",
)


def classify_command(command: str) -> str:
    """Return 'read_only' for known-safe commands, otherwise 'ask'."""
    lowered = command.strip().lower()
    for pattern in DESTRUCTIVE_PATTERNS:
        if pattern in lowered:
            return "ask"
    for prefix in READ_ONLY_PREFIXES:
        prefix = prefix.lower()
        if lowered == prefix or lowered.startswith(prefix + " "):
            return "read_only"
    return "ask"


def truncate_output(text: str | None) -> tuple[str, bool]:
    if not text:
        return "", False
    if len(text) <= MAX_OUTPUT_CHARS:
        return text, False
    return text[:MAX_OUTPUT_CHARS] + "\n...[truncated]...", True


def run_command(command: str, timeout: int = TIMEOUT_DEFAULT, cwd: str = WORKSPACE_ROOT) -> dict:
    """Run a shell command in the workspace with path checks and approval gates."""
    if not is_within_path(cwd, WORKSPACE_ROOT):
        return {"error": "blocked: cwd is outside the workspace"}

    if not paths_within_sandbox(command, cwd=cwd):
        return {"error": "blocked: command references a path outside the workspace"}

    command_type = classify_command(command)
    if command_type != "read_only":
        approved = approve_action(
            "The agent wants to run a command that may write, delete, install, or is unclassified:",
            "    " + command,
        )
        if not approved:
            return {"error": "blocked: user did not approve this command"}

    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            timeout=timeout,
            capture_output=True,
            text=True,
        )
        stdout, stdout_truncated = truncate_output(result.stdout)
        stderr, stderr_truncated = truncate_output(result.stderr)
        return {
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": result.returncode,
            "truncated": stdout_truncated or stderr_truncated,
            "classification": command_type,
        }
    except subprocess.TimeoutExpired as e:
        stdout, stdout_truncated = truncate_output(e.stdout or "")
        stderr, stderr_truncated = truncate_output(e.stderr or "")
        return {
            "stdout": stdout,
            "stderr": stderr + f"\nCommand timed out after {timeout} seconds.",
            "exit_code": 124,
            "truncated": stdout_truncated or stderr_truncated,
            "classification": command_type,
        }
    except Exception as e:  # defensive result shape for model use
        return {"error": f"failed to run command: {e}"}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": (
                "Run a shell command in the target repo workspace and return stdout, stderr, exit_code, "
                "and truncation status. Use this for grep/find search, git history, tests, linters, and "
                "commands not covered by other tools. Known read-only commands run immediately. Commands "
                "that write, delete, install, or are unclassified pause for human approval; that pause is "
                "expected, not a failure. Always check exit_code before claiming success."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run."},
                    "timeout": {"type": "integer", "description": f"Seconds before killing the command. Default {TIMEOUT_DEFAULT}."},
                },
                "required": ["command"],
            },
        },
    }
]
