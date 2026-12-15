---
name: toolbox
description: Lists every 3D game-art tool available on this machine (Blender, the Blender MCP, glTF tools, the Unity CLI) with its path, version and whether it is running, every command of the toolkit, and which skill fits which task. Use first whenever a task involves 3D models, meshes, UVs, textures, baking, rigs, LODs, game assets, Blender, or importing assets into a game engine, before choosing or starting any tool.
---

# Toolbox

Do not guess which tools exist or where they are. Ask the toolkit.

The toolkit is the folder two levels above this file (`<toolkit>/skills/toolbox/SKILL.md`). Run its commands from
anywhere with

```
uv run --project "<toolkit>" python -m gameart ...
```

Plain `python -m gameart` works only where a Python with the toolkit on its path exists (the toolkit folder as
working directory, or an environment with the toolkit installed); on a machine where `python` is not on PATH it
fails. The `invoke` field of `tools` (below) holds the exact prefix for this machine. Every `python -m gameart`
in the skills and docs means that prefix.

## 1. See what this machine has

```
uv run --project "<toolkit>" python -m gameart tools
```

It prints JSON:

- `invoke`: the command line prefix that runs `python -m gameart` from any folder on this machine.
- `programs` and `directories`: path, whether it exists, version (Blender, glTF-Validator, gltfpack, Unity CLI,
  glTF-Transform, the Unity project, the jobs directory).
- `running`: whether the Blender MCP port answers and which Unity Editors are open.
- `start`: the exact commands that start Blender headless, Blender with its MCP server, and the Unity Editor.
- `commands`: every command of `python -m gameart`, of `gameart/blender/run.py` and of `unity command art`,
  each with one line on what it does. `<command> --help` lists its options.
- `skills`: every skill of the toolkit with its description.

If it reports that the machine file is missing, write it once with `tools --init` and the paths
you know (`--blender`, `--gltf-validator`, `--gltfpack`, `--gltf-tools-dir`, `--unity-project`, `--jobs-dir`,
`--blender-mcp-port`). Ask the user for a path you cannot find; do not make one up.

## 2. Start what is not running

- Blender with a window and its MCP server: the `blender_with_mcp` line (`blender-start [--snapshots]`). Then the
  `mcp__blender__*` tools work (`get_addon_status` first).
- Blender without a window, for every command of `run.py` and for long work: the `blender_headless` line.
- Unity Editor: the `unity_editor` line. After entering or leaving play mode, wait with
  `unity status --until-ready`.

You can start all of these yourself. A person is needed only for a login, a system prompt (UAC) or to reconnect
MCP servers in a running session.

## 3. Pick the skill for the task

| Task | Skill |
|---|---|
| A whole asset, from model to engine | `asset-loop` |
| Rules, budgets, style of the game at hand | `studio-rules`, `create-art-profile` |
| Write the game's style guide and review checklist | `style-guide` |
| Model a hard-surface object with the shape building blocks (optional; free bpy is as welcome) | `model-shapes` |
| Organic shapes, painted or stylised textures, built from functions | `organic-and-painted` |
| A creature, character or other organic form from a library or the generator | `source-organic` |
| Correct a form with sculpt brush strokes (draw, smooth, grab, crease, symmetry) | `sculpt-and-brush` |
| Critique an asset from pictures, sign it off | `critique-asset` |
| Shaded review pictures, with something for metal to reflect | `run.py look`, `unity command art review --environment studio` |
| Measure the colour shares of the visible surface against the game's palette | `run.py palette`, `docs/palette.md` |
| Check a mesh with numbers | `validate-asset` |
| See defects in pictures, compare with a reference | `diagnose-asset-pictures` |
| Low-poly from a dense mesh | `retopology` |
| UVs | `uv-pipeline` |
| Bake textures; long jobs | `bake-textures`, `long-jobs` |
| Check texture values | `check-textures` |
| Tiling textures | `tiling-material` |
| Modular kit pieces | `modular-kit` |
| Rig, skin, deformation | `rig-and-skin` |
| Animation clips: measure, strips of frames, video | `animation-clips` |
| LOD levels, collision, pivot, sockets | `lod-and-collision` |
| Export and verify the file | `export-asset` |
| Import into Unity, review pictures there | `import-3d-asset`, `review-rig` |

## Where to work

The toolkit folder, its Unity test project (`unity_project` of the machine file) and the test assets (the assets folder next to the
toolkit folder, if the machine has one) are tools and test data, not a place to work in. Put the model scripts, `.blend`
files, textures, exports, jobs, reports and the art profile in the game's own folder, and import into the game's
own Unity project (`engine.unity_project` of its profile, see `docs/settings.md`); never into the test project.
Commands that write refuse a path inside the reserved folders (`gameart/workspace.py`). Write there only when the
task is work on the toolkit itself, and then set `GAMEART_DEV=1`. Do not change the machine file to get around it.

## Rules

- Use only the tools the task needs. Nothing requires running every step or every tool.
- The toolkit has no budgets and no style of its own. Triangle counts, texture sizes, naming and the look of
  an asset come from the game's art profile and its documents (`studio-rules`), or from the user. If neither
  says anything, ask; do not assume a style such as low poly.
- Engines: the tools up to the exported and verified file work for any engine. Commands inside an engine exist
  for Unity only.
- Two agents come with the toolkit: `3d-artist` builds an asset, `asset-reviewer` judges an asset it did not
  build. A game can ask for the second one (`review.independent`).
- An asset is finished when `python -m gameart signoff` exits with 0: every source has a passed report and the
  game's review checklist is answered from pictures for every stage (`critique-asset`).
- What the tools cannot do: paint with a brush, sculpt by hand (strokes as data are possible, `sculpt-and-brush`;
  shape and colour as a function of position, `organic-and-painted`), author animation clips, judge how an asset looks. Say so
  instead of improvising when a task needs one of these.
