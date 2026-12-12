# Sculpt brushes

`run.py -- sculpt` shapes a mesh with brush strokes written in a JSON file. It needs no viewport: Blender's own
sculpt operators (`bpy.ops.sculpt.brush_stroke`) cannot run in a headless Blender (tested on 5.3: the operator's poll
fails without a 3D view), so the brushes are written as functions of position in `gameart/blender/sculpt.py`.

```
blender --background --factory-startup head.blend --python gameart/blender/run.py -- sculpt --object Head --strokes strokes.json --symmetry-x --save head_v2.blend
```

## Strokes

A list of strokes, applied in order. Keys:

| Key | Needed | Meaning |
|---|---|---|
| `brush` | yes | `draw`, `inflate`, `smooth`, `grab`, `pinch`, `crease`, `flatten` |
| `points` | yes | World positions `[x, y, z]`. A single point is one stamp; several points are a line |
| `radius` | yes | World units |
| `strength` | yes | See the brushes |
| `falloff` | yes | `smooth` (smoothstep), `linear`, `sphere`, `constant` |
| `spacing` | for several points, except `grab` | Distance between stamps as a share of the radius |
| `snap` | no | `true` moves every point onto the closest point of the surface first |
| `invert` | no | `true` pushes in (`draw`, `inflate`, `crease`) |

A missing or unknown key is an error that names the stroke. There are no defaults: how hard and how wide is the
caller's decision.

## Brushes

| Brush | What it does |
|---|---|
| `draw` | Moves the vertices along the weighted average normal of the area by `strength` x `radius` x falloff |
| `inflate` | The same along each vertex's own normal |
| `smooth` | Moves each vertex towards the mean of its edge neighbours by `strength` x falloff |
| `grab` | Moves the vertices under the first point by the vector from the first to the last point, times falloff; `strength` is not used (it must still be above 0) |
| `pinch` | Pulls the vertices towards the stroke along the surface by `strength` x falloff |
| `crease` | `pinch` and a push in along the normal at once: a groove |
| `flatten` | Moves the vertices towards the plane through the point with the area normal |

Normals are read once per stroke, so a long line of stamps pushes along the surface as it was when the stroke began.

## Options

- `--symmetry-x` also stamps every stroke mirrored at the object's local YZ plane.
- `--mask-group GROUP` lets a vertex move by its weight in the vertex group; `--invert-mask` by one minus it.
- `--save` writes the changed file; without it the change is lost.

## Using it

1. The brush moves vertices, so the mesh needs enough of them. Subdivide first (`paint.dense_copy`, a Subdivision
   modifier applied, or `retopo --recipe voxel`).
2. Find the place: `look` pictures and the bounding box of the object (`measure`) give the world positions.
3. One stroke list per correction round. Keep it next to the model script; rerun from the file before it.
4. Look again (`look --environment studio`), then carry on to retopology and the bake (`source-organic`,
   `organic-and-painted`).

Not included: a colour brush, dynamic topology, masks painted with a brush. A pose of a hand-held brush, the feeling
for a likeness and the eye stay with the person; the strokes make a correction cheap, not good by themselves.
