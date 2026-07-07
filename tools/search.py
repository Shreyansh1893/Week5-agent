"""Code search tools: structured grep, Python AST outline, and a small repo map."""

from __future__ import annotations

import ast
import os
import re
from collections import Counter

from .safety import WORKSPACE_ROOT, relative_path, resolve_path

MAX_GREP_RESULTS = 50
MAX_REPO_MAP_FILES = 300
MAX_REPO_MAP_ENTRIES = 120
EXCLUDE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
PY_EXTENSIONS = {".py"}


def is_binary_file(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return b"\0" in f.read(4096)
    except OSError:
        return True


def iter_search_files(start_path: str):
    if os.path.isfile(start_path):
        yield start_path
        return
    for dirpath, dirnames, filenames in os.walk(start_path):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for filename in filenames:
            yield os.path.join(dirpath, filename)


def iter_python_files(start_path: str = WORKSPACE_ROOT, max_files: int = MAX_REPO_MAP_FILES):
    count = 0
    for file_path in iter_search_files(start_path):
        if os.path.splitext(file_path)[1] in PY_EXTENSIONS:
            yield file_path
            count += 1
            if count >= max_files:
                return


def grep(pattern: str, path: str = ".", case_sensitive: bool = False, max_results: int = MAX_GREP_RESULTS) -> dict:
    start_path = resolve_path(path)
    if start_path is None:
        return {"error": "blocked: path escapes the workspace"}
    if not os.path.exists(start_path):
        return {"error": f"path not found: {path}"}

    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        regex = re.compile(pattern, flags)
    except re.error as e:
        return {"error": f"invalid regex pattern: {e}"}

    max_results = max(0, max_results)
    matches: list[dict] = []
    total_matches = 0
    for file_path in iter_search_files(start_path):
        if is_binary_file(file_path):
            continue
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                for line_number, line in enumerate(f, start=1):
                    if regex.search(line):
                        total_matches += 1
                        if len(matches) < max_results:
                            matches.append({"file": relative_path(file_path), "line": line_number, "text": line.rstrip("\n\r")})
        except OSError:
            continue
    return {"matches": matches, "truncated": total_matches > len(matches), "total_matches": total_matches}


def _add_definition(definitions: list[dict], kind: str, node: ast.AST, file_path: str | None = None) -> None:
    item = {
        "kind": kind,
        "name": node.name,
        "line": node.lineno,
        "end_line": getattr(node, "end_lineno", node.lineno),
    }
    if file_path is not None:
        item["file"] = relative_path(file_path)
    definitions.append(item)


def _definitions_from_source(source: str, path_for_errors: str, file_path: str | None = None) -> list[dict]:
    tree = ast.parse(source, filename=path_for_errors)
    definitions: list[dict] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            _add_definition(definitions, "function", node, file_path)
        elif isinstance(node, ast.AsyncFunctionDef):
            _add_definition(definitions, "async function", node, file_path)
        elif isinstance(node, ast.ClassDef):
            _add_definition(definitions, "class", node, file_path)
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    _add_definition(definitions, "method", child, file_path)
    return definitions


def list_definitions(path: str) -> dict:
    resolved = resolve_path(path)
    if resolved is None:
        return {"error": "blocked: path escapes the workspace"}
    if not os.path.isfile(resolved):
        return {"error": f"file not found: {path}"}

    try:
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
        definitions = _definitions_from_source(source, path, None)
    except SyntaxError as e:
        return {"error": f"could not parse Python file: {e.msg} at line {e.lineno}"}
    except OSError as e:
        return {"error": f"could not read file: {e}"}

    return {"definitions": definitions}


def repo_map(path: str = ".", max_files: int = MAX_REPO_MAP_FILES, max_entries: int = MAX_REPO_MAP_ENTRIES, max_chars: int = 6_000) -> dict:
    """Build a Python-only repo map ranked by rough reference count.

    This is a small stdlib approximation of Aider-style repo maps. It parses Python
    files, records classes/functions/methods, then ranks declarations by how often
    their names appear elsewhere in the repo. It is not PageRank, but it is useful
    context for deciding which files matter first.
    """
    start_path = resolve_path(path)
    if start_path is None:
        return {"error": "blocked: path escapes the workspace"}
    if not os.path.exists(start_path):
        return {"error": f"path not found: {path}"}

    max_files = max(1, min(max_files, 1000))
    max_entries = max(1, min(max_entries, 500))
    max_chars = max(500, min(max_chars, 50_000))

    definitions: list[dict] = []
    file_texts: list[tuple[str, str]] = []
    parse_errors: list[dict] = []

    for file_path in iter_python_files(start_path, max_files=max_files):
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                source = f.read()
            file_texts.append((file_path, source))
            definitions.extend(_definitions_from_source(source, relative_path(file_path), file_path))
        except SyntaxError as e:
            parse_errors.append({"file": relative_path(file_path), "error": f"{e.msg} at line {e.lineno}"})
        except OSError:
            continue

    names = sorted({d["name"] for d in definitions if d.get("name")})
    reference_counts: Counter[str] = Counter()

    # Count references with token boundaries. Cap names to avoid huge regexes on large repos.
    for name in names[:5000]:
        pattern = re.compile(r"\b" + re.escape(name) + r"\b")
        for _, source in file_texts:
            reference_counts[name] += len(pattern.findall(source))

    ranked = []
    for item in definitions:
        ref_count = reference_counts.get(item["name"], 0)
        ranked.append({**item, "references": ref_count})

    ranked.sort(key=lambda d: (d["references"], d["file"], -d["line"]), reverse=True)
    selected = ranked[:max_entries]

    lines = []
    for item in selected:
        lines.append(
            f"{item['file']}:{item['line']}-{item['end_line']} "
            f"{item['kind']} {item['name']} refs={item['references']}"
        )
    text = "\n".join(lines)
    truncated_by_chars = False
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...[repo map truncated by character budget]..."
        truncated_by_chars = True

    return {
        "content": text,
        "entries": selected,
        "total_definitions": len(definitions),
        "files_scanned": len(file_texts),
        "truncated": len(ranked) > len(selected) or truncated_by_chars,
        "parse_errors": parse_errors[:20],
    }


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "grep",
            "description": "Search file contents for a regex/text pattern across the target repo. Use this before read_file when you do not know the file. Returns file, line, text, total_matches, and truncated.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Text or regex to search for."},
                    "path": {"type": "string", "description": "Subdirectory/file to search. Default workspace root."},
                    "case_sensitive": {"type": "boolean", "description": "Default false."},
                    "max_results": {"type": "integer", "description": f"Maximum returned matches. Default {MAX_GREP_RESULTS}."},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_definitions",
            "description": "List top-level functions/classes and class methods in a Python file with line numbers. Use after grep to understand structure before reading a large file.",
            "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Python file path inside target repo."}}, "required": ["path"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "repo_map",
            "description": "Bonus: build a budget-capped Python repo map across the target repo. It lists important functions/classes/methods ranked by rough reference count. Use this to orient before deep investigation when grep terms are unclear.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Subdirectory to map. Default workspace root."},
                    "max_files": {"type": "integer", "description": f"Max Python files to scan. Default {MAX_REPO_MAP_FILES}."},
                    "max_entries": {"type": "integer", "description": f"Max map entries to return. Default {MAX_REPO_MAP_ENTRIES}."},
                    "max_chars": {"type": "integer", "description": "Character budget for text summary. Default 6000."},
                },
                "required": [],
            },
        },
    },
]
