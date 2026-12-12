---
name: source-organic
description: Gets an organic or character base mesh from a library (Poly Haven, Sketchfab, Poly Pizza) or from the Blender MCP's generator instead of building it from functions, then turns it into a game asset. Use for creatures, characters, plants, rocks, food and other forms that functions and shape blocks cannot make look right, or when the user wants a starting point to correct.
---

# Source an organic mesh, then make it a game asset

Functions and shape blocks (`model-shapes`, `organic-and-painted`) do hard surfaces and simple soft forms well. A face, a
body or a form with character is often better started from a mesh that already has it. This skill is that route. The
result is a dense, untextured-for-the-game mesh: it still goes through the whole loop (`asset-loop`).

## Steps

1. **Look for one.** `mcp__blender__search_assets` with the kind of object; then `mcp__blender__import_asset`. Check the
   licence the search reports against the game's rules (`studio-rules`) and write it, with the source and the
   asset's id, into the game's asset list or art notes. An asset whose licence you cannot read is not used.
2. **Or generate one.** `mcp__blender__generate_3d` (text or image, one object, 1 to 3 minutes). It may cost the user
   a credit: ask before the first call and say what for. Prefer an image made to the game's style guide over a bare
   text prompt. A generation is one object, never a scene or several parts to assemble.
3. **Put it in place.** Imported and generated models arrive at any scale and position. Read `world_bounding_box` from
   the result, scale to the size the task or profile asks for, apply the scale, set the origin and put it on the
   ground. Name it as the profile's class pattern asks. Save the file in the game's own folder.
4. **Look and measure.** `mcp__blender__look` from several sides, then `measure` and `diagnose`. Typical defects of
   sourced meshes: holes, loose parts, doubled faces, flipped normals, many materials, huge textures.
5. **Correct the form** where it misses the style guide: `sculpt-and-brush` when it exists, otherwise `bpy` by hand
   (proportional edit, shrinkwrap, lattice, mirror). Pictures decide, as in `critique-asset`.
6. **Retopology**: `retopology` skill to the budget of the profile, with `shrinkwrap` and `transfer-normals` so the
   low-poly keeps the shape. Keep the dense mesh as the high-poly of the bake.
7. **UVs and bake**: `uv-pipeline`, then `bake-textures` with `--low` and `--high`, so the colours and the normal
   map of the source land on the game mesh. Check them with `check-textures`.
8. **Rig and animate** if it moves: `rig-and-skin`, `animation-clips`.
9. Continue with the LOD, export and engine steps of `asset-loop`, then `critique-asset` and `signoff`.

## Limits

- The look of a sourced mesh is not the game's look until step 5 and the bake have changed it; judge it against the
  style guide, not against how good the source looks.
- Generated meshes often have unusable topology and baked-in lighting in the texture. Treat their texture as a
  reference to repaint or re-bake, not as the final base colour, unless the style guide allows it.
- Nothing here is automatic: each step is a decision the profile and the pictures back up.
