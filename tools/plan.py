"""Persistent todo tools for Code Scout."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime

from .safety import PROJECT_ROOT

TODO_DIR = os.path.join(PROJECT_ROOT, ".agent")
TODO_FILE = os.path.join(TODO_DIR, "todos.json")
VALID_STATUSES = {"pending", "in_progress", "completed", "blocked"}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def make_todo_id() -> str:
    return "todo_" + uuid.uuid4().hex[:8]


def load_todos() -> list[dict]:
    if not os.path.exists(TODO_FILE):
        return []
    try:
        with open(TODO_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_todos(todos: list[dict]) -> None:
    os.makedirs(TODO_DIR, exist_ok=True)
    with open(TODO_FILE, "w", encoding="utf-8") as f:
        json.dump(todos, f, indent=2)


def clear_todos() -> dict:
    save_todos([])
    return {"content": "cleared todos", "todos": []}


def find_todo(todos: list[dict], todo_id: str) -> dict | None:
    for todo in todos:
        if todo.get("id") == todo_id:
            return todo
    return None


def valid_completion_evidence(evidence: dict | None) -> tuple[bool, str]:
    if not isinstance(evidence, dict):
        return False, "completion requires evidence as an object"
    if "exit_code" in evidence:
        if evidence.get("exit_code") == 0:
            return True, ""
        return False, f"verification command failed with exit_code {evidence.get('exit_code')}"
    if evidence.get("verified") is True:
        return True, ""
    return False, "evidence must include exit_code 0 or verified=true"


def add_todos(items: list[dict]) -> dict:
    if not isinstance(items, list):
        return {"error": "items must be a list"}
    todos = load_todos()
    added: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            return {"error": "each todo must be an object"}
        title = str(item.get("title", "")).strip()
        description = str(item.get("description", "")).strip()
        verification = str(item.get("verification", "")).strip()
        status = item.get("status", "pending")
        if not title:
            return {"error": "todo title is required"}
        if not description:
            return {"error": f"todo '{title}' is missing description"}
        if not verification:
            return {"error": f"todo '{title}' is missing verification method"}
        if status not in VALID_STATUSES:
            return {"error": f"invalid status '{status}'. Use one of: {sorted(VALID_STATUSES)}"}
        todo = {
            "id": make_todo_id(),
            "title": title,
            "description": description,
            "verification": verification,
            "status": status,
            "evidence": None,
            "blocked_reason": None,
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        todos.append(todo)
        added.append(todo)
    save_todos(todos)
    return {"content": f"added {len(added)} todo(s)", "added": added, "todos": todos}


def get_todos(status: str | None = None) -> dict:
    todos = load_todos()
    if status is not None:
        if status not in VALID_STATUSES:
            return {"error": f"invalid status '{status}'. Use one of: {sorted(VALID_STATUSES)}"}
        todos = [todo for todo in todos if todo.get("status") == status]
    return {"todos": todos, "count": len(todos)}


def mark_todo(todo_id: str, status: str, evidence: dict | None = None, blocked_reason: str | None = None) -> dict:
    if status not in VALID_STATUSES:
        return {"error": f"invalid status '{status}'. Use one of: {sorted(VALID_STATUSES)}"}
    todos = load_todos()
    todo = find_todo(todos, todo_id)
    if todo is None:
        return {"error": f"todo not found: {todo_id}"}

    if status == "completed":
        ok, reason = valid_completion_evidence(evidence)
        if not ok:
            return {"error": f"cannot mark completed: {reason}"}
        todo["evidence"] = evidence
        todo["blocked_reason"] = None
    elif status == "blocked":
        if not blocked_reason or not blocked_reason.strip():
            return {"error": "blocked status requires blocked_reason"}
        todo["blocked_reason"] = blocked_reason.strip()
    else:
        if evidence is not None:
            todo["evidence"] = evidence
        todo["blocked_reason"] = None

    todo["status"] = status
    todo["updated_at"] = now_iso()
    save_todos(todos)
    return {"content": f"marked {todo_id} as {status}", "todo": todo, "todos": todos}


def has_incomplete_todos() -> bool:
    return any(todo.get("status") in {"pending", "in_progress"} for todo in load_todos())


def todos_summary() -> dict:
    counts = {status: 0 for status in sorted(VALID_STATUSES)}
    for todo in load_todos():
        status = todo.get("status")
        if status in counts:
            counts[status] += 1
    return {"counts": counts, "has_incomplete": has_incomplete_todos()}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "add_todos",
            "description": "Add one or more todos before multi-step work. Each todo needs title, description, and concrete verification method. Use this to make the plan visible before investigating/fixing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "description": {"type": "string"},
                                "verification": {"type": "string", "description": "How completion will be checked, ideally a command and exit code 0."},
                                "status": {"type": "string", "enum": ["pending", "in_progress", "completed", "blocked"]},
                            },
                            "required": ["title", "description", "verification"],
                        },
                    }
                },
                "required": ["items"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_todos",
            "description": "Return the current todo list. Use before final answers to check whether work remains.",
            "parameters": {"type": "object", "properties": {"status": {"type": "string", "enum": ["pending", "in_progress", "completed", "blocked"]}}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mark_todo",
            "description": "Update a todo status. Completed requires evidence, usually {'command': 'pytest ...', 'exit_code': 0}. Mark blocked with a reason if progress cannot continue.",
            "parameters": {
                "type": "object",
                "properties": {
                    "todo_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed", "blocked"]},
                    "evidence": {"type": "object", "properties": {"command": {"type": "string"}, "exit_code": {"type": "integer"}, "verified": {"type": "boolean"}, "notes": {"type": "string"}}},
                    "blocked_reason": {"type": "string"},
                },
                "required": ["todo_id", "status"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clear_todos",
            "description": "Clear the todo list at the start of a completely new task if old todos are no longer relevant.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]
