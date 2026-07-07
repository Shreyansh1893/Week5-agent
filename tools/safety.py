"""Shared path sandboxing and approval helpers for Code Scout."""

from __future__ import annotations

import os
import shlex

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WORKSPACE_ROOT = os.path.abspath(
    os.environ.get(
        "WORKSPACE_ROOT",
        os.environ.get("TARGET_REPO", os.path.join(PROJECT_ROOT, "target_repo")),
    )
)

ANSI_GREEN = "\033[32m"
ANSI_RED = "\033[31m"
ANSI_CYAN = "\033[36m"
ANSI_DIM = "\033[2m"
ANSI_RESET = "\033[0m"


def ensure_workspace_exists() -> None:
    os.makedirs(WORKSPACE_ROOT, exist_ok=True)


def is_within_path(path: str, root: str = WORKSPACE_ROOT) -> bool:
    """Return True if absolute path is inside root."""
    path = os.path.realpath(os.path.abspath(path))
    root = os.path.realpath(os.path.abspath(root))
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def resolve_path(path: str, base: str | None = None) -> str | None:
    """Resolve path inside WORKSPACE_ROOT. Return None if it escapes."""
    ensure_workspace_exists()
    base_dir = os.path.realpath(os.path.abspath(base or WORKSPACE_ROOT))
    root = os.path.realpath(os.path.abspath(WORKSPACE_ROOT))

    expanded = os.path.expanduser(path)
    if os.path.isabs(expanded):
        resolved = os.path.realpath(os.path.abspath(expanded))
    else:
        resolved = os.path.realpath(os.path.abspath(os.path.join(base_dir, expanded)))

    if not is_within_path(resolved, root):
        return None
    return resolved


def looks_like_a_path(token: str, workspace_root: str = WORKSPACE_ROOT) -> bool:
    """Heuristic for path-looking shell tokens."""
    if not token:
        return False
    if "://" in token:
        return False
    if token in {"|", "||", "&&", ";", ">", ">>", "<", "2>", "2>>"}:
        return False
    if token.startswith("-"):
        if "=" in token:
            return looks_like_a_path(token.split("=", 1)[1], workspace_root)
        return False
    if token in {".", ".."}:
        return True
    if token.startswith(("./", "../", "/", "~")):
        return True
    if "/" in token or "\\" in token:
        return True
    if token.startswith(".") and len(token) > 1:
        return True
    if os.path.exists(os.path.join(workspace_root, token)):
        return True
    return False


def paths_within_sandbox(command: str, cwd: str | None = None) -> bool:
    """Token-level shell path check. This is a heuristic, not full security."""
    root = os.path.realpath(os.path.abspath(WORKSPACE_ROOT))
    cwd = os.path.realpath(os.path.abspath(cwd or WORKSPACE_ROOT))
    if not is_within_path(cwd, root):
        return False
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False

    for token in tokens:
        token_to_check = token.split("=", 1)[1] if token.startswith("-") and "=" in token else token
        if looks_like_a_path(token_to_check, root):
            resolved = resolve_path(token_to_check, base=cwd)
            if resolved is None:
                return False
    return True


def colorize_diff(text: str) -> str:
    """Add ANSI colors to unified diff text for approval prompts."""
    colored: list[str] = []
    for line in text.splitlines(keepends=True):
        if line.startswith("+++") or line.startswith("---"):
            colored.append(ANSI_DIM + line + ANSI_RESET)
        elif line.startswith("+"):
            colored.append(ANSI_GREEN + line + ANSI_RESET)
        elif line.startswith("-"):
            colored.append(ANSI_RED + line + ANSI_RESET)
        elif line.startswith("@@"):
            colored.append(ANSI_CYAN + line + ANSI_RESET)
        else:
            colored.append(line)
    return "".join(colored)


def approve_action(title: str, detail: str, *, detail_is_diff: bool = False) -> bool:
    """Ask the human operator for y/n approval, showing command or colorized diff."""
    print("\nWARNING: approval required")
    print(title)
    if detail:
        print(colorize_diff(detail) if detail_is_diff else detail)
    try:
        return input("Allow this action? [y/N]: ").strip().lower() == "y"
    except EOFError:
        return False


def relative_path(path: str) -> str:
    """Return a workspace-relative path for display."""
    try:
        return os.path.relpath(path, WORKSPACE_ROOT)
    except ValueError:
        return path
