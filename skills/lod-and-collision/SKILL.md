---
name: lod-and-collision
description: Builds LOD levels, a collision mesh, sockets and a clean pivot for a Blender asset with the toolkit's `lod`, `collision`, `pivot`, `apply-transforms` and `sockets` commands, and measures the result. Use when an asset needs lower-detail levels, a physics collider, attachment points, or its origin or transforms fixed before export.
---

# LOD levels, collision, pivot and sockets

The commands change the asset in the open Blender file and measure what they built. They assume nothing: methods,
ratios, collision kind and name, origin and socket pattern come from the game's art profile (`settings`, keys in
`docs/settings.md`) or from the user, never from this skill. Details and what is verified are in
`docs/lod-collision.md`.

Run every command as
`blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> ...`.
The result goes to `--output` or to stdout as one line that starts with `gameart `. A headless run changes the
scene in memory only: add `--save changed.blend` to `lod`, `collision`, `pivot` and `apply-transforms` to keep the
result, and give that file to the next command. In a live Blender nothing needs saving.

## Steps

1. Fix the transforms and the pivot first, so that everything else is built on them:
   ```
   apply-transforms --object SM_Crate_01 --rotation --scale
   pivot --object SM_Crate_01 --origin base_center
   ```
   Check `pivot_to_lowest_point`, `pivot_to_center_xy`, `scale_applied` and `rotation_applied` in the result and
   `world_bounds_shift` (0 means nothing moved in the world). Use the origin the profile's `pivot.origin` names.
2. Build the LOD levels. The asset becomes an empty `SM_Crate_01` with the levels as children, named by the
   profile's `lod.name` (`--name-pattern`), for example `SM_Crate_01_LOD0`, `SM_Crate_01_LOD1`, ...:
   ```
   lod --object SM_Crate_01 --ratios 0.5,0.25 --method collapse --profile art-profile.json
   ```
   The pattern, with `{name}` and `{index}`, is the convention of the engine or its importer, so take it from the
   profile or the user; Unity's `art import --lod-screen-heights` of this toolkit expects the suffix `_LOD<n>`
   (`{name}_LOD{index}`). Later commands find the levels by the custom property `gameart_lod_level`, not by the
   name.
   Read `levels`: `requested` against `triangles` and `ratio`, `lod_triangles` and `lod_ratios`. Running it
   again replaces the levels above level 0.

   The method is the profile's (`lod.method`). What to know when the user asks which one fits:
   - `collapse` moves UVs, so a texture with a pattern (baked or painted) breaks on the lower levels.
   - `meshopt` keeps UV seams in place and is the method for textured assets. It needs `lod.error_limit`, the
     three `--preserve-*` options (seams and sharp equal) and gltfpack (`python -m gameart tools` shows whether
     this machine has it). It does not carry vertex groups, shape keys or colour attributes and refuses such a
     mesh. It stops at the error limit, so check `ratio` against `requested`.
   - `planar` needs the three `--preserve-*` options; `collapse` and `unsubdivide` refuse a true value.

   Every level is compared with level 0: `lod_surface_distance_max` (Blender units) and
   `lod_base_color_error_mean` / `_p95` (sRGB distance of the base colour at the same place; missing when a
   base colour cannot be read, then `base_color_not_compared` says why). Judge them with the profile's rules,
   and still render each level alone (`look --object <level name>`) and compare it with level 0; report a break
   as a defect of that level.
3. Build the collision mesh (after the levels, so it is a child of the root):
   ```
   collision --object SM_Crate_01 --kind convex_hull --set collision.name='{name}_COL'
   ```
   `decimated_hull` also needs `--max-triangles`. Judge `collision_volume_ratio` (1 is a box, lower is tighter)
   and `collision_max_distance` (metres) with the profile's rules; do not choose a limit yourself. Engines limit
   convex colliders (`docs/engines.md`): compare `collision_triangles` with the limit of the game's engine and
   say so when a hull is above it.
4. Create the sockets as empties named by the profile's `sockets.pattern` (for example `SOCKET_Hand`), parented to
   the asset root, then check them:
   ```
   sockets --object SM_Crate_01 --pattern 'SOCKET_*'
   ```
5. Measure the whole asset again (`measure`) and export it with the `export-asset` skill; the levels, the
   collision mesh and the sockets travel in the same file under one root.

## Rules

- Never pick a ratio, kind, name, triangle limit or origin because it looks reasonable. Ask the user, or read the
  profile; a missing value is an error the command reports with the key.
- Do not delete or edit level 0 by hand to make a level fit; change the settings and build again.
- A `--set KEY=VALUE` is for one run; changes that should last belong in the profile.
- Collision meshes carry the custom property `gameart_collision` and are not rendered in Blender, but glTF has no
  such flag; check how the engine treats a mesh with the collision name.
