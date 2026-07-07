"""File tools for reading, listing, writing, and line-editing target repo files."""

from __future__ import annotations

import difflib
import os

from .safety import WORKSPACE_ROOT, approve_action, relative_path, resolve_path

MAX_READ_LINES = 250
MAX_LIST_ENTRIES = 200
EXCLUDE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}


def list_files(path: str = ".", recursive: bool = False, max_entries: int = MAX_LIST_ENTRIES) -> dict:
    resolved = resolve_path(path)
    if resolved is None:
        return {"error": "blocked: path escapes the workspace"}
    if not os.path.exists(resolved):
        return {"error": f"path not found: {path}"}

    entries: list[dict] = []
    if os.path.isfile(resolved):
        return {"entries": [{"path": relative_path(resolved), "type": "file"}], "truncated": False}

    if recursive:
        for dirpath, dirnames, filenames in os.walk(resolved):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            for dirname in dirnames:
                entries.append({"path": relative_path(os.path.join(dirpath, dirname)), "type": "directory"})
                if len(entries) >= max_entries:
                    return {"entries": entries, "truncated": True}
            for filename in filenames:
                entries.append({"path": relative_path(os.path.join(dirpath, filename)), "type": "file"})
                if len(entries) >= max_entries:
                    return {"entries": entries, "truncated": True}
        return {"entries": entries, "truncated": False}

    for name in sorted(os.listdir(resolved)):
        full = os.path.join(resolved, name)
        entries.append({"path": relative_path(full), "type": "directory" if os.path.isdir(full) else "file"})
        if len(entries) >= max_entries:
            return {"entries": entries, "truncated": True}
    return {"entries": entries, "truncated": False}


def read_file(path: str, start_line: int = 1, read_lines: int = 120) -> dict:
    resolved = resolve_path(path)
    if resolved is None:
        return {"error": "blocked: path escapes the workspace"}
    if not os.path.isfile(resolved):
        return {"error": f"file not found: {path}"}

    read_lines = max(1, min(read_lines, MAX_READ_LINES))
    start_line = max(1, start_line)

    try:
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError as e:
        return {"error": f"could not read file: {e}"}

    total_lines = len(lines)
    start_idx = min(start_line - 1, total_lines)
    end_idx = min(start_idx + read_lines, total_lines)
    numbered = [f"{i}: {lines[i - 1].rstrip()}" for i in range(start_idx + 1, end_idx + 1)]
    return {
        "file": relative_path(resolved),
        "start_line": start_idx + 1 if total_lines else 1,
        "end_line": end_idx,
        "total_lines": total_lines,
        "content": "\n".join(numbered),
        "truncated": end_idx < total_lines,
    }


def _read_existing(path: str) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _diff(old: str, new: str, rel: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"before/{rel}",
            tofile=f"after/{rel}",
        )
    ) or "(no textual changes)\n"


def write_file(path: str, content: str) -> dict:
    resolved = resolve_path(path)
    if resolved is None:
        return {"error": "blocked: path escapes the workspace"}
    rel = relative_path(resolved)
    old = _read_existing(resolved)
    diff = _diff(old, content, rel)

    approved = approve_action(f"The agent wants to write file: {rel}", diff, detail_is_diff=True)
    if not approved:
        return {"error": "blocked: user did not approve this write"}

    os.makedirs(os.path.dirname(resolved), exist_ok=True)
    with open(resolved, "w", encoding="utf-8") as f:
        f.write(content)
    return {"content": f"wrote {rel}", "file": rel, "diff": diff}


def edit_file(path: str, operation: str, content: str = "", start_line: int | None = None, end_line: int | None = None) -> dict:
    """Line-based replace/delete/append with diff preview and approval."""
    resolved = resolve_path(path)
    if resolved is None:
        return {"error": "blocked: path escapes the workspace"}
    if not os.path.isfile(resolved):
        return {"error": f"file not found: {path}"}
    if operation not in {"replace", "delete", "append"}:
        return {"error": "operation must be one of: replace, delete, append"}

    old = _read_existing(resolved)
    lines = old.splitlines(keepends=True)

    if operation in {"replace", "delete"}:
        if start_line is None or end_line is None:
            return {"error": "replace/delete require start_line and end_line"}
        if start_line < 1 or end_line < start_line or end_line > len(lines):
            return {"error": f"invalid line range {start_line}-{end_line} for file with {len(lines)} lines"}
        replacement = [] if operation == "delete" else [content if content.endswith("\n") else content + "\n"]
        new_lines = lines[: start_line - 1] + replacement + lines[end_line:]
    else:  # append
        insertion = content if content.endswith("\n") else content + "\n"
        if end_line is None:
            new_lines = lines + [insertion]
        else:
            if end_line < 0 or end_line > len(lines):
                return {"error": f"invalid append line {end_line} for file with {len(lines)} lines"}
            new_lines = lines[:end_line] + [insertion] + lines[end_line:]

    new = "".join(new_lines)
    rel = relative_path(resolved)
    diff = _diff(old, new, rel)
    approved = approve_action(f"The agent wants to edit file: {rel}", diff, detail_is_diff=True)
    if not approved:
        return {"error": "blocked: user did not approve this edit"}

    with open(resolved, "w", encoding="utf-8") as f:
        f.write(new)
    return {"content": f"edited {rel}", "file": rel, "diff": diff}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files/directories inside the target repo. Use before read_file when you need a broad directory view.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory or file path, default workspace root."},
                    "recursive": {"type": "boolean", "description": "Whether to recurse. Prefer grep for broad code search."},
                    "max_entries": {"type": "integer", "description": f"Maximum entries. Default {MAX_LIST_ENTRIES}."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a window of a file with 1-indexed line numbers. Use after grep/list_definitions when you know the relevant file and approximate lines.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to file inside target repo."},
                    "start_line": {"type": "integer", "description": "1-indexed first line to read. Default 1."},
                    "read_lines": {"type": "integer", "description": f"Number of lines to read. Max {MAX_READ_LINES}."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file inside the target repo. Shows a diff and requires human approval before writing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to write inside target repo."},
                    "content": {"type": "string", "description": "Full new file content."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Perform precise line-based replace/delete/append. Prefer this over shell editing once exact lines are known. Shows a diff and requires human approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to file inside target repo."},
                    "operation": {"type": "string", "enum": ["replace", "delete", "append"], "description": "Line edit operation."},
                    "content": {"type": "string", "description": "Replacement/appended content. Not needed for delete."},
                    "start_line": {"type": "integer", "description": "Start line for replace/delete."},
                    "end_line": {"type": "integer", "description": "End line for replace/delete, or append after this line."},
                },
                "required": ["path", "operation"],
            },
        },
    },
]
