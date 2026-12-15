# ai-game-artist

Tooling that lets an AI agent run a 3D game-asset loop on its own:
build in Blender, check with numbers, bake, export glTF, import into Unity, review, fix.

No limit is built in. Triangle budgets, texture sizes, naming and every other rule come from a per-game
profile; without a profile the validators only measure.

## Quick start

You need an AI agent that can run shell commands and read skills (this repository is a Claude Code plugin; other
agents read `AGENTS.md`), plus the programs below. Nothing is expected on `PATH`: you tell the toolkit where they are.

| Program | Needed for | Where |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | Running the toolkit (Python 3.11+ is fetched by uv) | required |
| [Blender](https://www.blender.org/download/) 5.3 | Modelling, UVs, baking, rigging, export | required for everything in `gameart/blender/` |
| [glTF-Validator](https://github.com/KhronosGroup/glTF-Validator/releases) | Checking exported `.glb` files | optional |
| [gltfpack](https://github.com/zeux/meshoptimizer/releases) and [glTF-Transform](https://gltf-transform.dev/) | Mesh optimisation and file inspection | optional |
| Unity 6 (6000.3) | Importing, measuring and reviewing in-engine | optional |
| [MCP for Blender](https://github.com/LuGG000/mcp-for-blender) | Letting the agent drive a live Blender window | optional; the fork's version, see its README (`uvx --from git+https://github.com/LuGG000/mcp-for-blender mcp-for-blender install-addon`) |

```
git clone https://github.com/LuGG000/ai-game-artist.git
cd ai-game-artist
uv sync
uv run python -m gameart tools --init --blender "<path to blender executable>" --gltf-validator "<path to gltf_validator>"
uv run python -m gameart tools
```

`tools --init` writes the paths once per machine; `tools` then lists the programs it found with their versions.
Add `--gltfpack`, `--gltf-tools-dir` and `--unity` for the optional programs, `tools --help` lists all of them.
Without Blender the glTF measuring, the profile evaluation and the review sheet still work.

To try the whole loop on one asset, run the crate example (see "Crate example" below) or
`examples/power_cell/run_loop.sh`, which builds, bakes, checks and exports an asset in one go.

To use the skills and the `3d-artist` agent in Claude Code:

```
claude plugin marketplace add LuGG000/ai-game-artist
claude plugin install game-art@ai-game-artist
```

Then ask the agent for an asset; it starts with the `toolbox` skill. Every budget and style rule of your game goes
in an art profile that you write with the agent (`skills/create-art-profile/SKILL.md`, `docs/profiles.md`).

## Layout

| Path | Content |
|---|---|
| `gameart/` | Python package (standard library only, apart from `gameart/blender/`): profile loading and evaluation, glTF measuring, review sheet, `python -m gameart` |
| `gameart/blender/` | Blender-side tools (run inside Blender); `run.py` is the headless entry, each module registers its own command |
| `schema/` | JSON Schema of the art profile |
| `profiles/examples/` | Example profiles; no game inherits from them |
| `docs/` | Profile format and measurement ids |
| `skills/`, `agents/` | Agent skills, the `3d-artist` agent that builds and the `asset-reviewer` agent that judges what another built |
| `.claude-plugin/` | Makes the repository a Claude Code plugin |
| `unity/com.lugg.gameart/` | Unity package: the `art` CLI commands (measure, import, review) and their tests |
| `examples/crate/` | End-to-end test asset: model, bake, export, reference render, Unity import |
| `examples/power_cell/` | An asset built to a style guide: model script on the shape building blocks, profile with review settings, style guide, loop script |
| `tests/` | pytest tests |

## Finding the tools

An agent does not have to guess what is installed:

```
python -m gameart tools --init --blender <blender.exe> --gltf-validator <gltf_validator.exe> ...   (once per machine)
python -m gameart tools
python -m gameart blender-start
```

`tools` prints the programs of this machine with paths and versions, whether the Blender MCP and a Unity Editor
are running, the commands that start them, every command of the toolkit and every skill. The paths are kept in a
machine file in the user's configuration directory (or where `GAMEART_MACHINE` points). `tools` also prints the
command line prefix that runs `python -m gameart` from any folder (`invoke`, normally
`uv run --project "<this folder>" python -m gameart`); plain `python -m gameart` needs a Python with the toolkit
on its path.

The repository is also a Claude Code plugin (`.claude-plugin/`): `claude plugin marketplace add <this folder>`,
then `claude plugin install game-art@ai-game-artist` (`claude plugin marketplace add LuGG000/ai-game-artist` works
without a checkout). It makes the skills and the `3d-artist` agent
(`agents/3d-artist.md`) available in every session. Other agents read `AGENTS.md`.

## Skills

The skills in `skills/` tell an agent how to use the toolkit. Start with `toolbox`, then `asset-loop`.

| Skill | Use |
|---|---|
| `toolbox` | What this machine has, what is running, how to start it, which skill fits which task |
| `asset-loop` | The whole loop from a Blender model to a checked prefab in Unity with pictures for sign-off |
| `studio-rules` | Load a game's profile and the documents it names before working on its assets |
| `style-guide` | Write a game's style guide and review checklist from references |
| `model-shapes` | Model hard-surface parts as closed shells from the shape building blocks (`docs/shapes.md`) |
| `organic-and-painted` | Organic shapes and painted textures by functions on a dense copy, baked onto the game mesh (`docs/paint.md`) |
| `critique-asset` | Answer the game's review checklist from pictures, fix what fails, sign the asset off |
| `create-art-profile` | Create or change a game's art profile |
| `validate-asset` | Measure an asset and judge it against the profile |
| `diagnose-asset-pictures` | Pictures that show flipped faces, UV stretch, texel density, seams; reference comparison |
| `retopology` | Low-poly from a dense mesh; edge-flow numbers |
| `uv-pipeline` | Seams, unwrap, texel density, packing, lightmap UVs, trim sheets |
| `bake-textures`, `long-jobs` | Bake maps; run long work as detached jobs |
| `check-textures` | Measure texture images for PBR value ranges |
| `tiling-material` | Bake and check textures that repeat without seams |
| `modular-kit` | Check kit pieces and their seams against a grid |
| `rig-and-skin` | Build an armature, bind, check weights, test deformation in poses |
| `animation-clips` | Measure animation clips (length, loop, ground, skin) and render them as strips of frames and videos |
| `lod-and-collision` | LOD levels, collision meshes, pivot, sockets |
| `export-asset` | Export with a check of the exported file against the source |
| `import-3d-asset`, `review-rig` | Import into Unity; render the asset isolated for review |

## Profiles

Tools write measurement documents; `python -m gameart evaluate` judges one against a game's profile.
See `docs/profiles.md`.

## glTF measuring

```
python -m gameart gltf-measure --file SM_Crate_01.glb [--validator gltf_validator.exe] [--profile art-profile.json] [--class prop] [--target handheld] [--output measurements.json]
```

Reads the `.glb` or `.gltf` itself (triangles, draw calls, texture sizes, world-space bounds, extensions, ...) and,
with `--validator`, adds the glTF-Validator counts. Without `--profile` it prints the measurement document, with
it the full report. Exit codes are those of `evaluate`. The ids are listed in `docs/measurements.md`;
`gameart.gltf` also wraps `gltf-transform inspect` and `gltfpack`.

## Critique and sign-off

```
python -m gameart critique --profile art-profile.json --asset SM_Crate_01 --stage blender --picture front.png --file critique.json
python -m gameart signoff --profile art-profile.json --asset SM_Crate_01 --critique critique.json --report measure.json --report gltf.json
```

`critique` adds a round to the asset's critique file with one point per question of the game's review checklist
(`review.checklist` in the profile). `signoff` exits with 0 only when every source the game asks for has a passed
report and the last round of every stage answers every question. See `docs/review.md`.

## Palette shares

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- palette --object SM_Crate_01 --profile art-profile.json
```

Measures the share of each colour of the game's palette (`style.palette`) on the surface that the chosen views
see, from the base colour and without lighting, so that "the accent colour is about a tenth" becomes a rule on
`palette_share_<name>`. See `docs/palette.md`.

## Review sheet

```
python -m gameart review-sheet --title SM_Crate_01 --output review.html --group "Blender=blender_front.png,blender_side.png" --group "Unity=unity_front.png" [--report report.json ...]
```

Writes one self-contained HTML file (images embedded, no scripts, no external requests) with the groups side by
side, and with `--report` the summary and the rule table of each report, failed rules marked. `--report` may be given
several times, and a file may hold a list of reports (as `kit-check`, `rig-pose-test` and runs on several objects
write them); each report is labelled with its asset, source and class. When an asset has several reports, a table
above them shows every rule once, judged by the sources that measured it: a source measures only part of the
rules, so a single report lists the others as not measured by that source. It is the page for the human
sign-off of how the asset looks.

## Measuring in Blender

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- measure --object SM_Crate_01 --profile art-profile.json
```

Without `--profile` the result is a measurement document, with it the report of `gameart.profile`. It goes to
`--output` or, as one line starting with `gameart `, to stdout. The exit code is 0 for passed or not judged, 1 for
failed, 2 for a usage or profile error. `--object` can be repeated and `--all-meshes` measures every mesh object
without parent; both give a JSON array. `--texture-size <px>` sets the texture size for the texel density. See
the docstring of `gameart/blender/run.py`.

In a live Blender, for example through the Blender MCP:

```
import bpy, sys
sys.path.insert(0, r"<repo>")
from gameart.blender import measure
measure.measure_object(bpy.data.objects["SM_Crate_01"])
```

## Export, LOD levels and collision

`run.py -- export` writes assets to GLB, glTF or FBX with the game's `export` settings and checks each file against
the Blender source (`docs/export.md`). `lod`, `collision`, `pivot`, `apply-transforms` and `sockets` build LOD
levels, collision meshes, pivots and sockets that travel with the asset (`docs/lod-collision.md`).

## Game engines

The toolkit is not tied to one engine: everything up to the exported file works for any engine, and the names of LOD
levels and collision meshes are settings. The in-engine tools exist for Unity only; for Godot and Unreal there are
example profiles from the engines' documentation, not tested inside an engine. See `docs/engines.md`.

## Pictures and references

`run.py -- diagnose` renders pictures that show defects (flipped faces, UV stretch, texel density, seams) and
`run.py -- reference-setup` and `reference-compare` place reference images and measure silhouette overlap. See
`docs/diagnostics.md` and `docs/reference.md`.

## Retopology

`run.py -- retopo --object SM_Rock_High --recipe quadriflow --target-faces 1500 --name '{name}_low' --profile art-profile.json`
builds a low-poly from a dense mesh with QuadriFlow, voxel remesh or collapse decimate, with optional shrinkwrap, normal
transfer, merge and triangulate steps, and measures its deviation from the source; `run.py -- edge-flow` measures poles,
edge loops, quad quality and the loops at joints. See `docs/retopo.md`.

## UV pipeline

`run.py -- uv --object SM_Crate_01 --steps seams,unwrap,density,pack,lightmap --profile art-profile.json --save out.blend`
marks seams, unwraps, scales every island to a texel density, packs with a pixel margin and makes lightmap UVs; every
value comes from an argument or the profile's `uv` settings. See `docs/uv.md`.

## Long jobs

`python -m gameart job start|status|wait|cancel|list` runs long commands, such as a headless Blender bake, as
detached jobs with progress and cancel instead of through the Blender MCP socket. See `docs/jobs.md`.

## Baking

`run.py -- bake` bakes maps (base colour, normal, roughness, metallic, AO, emission, curvature, thickness, material
id) from an object's own materials or from high-poly objects onto a low-poly object, with channel packing and an
optional glTF-ready material. Every value comes from the art profile or an argument. See `docs/bake.md`.

## Texture checks

`run.py -- texture-check` measures baked or hand-made textures (base colour, normal, roughness, metallic, AO,
emission, packed ORM): percentiles, luminance in linear and sRGB terms, normal length and tilt, consistency between
maps. A game's profile holds the PBR value ranges as rules on these ids. See `docs/texture-checks.md`.

## Modular kits and tiling materials

`run.py -- kit-check` and `kit-snap` measure and fix kit pieces and the seams between neighbours against a grid
(`docs/modular-kits.md`); `tile-bake` bakes a material to a seamless texture set and `tile-check` measures whether a
texture tiles and writes a 3 x 3 preview (`docs/tiling-materials.md`).

## Rigging

`run.py -- rig-build`, `rig-bind`, `rig-check` and `rig-pose-test` build an armature from a bones list or a Rigify
metarig, bind a mesh to it, measure bones and weights, and measure how the mesh deforms in test poses, with pictures;
`export` writes the armature with its skinned meshes. See `docs/rigging.md`.

## Crate example

```
blender --background --factory-startup --python examples/crate/model_crate.py -- --output crate.blend
blender --background --factory-startup crate.blend --python examples/crate/bake.py -- --output crate_baked.blend --textures-dir textures --size 1024 --samples 32
blender --background --factory-startup crate_baked.blend --python examples/crate/export_glb.py -- --output SM_Crate_01.glb
gltf_validator -o SM_Crate_01.glb
unity command script run --file examples/crate/unity/CrateImport.cs --entry CrateImport.Import --args '["<absolute path>/SM_Crate_01.glb","Assets/Art/Crate/SM_Crate_01.glb",1.0]'
```

The bake runs headless because long jobs time out on the Blender MCP socket. `model_crate.build_crate()` can
also be called in a live Blender.

## Unity package

`unity/com.lugg.gameart` (Unity 6000.3, editor only) adds the `art` group to the Unity CLI through the Pipeline
package: `unity command art ...`. The commands only measure and act on their arguments; they never judge. The
game's art profile decides what the numbers mean, see `docs/profiles.md`.

Add it to a project in `Packages/manifest.json`, from git:

```json
"com.lugg.gameart": "https://github.com/LuGG000/ai-game-artist.git?path=/unity/com.lugg.gameart"
```

or from a local checkout:

```json
"com.lugg.gameart": "file:C:/path/to/ai-game-artist/unity/com.lugg.gameart"
```

The package needs `com.unity.pipeline` and `com.unity.cloud.gltfast`, which Unity installs with it. List the
commands with `unity command art`.

Measure a model asset or a scene object and get a measurement document (ids in `docs/measurements.md`):

```
unity command art measure --asset Assets/Art/Crate/SM_Crate_01.glb --output crate.measure.json
```

Import a GLB, glTF or FBX and save a prefab variant with the settings you pass. Without a setting nothing is
assumed: no scaling, no collider, no LOD group, not static, no collision objects. LOD levels are the child
objects named `<name>_LOD0`, `<name>_LOD1`, ...; their screen heights are passed with `--lod-screen-heights`.
Child objects that are collision meshes are named with `--collision-objects "<glob>"`; they become mesh
colliders and are not rendered. `--animator-controller <path> --animator-default <clip>` writes an Animator
Controller with one state per animation clip of the model for the prefab:

```
unity command art import --source C:/models/SM_Crate_01.glb --destination Assets/Art/Crate/SM_Crate_01.glb --prefab Assets/Art/Crate/SM_Crate_01.prefab --target-size 1 --collider box
```

Render the object alone, with its own lights and no shadows, so that the open scene does not change the picture:

```
unity command art review --asset Assets/Art/Crate/SM_Crate_01.prefab --output-dir reviews/crate --views front,top,three_quarter --turntable-frames 8
```

The tests run in the Editor: add the package to `"testables"` in the project's manifest, then
`unity command test run --filter-type Assembly --filter LuGG.GameArt.Editor.Tests`. Set `GAMEART_TEST_GLB` to a GLB
file in the Editor's environment to include the import test that uses a real model.

## Requirements

Blender 5.3, uv, and optionally Unity 6 with the Pipeline package and glTFast, glTF-Validator, gltfpack and
glTF-Transform (see Quick start). Paths are passed in, nothing is expected on `PATH`.

## Tests

```
set GAMEART_BLENDER=<path to blender.exe>
set GAMEART_GLTF_VALIDATOR=<path to gltf_validator.exe>
set GAMEART_TOOLS_DIR=<directory with gltf-transform installed>
set GAMEART_GLTFPACK=<path to gltfpack.exe>
uv run pytest
```

Tests that need Blender or one of the tools are skipped when their variables are not set.

## License

GPL-3.0-or-later, see `LICENSE`.
