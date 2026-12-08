# Paint building blocks

`gameart/blender/paint.py` shapes and colours a dense copy of a mesh by functions, as the high-poly of a
high-to-low bake. It replaces sculpt and paint brushes where the structure and the colour can be described. It has
no look of its own. `skills/organic-and-painted` describes how to work with it. Lengths are metres; colours are
sRGB values of 0..255.

| Function | What it does |
|---|---|
| `dense_copy(obj, levels, name, collection=None)` | A new object: the mesh subdivided `levels` times (Catmull-Clark) with the subdivision applied and no materials. The source is not changed |
| `shape_and_colour(obj, function)` | Calls `function(points, normals)` with the (N, 3) vertex positions and unit normals in object space. It returns `(displacement, colours)`: (N,) metres along the normal or `None`, and (N, 3) sRGB colours or `None`. The colours go into the colour attribute `gameart_paint` |
| `attribute_material(name, roughness, metallic=0.0)` | A material whose base colour is that attribute; `bake --high` reads it |
| `value_noise(points, scale, seed=0)` | Smooth noise of 0..1 with cells of `scale` metres; the same points give the same values |
| `fractal_noise(points, scale, octaves, seed=0)` | Sum of `value_noise` at halving scales and strengths, 0..1 |
| `mix(first, second, amount)` | Blend two colours by an (N,) amount, clamped to 0..1; returns (N, 3) |

Scale the points before a noise call to stretch the pattern: `points * (6, 6, 1)` gives furrows along Z. Build
patterns that follow a part in that part's own coordinates, for example height and angle around a trunk.

## Bake

```
blender --background --factory-startup uv.blend --python gameart/blender/run.py -- bake --low SM_Stump_01 --high Stump_high,Cap_high --maps base_color,normal,roughness --profile art-profile.json --textures-dir textures --material-name M_Stump_01 --save baked.blend
```

`base_color` takes the painted colours of the high objects, `normal` the difference between their shape and the
low mesh. `bake.cage_extrusion` and `bake.max_ray_distance` must cover the largest displacement; texels whose rays
miss stay at the fill value.

## Limits

- Vertex colours: the finest detail is the spacing of the dense copy's vertices. Raise `levels` for finer
  structure; the bake size limits what arrives.
- No brush strokes, no likeness, no motif that cannot be written as a function of position.
- Decimating the baked low mesh with `lod` method `collapse` moves its UVs, so a pattern breaks on the lower
  levels. Method `meshopt` keeps the UV seams in place (`docs/lod-collision.md`); the levels still differ from
  level 0, by how much is measured (`lod_base_color_error_mean`).
