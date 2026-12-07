---
name: uv-pipeline
description: Builds the UV layout of a Blender mesh in controlled steps (seams, unwrap, texel density, packing with a pixel margin, lightmap UVs, trim sheets) and checks it with numbers. Use when a model has no UVs, when UV islands are tiny, stacked or wasteful, when the texel density must match the game's, or when a lightmap UV layer or trim sheet mapping is needed.
---

# Build the UV layout

Smart UV Project alone gives 3-pixel-wide islands for thin faces, wastes space and has no say over the texel
density. The `uv` command builds the layout in steps, each with explicit values. Every value comes from an
argument or from the `uv` settings of the game's art profile (keys in `docs/settings.md`, details in
`docs/uv.md`); there are no built-in values, and a missing one stops the command with exit code 2 naming the
argument and the key. Take the numbers from the profile or the user; never from memory or from another game.

## Steps

1. Find the game's art profile (`art-profile.json`). If its `uv` settings lack a value the steps need, ask the
   user for it and add it to the profile (see the `create-art-profile` skill), or pass it as an argument.
2. Mark the cuts first. Seams decide the islands, so mark them on edges that are sharp and on borders between
   materials; add `--seams-angle` only when the user wants more cuts. Give each part that needs its own texture area
   (for example trim-sheet strips) its own material.
3. Run the steps in this order from the toolkit's root; `--steps` takes any subset of
   `seams,unwrap,density,pack,lightmap,trims` and runs them in the order given:
   ```
   blender --background --factory-startup <asset>.blend --python gameart/blender/run.py -- uv --object <name> --steps seams,unwrap,density,pack,lightmap --profile <art-profile.json> [--class <class>] [--target <target>] --save <out>.blend --output <dir>/<name>.uv.json
   ```
   Add any value as an argument, which wins over the profile, for example `--texel-density 512 --texture-size 1024
   --padding-pixels 8`. Without `--save` nothing is written. Use `--save` with the input path only when the user
   wants the file overwritten.
4. Read the result JSON. Per step: `density` returns `fits_unit_square` and `fit_scale_factor`; `pack` returns
   `fits_unit_square` and `scale_kept`. If the islands do not fit, do not lower the density yourself: report the
   numbers and offer a larger texture, a lower density (about `fit_scale_factor` times the current one) or splitting
   the asset, and let the user choose.
5. Check the layout in `measurements` of the same JSON (ids in `docs/measurements.md`): `uv_overlapping_faces` and
   `uv_out_of_bounds_faces` are 0, `uv_island_min_gap_pixels` reaches the padding (one pixel less is raster
   precision), `uv_island_min_width_pixels` is not tiny, `texel_density_min` and `texel_density_max` are near the
   target (faces inside a stretched island deviate; the average of each island is exact), and with a lightmap layer
   `lightmap_uv_overlapping_faces` and `lightmap_uv_out_of_bounds_faces` are 0. Judge them against the profile's
   rules with `run.py -- measure --profile <art-profile.json>` or `python -m gameart evaluate`.
6. Fit trim sheet strips with the `trims` step: `--steps unwrap,trims --trims '[{"material":"M_Trim_Wood","rect":[0,0.75,1,1],"fit":"height"}]'`
   or `uv.trims` in the profile. It moves only the faces of the named materials and does not pack, so the other
   islands may overlap the trim rectangles unless the layout keeps them apart; the trim islands overlap each other
   on purpose.

## Rules

- Keep the first UV layer for the base texture and the lightmap layer second; the command leaves the first layer
  active for rendering.
- Do not pack with `--no-pack-keep-scale` after setting a density; it resizes the islands and undoes the density.
- The command changes only the objects named by `--object`; in a live Blender the functions of
  `gameart/blender/uv.py` can be called one by one on `bpy.data.objects[...]`.
