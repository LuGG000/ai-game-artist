---
name: export-asset
description: Exports a finished Blender asset (with its LOD levels, collision meshes and sockets) to GLB, glTF or FBX with the game's export settings, then checks the file against the Blender source. Use after modelling, baking and measuring an asset, when assets have to be written for the engine, or when an exported file looks different from the model.
---

# Export an asset from Blender

`export` writes one file per asset and compares it with the Blender source: triangles, materials, size, pivot and
UV layers, measured by reading the file and by importing it again. It assumes nothing: every export value comes
from the game's art profile (`settings.export`, see `docs/settings.md`) or from `--set`, never from this skill.

## Steps

1. Measure the asset first and fix what the profile rejects (`validate-asset` skill). Apply scale and rotation,
   and add LOD levels, a collision mesh and sockets, with the `lod-and-collision` skill; they are exported as
   children of the asset root. Headless, the export needs the file that holds these changes (`--save`).
2. Make sure the profile has an `export` group for the asset's class. If it has none, ask the user which engine
   it is for. `profiles/examples/unity-export.json` is an example for Unity with glTFast; copy values from it
   only when the user agrees.
3. Export. `--object` can be repeated, `--all-meshes` takes every mesh without parent, `--collection NAME` takes
   every object without parent in a collection:
   ```
   blender --background --factory-startup asset.blend --python gameart/blender/run.py -- export --object SM_Crate_01 --profile art-profile.json --output-dir out --output export.json
   ```
   A single value can be set for one run with `--set export.tangents=false`; it wins over the profile.
4. Read the result: `verified`, `export_checks` (each `source` against `exported`, `equal`), `vertices` (reported
   only, seams split vertices) and `measurements` (`export_*_delta`). Exit code 1 means a check or a profile rule
   failed, 2 means a setting is missing (the message names the key).
5. For glTF, run the validator on the file (`gltf_validator -o out/SM_Crate_01.glb`) and import it into the engine
   with the `import-3d-asset` skill.

## When verification fails

- `triangles` or `bounds_*` differ: the modifiers are not applied (`export.apply_modifiers`) or an object that
  counts in the source is not in the file. Fix the setting, not the comparison.
- `material_names` differ: two materials share a name or a slot is empty.
- `uv_layers` or `uv_sets_max` differ: the exporter dropped a UV map; check the mesh has a UV map on every part.
- Everything differs by a factor: the scene unit scale is not 1.

## Rules

- Never turn a check off to make an export pass. `--no-verify` is for a format that cannot be checked.
- Do not change a setting that shapes the file (format, axes, scale) without the user's or the profile's word.
- FBX is checked by importing it again in Blender only; look at it in the engine as well.
- Everything about the check is in `docs/export.md`.
