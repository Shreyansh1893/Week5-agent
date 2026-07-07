"""Skills: progressive-disclosure procedure loading for Code Scout.

Storage:  skills/<name>/SKILL.md  (+ optional bundled files, e.g. scripts/, reference.md)
Loading:  only `name` + `description` (YAML frontmatter) are ever injected into the
          system prompt automatically -- see load_skills_metadata().
Execution: the `load_skill` tool below reads the full body on demand. There is no new
          execution engine: once the body is in context, the model uses run_command /
          read_file (already registered tools) to act on whatever the body says.
"""

from __future__ import annotations

import os

import yaml

from .safety import PROJECT_ROOT

SKILLS_DIR = os.path.join(PROJECT_ROOT, "skills")


def _skill_dirs() -> list[str]:
    if not os.path.isdir(SKILLS_DIR):
        return []
    return sorted(
        d for d in os.listdir(SKILLS_DIR)
        if os.path.isdir(os.path.join(SKILLS_DIR, d))
        and os.path.exists(os.path.join(SKILLS_DIR, d, "SKILL.md"))
    )


def _parse_skill_md(path: str) -> tuple[dict, str]:
    """Split a SKILL.md into (frontmatter_dict, body_str). Never raises."""
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    if not raw.startswith("---"):
        return {}, raw.strip()

    parts = raw.split("---", 2)
    if len(parts) < 3:
        return {}, raw.strip()

    _, frontmatter_text, body = parts
    try:
        frontmatter = yaml.safe_load(frontmatter_text) or {}
        if not isinstance(frontmatter, dict):
            frontmatter = {}
    except yaml.YAMLError:
        frontmatter = {}

    return frontmatter, body.strip()


def load_skills_metadata() -> list[dict]:
    """Tier 1: cheap, always-on. Returns [{name, description, bundled_files}, ...]."""
    out = []
    for skill_name in _skill_dirs():
        skill_dir = os.path.join(SKILLS_DIR, skill_name)
        frontmatter, _ = _parse_skill_md(os.path.join(skill_dir, "SKILL.md"))
        name = frontmatter.get("name") or skill_name
        description = frontmatter.get("description") or "(no description provided)"
        bundled = sorted(
            os.path.relpath(os.path.join(dirpath, f), skill_dir)
            for dirpath, _, files in os.walk(skill_dir)
            for f in files
            if f != "SKILL.md"
        )
        out.append({"name": name, "description": description.strip(), "bundled_files": bundled})
    return out


def skills_metadata_prompt_section() -> str:
    """Rendered block for the system prompt. Empty string if no skills exist."""
    metadata = load_skills_metadata()
    if not metadata:
        return ""
    lines = ["Call load_skill(name) to load full instructions for one of these when it matches the task:"]
    for m in metadata:
        lines.append(f"- {m['name']}: {m['description']}")
    return "\n".join(lines)


def load_skill(name: str) -> dict:
    """Tier 2 (+ pointer to Tier 3): read the full SKILL.md body for one skill."""
    if name not in _skill_dirs():
        available = _skill_dirs()
        return {"error": f"unknown skill: {name}", "available": available}

    skill_dir = os.path.join(SKILLS_DIR, name)
    skill_md = os.path.join(skill_dir, "SKILL.md")
    _, body = _parse_skill_md(skill_md)

    bundled = sorted(
        os.path.relpath(os.path.join(dirpath, f), skill_dir)
        for dirpath, _, files in os.walk(skill_dir)
        for f in files
        if f != "SKILL.md"
    )

    return {
        "content": body,
        "bundled_files": bundled,
        "bundled_files_hint": (
            f"Bundled files live under skills/{name}/. Use read_file for reference docs, "
            "run_command for scripts (paths are relative to the target repo's cwd rules; "
            "prefix with the project root if needed)."
            if bundled else ""
        ),
    }


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": (
                "Load the full instructions for a named skill (see the skills list in the system prompt). "
                "Only the skill's name and one-line description are loaded by default; call this to get the "
                "full procedure body once you've decided it matches the current task."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Skill name, exactly as listed in the system prompt."},
                },
                "required": ["name"],
            },
        },
    },
]
