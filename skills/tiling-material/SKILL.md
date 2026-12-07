---
name: tiling-material
description: Bakes a Blender procedural material to a seamless, tileable texture set with the toolkit's `tile-bake` command, makes noise and Voronoi materials periodic, and measures whether any texture tiles with `tile-check` and a 3 x 3 preview. Use when a floor, wall or trim texture has to repeat without visible seams, or when a tiling texture shows a seam in the engine.
---

# Tiling materials

`tile-bake` bakes a material onto a plane that covers exactly one tile, `tile-check` measures a texture and draws
it 3 x 3. They assume nothing: the world size of a tile, the maps, the resolution, samples, format, device, packing
and fill come from the game's art profile (`tile.size_metres` and the `bake.*` settings, keys in
`docs/settings.md`) or from the user, never from this skill. Definitions, the list of handled nodes and the numbers
that were verified are in `docs/tiling-materials.md`.

Run every command as
`blender --background --factory-startup materials.blend --python gameart/blender/run.py -- <command> ...`.
The result goes to `--output` or to stdout as one line that starts with `gameart `. A bake takes seconds to
minutes: run it as a job for large sizes (`long-jobs` skill). The material in the file is never changed; add
`--save out.blend` to keep the tile plane and the periodic copy `<material>_tile`.

## Steps

1. Bake with the helper and refuse what cannot tile:
   ```
   tile-bake --material M_Rock --make-periodic --require-seamless --profile art-profile.json --textures-dir textures
   ```
   Pass `--tile-size-metres` and the `--size --samples --maps --image-format --device` values you were given when
   the profile does not hold them. A missing value is reported with its key. `--require-seamless` stops with exit
   code 2 before baking when a node is not known to repeat, and names the node and why. Handled: Noise and Voronoi
   textures (rewired by `--make-periodic`), Checker with an even scale, Brick with whole bricks and rows, and
   pointwise nodes between them. Refused: Wave, Magic, Gradient, Image Texture, node groups, Mapping, coordinates
   used anywhere else. Change the material (scale to a whole number, remove the node) or ask the user; do not
   bake without `--require-seamless` to get around a refusal.
2. Read the result: `tile.seamless`, `tile.rewired` (nodes that were changed), `tile.periodic`, `tile.refused`,
   `tile.texel_density` (pixels per metre) and, per image, `measurements`.
3. Check the written files, with the preview to look at:
   ```
   tile-check --image textures/M_Rock_tile_base_color.png --preview preview.png --profile art-profile.json
   ```
   Look at `preview.png` (3 x 3 repeats) with the image tool: seams show as lines at the tile borders, repetition
   as a visible grid of identical blotches. `tile_seam_error_x/y` is about 1 for a texture that tiles and several
   times 1 for a seam; `tile_low_frequency_ratio` is high for large blotches or gradients; `tile_flat` tells a
   flat image. Judge the numbers only with the profile's rules, not with limits of your own.
4. Hard-edged textures (checker, brick, trim sheets) read a high seam error even when they tile, because their
   steps are small except at the edges: trust the preview for them.
5. Use the baked images in the game material (`bake-textures` skill for the glTF material and packing).

## Rules

- Never pick a tile size, texture size or map list because it looks reasonable; ask or read the profile.
- The periodic variant looks like the original at the same scale but is another pattern; show the preview before
  accepting it.
- `tile-check` works on any image, also on textures that were not baked here.
