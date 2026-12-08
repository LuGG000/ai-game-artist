---
name: check-textures
description: Measures texture images (base colour, normal, roughness, metallic, AO, emission, packed ORM) with the toolkit's `texture-check` command and judges them against the PBR value ranges of the game's art profile. Use after baking or importing textures, when a texture looks too dark, too bright, wrongly encoded or inconsistent with its other maps, or before accepting textures for an asset.
---

# Checking textures

`texture-check` measures images and writes numbers; it never decides what is acceptable. Value ranges (how dark a
base colour may be, how much of a metallic map may be mid-grey) are rules in the game's art profile on measurement
ids, and the bounds that define "dark", "lit" or "mid" are arguments or settings (`textures.*`). Do not invent such
limits: read them from the profile or ask the user. Definitions of every id are in `docs/texture-checks.md`.

Run every command as
`blender --background --factory-startup --python gameart/blender/run.py -- texture-check ...`.
The result goes to `--output` or to stdout as one line that starts with `gameart `.

## Steps

1. Check all maps of one asset in one call, so that one profile class judges them together:
   ```
   texture-check --image textures/SM_Crate_01_BaseColor.png --role base_color --image textures/SM_Crate_01_Normal.png --role normal --image textures/SM_Crate_01_ORM.png --role orm --packed orm --asset SM_Crate_01 --profile art-profile.json
   ```
   Roles: `base_color`, `normal`, `roughness`, `metallic`, `ao`, `emission`, `orm`, `mask`. A packed image needs
   its channels: `--packed NAME` (from `bake.packing.NAME` in the profile) or `--channels ao,roughness,metallic`.
   Pass `--metallic-mid-low/--metallic-mid-high`, `--ao-dark-below`, `--emission-lit-above` only with the values
   the profile or the user gave; without them those ids are left out and a rule on them is reported as
   `not_measured`.
2. Read the last document (the combined one): ids are prefixed with the role, for example
   `base_color_luminance_srgb_p05`, `normal_length_error_max`, `metallic_mid_fraction`, `ao_dark_fraction`, and
   `sizes_equal`. Exit code 1 means a rule failed; the `rules` list names it with its value. 2 is a usage or profile
   error.
3. Interpret what the numbers say without limits of your own:
   - `base_color_luminance_srgb_p05/p95` are on the 0..255 scale of PBR reference charts.
   - A normal map with `normal_green_mean` mirrored around 0.5 compared with the other maps of the game has the
     wrong green convention; `normal_length_error_max` high means unnormalised vectors; `normal_negative_z_fraction`
     above 0 means broken blue; `normal_flat_fraction` near 1 means a map with no detail.
   - `normal_strength_p95` is the tilt in degrees.
   - Texels no UV island covers are black or hold the bake's fill value (`bake.fill`), and both distort the
     statistics: a median can be the fill value. Measure only the used texels with `--mask-image` (white where
     islands are; the bake writes it as the map `coverage`) or `--mask-alpha`.
4. After a fix (re-bake, change of a map, other levels), run the same command again and compare the numbers.

## Rules

- Report the measured values next to the rule that failed; never relax a rule or change a bound to make a texture pass.
- Images are read as stored (values in the file), also for sRGB maps; do not convert them first.
- `texture-check` works on any PNG, not only on textures baked here.
