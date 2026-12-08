# For agents

This repository is a toolkit for 3D game-art work: Blender-side tools, glTF checks, a Unity package, and a
per-game art profile that holds every rule. It has no budgets and no style of its own.

- Find the tools of this machine: `python -m gameart tools` (paths, versions, what is running, every command,
  every skill). Start Blender with its MCP server: `python -m gameart blender-start`.
- How to use the tools: the skills in `skills/`. Start with `skills/toolbox/SKILL.md`, then
  `skills/asset-loop/SKILL.md` for a whole asset.
- Rules of a game: its art profile, see `docs/profiles.md` and `skills/studio-rules/SKILL.md`.
- Tests: `uv run pytest` (see `README.md` for the variables that enable the Blender and glTF tests).
