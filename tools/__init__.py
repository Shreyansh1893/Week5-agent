"""Tool registry for Code Scout."""

from .exec import TOOLS as EXEC_TOOLS, run_command
from .files import TOOLS as FILE_TOOLS, edit_file, list_files, read_file, write_file
from .plan import TOOLS as PLAN_TOOLS, add_todos, clear_todos, get_todos, mark_todo
from .search import TOOLS as SEARCH_TOOLS, grep, list_definitions, repo_map

TOOLS = EXEC_TOOLS + FILE_TOOLS + SEARCH_TOOLS + PLAN_TOOLS

TOOL_DISPATCH = {
    "run_command": run_command,
    "list_files": list_files,
    "read_file": read_file,
    "write_file": write_file,
    "edit_file": edit_file,
    "grep": grep,
    "list_definitions": list_definitions,
    "repo_map": repo_map,
    "add_todos": add_todos,
    "get_todos": get_todos,
    "mark_todo": mark_todo,
    "clear_todos": clear_todos,
}
