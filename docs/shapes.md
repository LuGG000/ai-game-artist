# Shape building blocks

`gameart/blender/shapes.py` builds hard-surface parts as closed shells, inside Blender (headless or live). It has
no sizes and no look of its own; every dimension is an argument. `skills/model-shapes` describes how to model with
it, `examples/power_cell/model_power_cell.py` is a complete model.

A shell is a stack of rings with the same number of vertices. Neighbouring rings are joined by quads (a band),
the first and the last ring are closed by a cap. Lengths are metres.

| Function | What it gives |
|---|---|
| `rounded_rect(half_x, half_y, radius, corner_segments)` | An outline in the XY plane, counter-clockwise. `radius` equal to one half size gives a pill, equal to both a circle. `corner_segments` is even |
| `inset(outline_arguments, distance)` | The arguments of `rounded_rect` for the outline moved inwards by a distance |
| `fillet(z_start, inset_start, radius, segments, outward)` | `(z, inset)` points of a quarter circle for a loft profile. `outward=True` rounds a lower edge (the inset shrinks while z rises), `False` an upper edge |
| `arch_path(half_span, foot_z, arc_z, arc_radius, arc_segments)` | `(point, tangent)` pairs of an arch in the XZ plane, for `tube` |
| `Builder.loft(outline_arguments, profile, materials, cap=..., matrix=None, seam_column=0, cap_seams=(True, True))` | A shell: the outline repeated at every `(z, inset)` of `profile`. `materials` has one name per band; the caps take the first and the last. `matrix` places it, its local Z is the loft direction |
| `Builder.tube(path, radius, segments, material, cap=..., cap_seams=(True, True))` | A round tube along a path in the XZ plane. `segments` is a multiple of 4, at least 8 |
| `Builder.to_object(name, materials, sharp_angle_degrees=..., collection=None)` | The mesh object: outward normals, smooth faces, edges above the angle marked sharp, seams marked. `materials` maps every used name to a Blender material |

## Caps

| `cap` | Faces | Cost |
|---|---|---|
| `"fan"` | One triangle per ring vertex around a vertex in the middle | Fewest triangles. The middle vertex has an edge to every ring vertex and the triangles of a long outline are slivers: `vertex_valence_max` and `triangle_face_min_angle_degrees` of `measure` show it |
| `"grid"` | Quads only, from the four sides of the outline (a Coons patch) | More triangles: a rounded rectangle with `n` corner segments gets `(n + 1) * (n + 1)` quads |

## Seams

The builder marks the rim of each cap and one column of band edges per shell (`seam_column`, a ring vertex
index) as UV seams. `cap_seams=(True, False)` leaves the rim of the last cap unmarked, so the cap stays in one
UV island with its wall; that keeps a narrow part from becoming an island a few pixels wide. Run the `uv` command
with `uv.seams.clear` false so these seams stay, and `uv.seams.from_material_borders` true to cut between bands
of different materials.

## Limits

- An inset may not turn the outline into a pill or a circle on some rings only: the rings would differ in
  vertex count. Keep `radius - inset` above 0 and below the smaller half size on every ring.
- `tube` paths lie in the XZ plane; place the result with the object's transform or build the path there.
- No booleans, no bevel modifier, no subdivision: what the functions return is the final mesh.
