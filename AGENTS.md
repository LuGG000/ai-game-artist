# For agents

This repository is a toolkit for 3D game-art work: Blender-side tools, glTF checks, a Unity package, and a
per-game art profile that holds every rule. It has no budgets and no style of its own.

- Run the CLI from any folder with `uv run --project "<this folder>" python -m gameart <command>`. Plain
  `python -m gameart` works only where a Python with the toolkit on its path exists; on a machine where `python` is
  not on PATH it fails. The `invoke` field of `tools` holds the exact prefix for this machine, and every
  `python -m gameart` below and in the skills means that prefix.
- Find the tools of this machine: `python -m gameart tools` (paths, versions, what is running, every command,
  every skill). Start Blender with its MCP server: `python -m gameart blender-start`.
- How to use the tools: the skills in `skills/`. Start with `skills/toolbox/SKILL.md`, then
  `skills/asset-loop/SKILL.md` for a whole asset.
- Rules of a game: its art profile, see `docs/profiles.md` and `skills/studio-rules/SKILL.md`. The look of a game:
  its style guide; without one, write it first (`skills/style-guide/SKILL.md`).
- Before an asset is called finished: critique it from pictures against the game's review checklist and fix what
  fails (`skills/critique-asset/SKILL.md`). Finished means `python -m gameart signoff` exits with 0.
- Where to work: the game's own folder and Unity project, never the toolkit folder, its Unity test project or
  the test assets (`skills/toolbox/SKILL.md`, section "Where to work").
- Tests: `uv run pytest` (see `README.md` for the variables that enable the Blender and glTF tests).
