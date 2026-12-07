---
name: bake-textures
description: Bakes texture maps (base colour, normal, roughness, metallic, ambient occlusion, emission, curvature, thickness, material id) from an object's materials or from high-poly objects onto a low-poly object in headless Blender, optionally packing channels and building a glTF-ready material. Use when an asset needs baked textures, when high-poly detail must go onto a game mesh, or before exporting an asset with procedural materials.
---

# Bake textures

Every value of a bake (size, samples, margin, maps, packing, ray distances) comes from the game's art profile or an
argument; the tool has no defaults and stops with exit code 2 naming a missing key. Read `docs/bake.md` of the
toolkit for how each map is made and `docs/settings.md` for the keys. Never invent values: take them from the
profile (`python -m gameart settings --profile art-profile.json --asset <name>`), or ask the user.

A bake is slow: run it as a job (skill `long-jobs`), never through the Blender MCP socket.

## Steps

1. Check what the profile resolves to for the asset with `python -m gameart settings`. If `bake` keys are missing,
   ask the user or add them to the profile (skill `create-art-profile`). A high-to-low bake also needs
   `bake.cage_extrusion` and `bake.max_ray_distance`; a `thickness` map needs `bake.thickness_distance`.
2. Check the object's UVs with the Blender `measure` command (`uv_overlapping_faces`, `uv_out_of_bounds_faces`, see
   `docs/measurements.md`); a bake onto overlapping or out-of-range UVs gives bad textures.
3. Start the bake as a job. Self bake of the object's own materials:

   ```
   python -m gameart job start --jobs-dir build/jobs --name bake -- "<blender.exe>" --background --factory-startup --python-exit-code 1 asset.blend --python gameart/blender/run.py -- bake --object SM_Crate_01 --profile art-profile.json --textures-dir textures --output bake.json --material-name M_Crate_01 --save baked.blend
   ```

   High-poly onto low-poly: `--low SM_Rock_low --high SM_Rock_high` (or `--low SM_Rock_low --pair-suffixes
   _high,_low` when the names follow that convention), with `--cage-extrusion` and `--max-ray-distance` in metres
   unless the profile has them.
4. Poll or wait with `job status` / `job wait <id> --timeout 120`; `progress.step` names the map in work.
5. Read `bake.json`: every written image with path, size, colour space and maps or channels, the device used (a
   `device_note` says when the GPU was not available), and `maps_not_in_material`.
6. Look at the textures (open the PNGs, or build the review sheet) before exporting: seams, a flat normal map where
   detail was expected (rays too short, extrusion too small), black areas around islands (add `bake.fill` or raise
   `bake.margin_pixels`).
7. Export the saved `.blend` and validate the glTF as usual (skill `validate-asset`).

## Rules

- `--material-name` replaces the object's materials with the baked one; leave it out to only write textures.
- Change the profile, not the call, when a value should hold for the whole game; arguments are for one-offs.
- `height` is not available; do not promise it.
