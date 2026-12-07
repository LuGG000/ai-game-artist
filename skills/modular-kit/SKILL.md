---
name: modular-kit
description: Checks that the pieces of a Blender modular kit (walls, floors, corners, pipes) snap together on a grid without gaps, and snaps pieces and their border vertices onto the grid, with the toolkit's `kit-check` and `kit-snap` commands. Use when kit pieces are built, before they are exported, or when a seam between two pieces shows a gap, z-fighting or a shading line.
---

# Modular kits

`kit-check` measures every piece and every pair of neighbours, `kit-snap` fixes what is only slightly off. They
assume nothing: the grid, the pivot convention, the tolerance and the lip band come from the game's art profile
(`kit.*` settings, keys in `docs/settings.md`) or from the user, never from this skill. The method and every id are
in `docs/modular-kits.md`.

Run every command as
`blender --background --factory-startup kit.blend --python gameart/blender/run.py -- <command> ...`.
The result goes to `--output` or to stdout as one line that starts with `gameart `. A headless run changes the scene
in memory only: add `--save snapped.blend` to `kit-snap` to keep the result and give that file to the next command.

## Steps

1. Measure the pieces and the seams that matter. Name each pair as `A:SIDE:B`, where B is placed against the side
   (`+x -x +y -y +z -z`) of A. Add `@90` (a multiple of 90 degrees) to turn B about the vertical axis first, for
   example `SM_Corner_A:+y:SM_Wall_A@90` for the second leg of a corner; no rotated copy is needed:
   ```
   kit-check --object SM_Wall_A --object SM_Wall_B --neighbour SM_Wall_A:+x:SM_Wall_B --profile art-profile.json
   ```
   Without `--profile` pass `--grid`, `--pivot`, `--tolerance` and `--border-band`; ask the user for values you do
   not find in the profile. Seam rules usually live in a class of their own: add `--seam-class kit_seam`.
2. Read the pieces first:
   - `kit_size_cells_*` must be whole numbers, `kit_size_off_grid_max` 0: a piece that is not whole cells never
     meets its neighbours. Fix the model, not the grid.
   - `kit_pivot_offset` is the distance of the origin from where `kit.pivot` wants it; fix it with
     `pivot --object NAME --origin <kit.pivot>` (see the `lod-and-collision` skill).
   - `kit_border_vertices_off_grid` counts border vertices that would not meet a neighbour's vertices;
     `kit_border_vertices_off_plane` counts lips and dents that cause gaps or z-fighting.
   - `kit_open_border_sides` lists the sides the surface is open across; compare with the sides the piece is meant
     to connect on.
3. Read the seams: `kit_seam_unmatched_vertices` (vertices that find no partner within the tolerance, T-junctions
   included), `kit_seam_gap_max` (metres), `kit_seam_normal_angle_max_degrees` (a visible shading line) and, with
   `--texture-size`, `kit_seam_texel_density_ratio` (1 means the textures match).
4. Snap what is only slightly off: the location always, border vertices with `--vertices`, which moves coordinates
   that are off a grid line by at most `kit.tolerance`:
   ```
   kit-snap --object SM_Wall_A --vertices --profile art-profile.json --save snapped.blend
   ```
   The result reports `location_move`, `vertices_moved` and `vertex_move_max`. A large `vertex_move_max` is a
   modelling error that snapping hides: look at the picture (`diagnose-asset-pictures` skill) before accepting it. Then run
   `kit-check` again on `snapped.blend`.
5. A seam is judged by the profile's rules on the ids above, never by your own limit.

## Rules

- Never pick a grid, tolerance, band or pivot because it looks reasonable; a missing value is an error that names
  the key.
- `kit-snap --vertices` needs a mesh without modifiers that no other object shares; apply or make it single-user
  first.
- The grid of a piece starts at the minimum corner of its bounds, and a seam aligns the two pieces at their minimum
  corners; pieces of different sizes next to each other are measured at that alignment.
