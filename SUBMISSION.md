# Week 5 Submission — Code Scout

## What changed from Week 4

Last week's agent could search a repo, plan with todos, edit files behind
approval, run commands, verify fixes — but everything is hardcoded .If I wanted to know a new workflow or a new tool then i have to edit agent.py.Everytime when i run the code the agent.md loaded to system prompt whether it is needed or not due to this there is loss of tokens.

This week's whole point was getting rid of that. Now the agent have folder(skills/) in which it has skills.md so whenever agent requires the particular instructions it call it then from skills.md only required instructions loaded to system prompt due to this no unwanted instructions goes and no loss of tokens, and new tools just by me editing a config file (MCP). No code changes either way.
That's the actual upgrade — not a new feature so much as a new way of adding features.


## Skills

I went with the setup from the lesson: a `skills/` folder, each skill is its
own folder with a `SKILL.md`, and only the name + description get loaded into the system prompt at startup (`skills_metadata_prompt_section` in `tools/skills.py`). The actual body only
shows up when the model calls `load_skill(name)`. Once it does, the body
just tells it what to do with tools it already has — read_file,
run_command — there's no separate "skill runner" function is happening.

The one skill I actually wrote is `skills/commit/`. It's the commit
workflow from the lesson example, slightly different: run tests first and
refuse to commit if they fail, look at the actual `git diff --staged`
instead of guessing what changed, ask before `git add -A`, write a
conventional commit message, show it to me before committing.

Why commit specifically —"I wanted to test progressive disclosure on something I'd actually use, not a example".

## MCP — connecting GitHub

What it does: tools/mcp_manager.py reads config.json
({"mcpServers": {"github": {"url": ..., "headers": {"Authorization": "Bearer ${GITHUB_PAT}"}}}}),
substitutes ${GITHUB_PAT} from the environment(.env) at load time, and connects.
No server name appears anywhere in the agent's Python — adding a second
server means editing config.json, not writing code, so this is a type of example where there is no hardcode.

One thing I did differently from the lesson: the reference implementation is
written as a single async def main(). My agent loop is synchronous, so I
built SyncMCPManager, which runs one persistent background thread with its
own event loop for the life of the process, and exposes plain synchronous
methods (connect_all, call_tool, close) on top of it via
asyncio.run_coroutine_threadsafe(...).result(). That avoided rewriting the
whole agent loop around await just to support MCP.

I also namespace every MCP tool as <server>.<tool> (e.g. github.create_pr)
rather than merging flat tool names, so two servers can never collide — and
connect_all reports connection failures per-server instead of one bad
server crashing startup.

.env keys needed: GITHUB_PAT — a GitHub fine-grained personal access
token, read scopes on the target repo(s) only.


## Checking what's loaded

/skills prints each skill's name, description, and bundled files.
/mcp prints connected servers, tool count, and the full namespaced tool
list. Adding a skill is dropping a folder in skills/; adding an MCP server
is adding an entry to config.json — neither requires touching agent.py.


## How I actually tested this

First I run agent.py and at the prompt i type skills/ now i want to check whether it shows commit and description message then it shows.
I make a small change in the test repo, then ask: "review my changes before I commit" — watch whether it calls load_skill("review") it should print/log the tool call rather than jumping to commit.
Same changes, ask instead: "commit this" — should call load_skill("commit"), not review.
Ask "what does this repo do?" neither skill should get called.

## The cool thing — [give it a name]


One sentence I could hand the agent and walk away from:
> python3 agent.py "Find the failing test in this repo, fix it, review the diff, and if the review is clean commit it with a conventional commit message"
Fix the failing test in tests/test_helpers.py, commit the fix using
the commit workflow

What's needed to reproduce it:
- skills/servers involved: [e.g. commit skill + github MCP]
- .env keys: OPENROUTER_API_KEY, GITHUB_PAT
- exact prompt used: python3 agent.py "Find the failing test in this repo, fix it, review the diff, and if the review is clean commit it with a conventional commit message"
 

## What I'd do differently / what broke

The background thread approach for MCP worked but it handles errors from
inside the thread cleanly, or the model called load_skill more/less
eagerly than you expected, or the github server exposed way more tools
than you needed and you thought about filtering them.