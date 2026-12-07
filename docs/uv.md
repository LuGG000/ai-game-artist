# UV pipeline

`gameart/blender/uv.py` builds the UV layout of a mesh object in steps that can be run alone or in a chosen order.
Blender's Smart UV Project alone gives islands a few pixels wide for thin faces, wastes space and has no say over
the texel density. Here the cuts come from seams, the size of every island from a texel density, and the places from a
packing that keeps that size and a margin in pixels.

No step has a built-in value. Every value is an argument or a setting of the game's art profile
(`docs/settings.md`, keys under `uv`); the argument wins. A step whose value is in neither stops with exit code 2 and
a message that names the argument and the key. Texture sizes are the side of a square texture in pixels.

The steps work on the stored mesh, so modifiers are not applied; measuring afterwards (`docs/measurements.md`)
evaluates them. Every step restores the selection, the active object and its mode, and the selection of the mesh
elements, and changes only its object. Faces must not be hidden.

## Command

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- uv --object SM_Crate_01 --steps seams,unwrap,density,pack,lightmap --profile art-profile.json --class prop [--save out.blend] [--output result.json] [value arguments]
```

`--steps` lists `seams`, `unwrap`, `density`, `pack`, `lightmap` and `trims`, each at most once, and they run in the
order given. Without `--save` the file on disk is not written; `--save` writes the changed file to the path it names,
which may be the input file. The result is one JSON object per object (an array for several): the `steps` with
the numbers each step returned, and the `measurements` of `gameart/blender/measure.py` after the run, with the
texture size and the lightmap layer taken from the same arguments or settings when they are given. The value
arguments and their keys:

| Step | Argument | Key |
|---|---|---|
| `seams` | `--seams-from-sharp`, `--seams-from-material-borders` (also `--no-...`) | `uv.seams.from_sharp`, `uv.seams.from_material_borders` |
| | `--seams-angle`, `--seams-clear` (optional) | `uv.seams.angle`, `uv.seams.clear` |
| `unwrap` | `--unwrap-method`, `--unwrap-angle` (only for `smart_project`) | `uv.unwrap.method`, `uv.unwrap.angle` |
| `density` | `--texel-density`, `--texture-size` | `uv.texel_density`, `uv.texture_size` |
| `pack` | `--padding-pixels`, `--texture-size`, `--pack-rotate`, `--pack-keep-scale` (optional) | `uv.padding_pixels`, `uv.texture_size`, `uv.pack.rotate`, `uv.pack.keep_scale` |
| `lightmap` | `--lightmap-layer`, `--lightmap-padding-pixels`, `--lightmap-texture-size`, `--pack-rotate` | `uv.lightmap.layer`, `uv.lightmap.padding_pixels`, `uv.lightmap.texture_size`, `uv.pack.rotate` |
| `trims` | `--trims` (a JSON list) | `uv.trims` |

`--pack-keep-scale` left out means: keep the scale exactly when `density` comes before `pack` in `--steps`, because a
packing that rescales undoes the density.

## Steps

In a live Blender the functions are called directly: `from gameart.blender import uv`, then for example
`uv.pack(obj, padding_pixels=8, texture_size=1024, rotate=True, keep_scale=True)`.

- `mark_seams(obj, from_sharp, from_material_borders, angle_degrees=None, clear=False)` marks the seams. Returns
  `seams_before`, `seams` after, and for each criterion asked for the number of edges that meet it
  (`sharp_edges`, `material_border_edges`, `angle_edges`), counted whether or not they were seams already. Edges
  that belong to one face or to more than two never meet the material or angle criterion. Slots that hold the same
  material count as one material.
- `unwrap(obj, method, angle_degrees=None)` unwraps every face into the active UV layer, replacing what the layer
  held. `uv.unwrap_methods()` lists the methods this Blender offers: in 5.3 `angle_based`, `conformal` and
  `minimum_stretch`, which cut along the seams, and `smart_project`, which ignores them and cuts at the given angle.
  Returns the method and the number of islands.
- `normalize_texel_density(obj, texel_density, texture_size)` scales every island, about the centre of its bounding
  box, until the square root of its UV area over its world area, times `texture_size`, is `texel_density` pixels per
  metre. Islands without measurable area are skipped and counted. Nothing moves them apart afterwards, so islands may
  overlap or leave 0..1 until they are packed. Returns `islands`, `skipped_islands`, `texel_density_before` and
  `texel_density_after` (`min`, `max`, `mean` weighted by world area) and `fits_unit_square`. It is false when one
  island is larger than 0..1 or all islands together have more area than 0..1; these are necessary conditions, the
  packing decides. Islands are never shrunk to fit. `fit_scale_factor` then is the factor, below 1, by which the
  density would have to drop to meet both conditions (1 when they hold): choose a larger texture, a lower density or
  split the asset.
- `pack(obj, padding_pixels, texture_size, rotate, keep_scale)` packs the islands into 0..1 with `padding_pixels`
  between islands and between islands and the border, at `texture_size`. `rotate` lets islands turn by multiples of
  90 degrees. With `keep_scale` no island changes size (Blender's pack operator has `scale=False` for this). The
  islands then do not fit when they are too large, and `fits_unit_square` is false and some stay outside 0..1.
  Blender's operator can also leave islands outside 0..1 that would fit (a barrel whose islands covered 65 % of the
  square at the requested density, with 56 to 116 faces outside); then the rectangle packer below takes over.
  Returns `islands`, `coverage` (the sum of the faces' UV areas, which is the covered part of 0..1 when nothing
  overlaps), `fits_unit_square`, `packer` (`blender` or `rectangles`, see below), and `scale_kept` with `island_scale_change`, the largest change of an island's
  density. `scale_kept` is measured, not assumed, so it is also false after a packing without `keep_scale`.
- `make_lightmap_uv(obj, layer_name, padding_pixels, texture_size, rotate)` creates or updates the UV layer
  `layer_name` from a copy of the first layer: the islands are brought to the same texel density and packed, scaled
  together to fill 0..1, so that nothing overlaps and everything is inside 0..1 even when the first layer is stacked or
  tiled. The first layer is not changed and is active, also for rendering, afterwards.
- `fit_faces_to_trim(obj, material_name, rect, fit)` maps the islands of the faces that use the material into the trim
  rectangle `[u_min, v_min, u_max, v_max]`; every island separately, so islands overlap each other on purpose. With
  `fit` `height` the island is scaled uniformly until it is as high as the rectangle and starts at `u_min`; with
  `width` it is as wide and starts at `v_min`; an island that would then leave the rectangle in the other direction
  is scaled down until it fits, centred in the direction it fills only partly, and counted in `islands_limited`.
  `stretch` scales both directions separately to the rectangle. Faces of other materials are not touched, so no island
  may contain faces of other materials: mark seams on material borders and unwrap first. A trim entry in
  `uv.trims` is `{"material": "M_Trim_Wood", "rect": [0, 0.75, 1, 1], "fit": "height"}`.

The packing places islands with Blender's `uv.pack_islands` into the tile 0..1 (`udim_source=ACTIVE_UDIM`) with the
margin as an absolute distance (`margin_method=ADD`, `margin = padding_pixels / texture_size`) and rotation limited to
multiples of 90 degrees (`rotate_method=CARDINAL`) so that the texels of an island stay aligned.

**Rectangle packer.** With `keep_scale`, when the result of Blender's operator leaves a UV outside 0..1, `pack` starts
again from the layout the islands had before and packs the bounding boxes of the islands, each enlarged by the
padding, as rectangles into the square 0..1 minus the padding (MaxRects, best short side fit; the rectangles are
sorted by falling area, longest side, width and height, and the first order that places all of them wins, so the
result is the same on every run). With `rotate` a box may turn by 90 degrees, and the island with it; without it
no island turns. The islands are only moved and turned, never scaled, so the texel density is untouched. The result
says which packer made the layout: `packer` is `blender` or `rectangles`. When the rectangles do not fit either,
Blender's result stays and `fits_unit_square` is false, as before; `fit_scale_factor` of `density` says by how much
the density would have to drop.

Packing bounding boxes wastes room for islands that are not rectangles: an L-shaped, tilted or curved island blocks
its whole bounding box, so the layout can be looser than one that follows the shapes. That is why it only runs when
Blender's result does not fit. `packer: rectangles` in a report tells you that the layout is a box layout.

## Measuring the layout

`measure_object` and `run.py -- measure` gained ids for what these steps change: `uv_islands`,
`uv_island_min_gap_pixels`, `uv_island_min_width_pixels` and, with `lightmap_layer` (`--lightmap-layer`, or
`uv.lightmap.layer` of the profile), `lightmap_uv_overlapping_faces` and `lightmap_uv_out_of_bounds_faces`.

An island is a set of faces connected along edges where both faces have the same UV coordinates (within 1e-5) at both
ends of the edge; faces that touch only at a corner, or lie side by side without sharing coordinates, are different
islands.

`uv_island_min_gap_pixels` rasterises the islands on a grid of one cell per texture pixel (coarser when the triangles
would take more than the sample limit `uv_max_samples`, then only exact to one cell, converted to pixels). A cell
belongs to an island when its sample point lies inside one of its triangles. The gap is the exact Euclidean distance
between the centres of the closest cells of two islands, minus one: the number of empty cells between them. An island
at the border has the number of empty cells between it and the border. The result is therefore exact to about one pixel
(a UV edge that cuts a cell only counts when the sample is inside), islands that touch give 0, and so do islands that
overlap or leave 0..1. The search compares only the boundary cells and visits island pairs in order of the distance
of their bounding boxes, stopping when no pair can be closer, so it stays fast for packed atlases of hundreds of
islands; sparse layouts with very large gaps and very many islands take longer.

## Limits

- The steps and the density use the stored mesh. Islands are found in the active UV layer; the lightmap measurement
  uses the layer by name.
- Edges shared by more than two faces connect the faces that are next to each other in the mesh's storage order.
- The texel density of an island is its average. Faces inside an island stretched by the unwrap keep their own
  density, so the per-face `texel_density_min` and `texel_density_max` of the measurements spread around the target.
- Scaling a layer to a density does not rotate islands, and the trim fit does not rotate them either.
- The island width in `uv_island_min_width_pixels` is that of the axis-aligned bounding box; a thin diagonal island is
  wider than it is.
