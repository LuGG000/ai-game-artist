# Retopology recipes and the edge-flow check

Assets often start as dense or messy meshes: sculpts, models from image-to-3D services, boolean results. `retopo`
turns such a mesh into a low-poly with a budget that comes from the game's art profile, and measures how far the
result lies from the source. `edge-flow` measures how a mesh is built, which tells whether it deforms and shades
well. Like every tool of this repository they have no built-in value: each value comes from an argument or from the
profile's `settings` (keys in `docs/settings.md`), an argument wins, and a value that is neither is an error (exit
code 2) that names the key. What counts as good is a profile rule on the measurements (ids in
`docs/measurements.md`), never a number in the code. Both run as

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> --object NAME [--profile art-profile.json] [--output result.json]
```

The Python functions `build_retopo`, `measure_deviation` and `measure_edge_flow` of `gameart/blender/retopo.py` work in
a live Blender, for example through the Blender MCP. A headless run changes the scene in memory only: `retopo` takes
`--save changed.blend`.

## Recipes: `retopo`

```
retopo --object SM_Rock_High --recipe quadriflow --name '{name}_low' --target-faces 1500 --profile art-profile.json --save out.blend
retopo --object SM_Rock_High --recipe voxel --voxel-size 0.02 --target-triangles 3000
retopo --object SM_Rock_High --recipe decimate --ratio 0.1 --shrinkwrap --transfer-normals
```

The source object is never modified. The result is a new object with the evaluated mesh (modifiers applied) of the
source as input, the source's transform, parent and collections, and the custom property `gameart_retopo` (the name
of the source). Running again with the same name replaces the result; an object of that name that is not a result is
an error. A failed run leaves nothing behind. The asset of the report is the source object: profile class, overrides
and rules are matched against its name.

| Recipe | What it does | Needs |
|---|---|---|
| `quadriflow` | Blender's QuadriFlow remesh (`object.quadriflow_remesh`, mode `FACES`): an all-quad mesh | `retopo.target_faces` and the six `retopo.quadriflow.*` options |
| `voxel` | Voxel remesh (`object.voxel_remesh`), then, if `retopo.target_triangles` is set, a collapse decimate to it | `retopo.voxel_size` (metres) and the four `retopo.voxel.*` options; with a triangle target also `retopo.decimate.use_symmetry` |
| `decimate` | Collapse decimate (`Decimate` modifier, type `COLLAPSE`) | exactly one of `retopo.target_triangles` and `retopo.ratio`, and `retopo.decimate.use_symmetry` |

`--target-faces`, `--target-triangles`, `--ratio`, `--voxel-size` and `--recipe` are the arguments of the same
settings; a target on the command line replaces the profile's other kind of triangle target (`--ratio` drops
`retopo.target_triangles` and the other way round). Any other key is given with `--set retopo.quadriflow.seed=3`.
Keys of recipes that are not used may stay in the profile, so one profile can describe all recipes.

Options each recipe offers in Blender 5.3, which is all that can be set. A key that a recipe needs and that is
missing is an error; none has a default:

- `quadriflow`: `use_symmetry` (`use_mesh_symmetry`), `preserve_sharp`, `preserve_boundary`, `preserve_attributes`,
  `smooth_normals`, all booleans, and the integer `seed` (0 or more). The operator aims at the face count and ends
  within some percent of it, usually below: 4.8 percent below at 1000 faces and 20 percent below at 2000 faces on a
  closed sphere of 20480 triangles (see Verified). A mesh QuadriFlow cannot process, for example one made of
  separate triangles, ends with exit code 2 and Blender's reason: `The recipe 'quadriflow' failed: QuadriFlow:
  Remeshing failed`.
- `voxel`: `adaptivity` (0 or more), `fix_poles`, `preserve_volume`, `preserve_attributes`. The voxel size is
  converted into the local units of the object, so the object needs the same scale on every axis; otherwise it is an
  error that asks to apply the scale.
- `decimate`: the collapse type of the Decimate modifier has `use_symmetry` with `symmetry_axis` (`X`, `Y` or `Z`,
  needed when symmetry is on), a vertex group weight and a triangulate option. The vertex group weight is not
  offered here; triangulating is the post step `triangulate`. Seams, sharp edges and boundaries cannot be preserved
  by the collapse (as in `docs/lod-collision.md`), so there is no setting for them.

## Post steps

Every post step is off unless its setting says `true` (or, for the merge, gives a distance); nothing is implied by
another step. They run after the recipe, in this order, and each one changes only what it is named for:

| Order | Step | Setting | What it does |
|---|---|---|---|
| 1 | merge by distance | `retopo.merge_distance` (metres) | `Weld` modifier, mode `ALL`: vertices closer than the distance become one |
| 2 | shrinkwrap | `retopo.shrinkwrap`, with `retopo.shrinkwrap_method` (`NEAREST_SURFACEPOINT` or `NEAREST_VERTEX`), `retopo.shrinkwrap_mode` (an enum of the `Shrinkwrap` modifier's `wrap_mode`, for example `ON_SURFACE`) and `retopo.shrinkwrap_offset` (metres) | Moves the vertices of the result onto the source surface, the source being the target |
| 3 | triangulate | `retopo.triangulate`, with `retopo.triangulate_quad_method` and `retopo.triangulate_ngon_method` (enums of the `Triangulate` modifier) | Splits all faces with four or more vertices |
| 4 | transfer normals | `retopo.transfer_normals`, with `retopo.transfer_normals_mapping` (an enum of the `DataTransfer` modifier's `loop_mapping`, for example `POLYINTERP_LNORPROJ`) | Custom normals of the source onto the result (modifier `Data Transfer`, loop data `CUSTOM_NORMAL`, mix mode `REPLACE`, factor 1, object transforms respected), so the low-poly shades like the high-poly. `custom_normals` of the result is then true |

`--merge-distance` and `--shrinkwrap`, `--triangulate`, `--transfer-normals` (each also as `--no-...`) set the
switches from the command line. The enums are read from the running Blender, so a value that this version does not
know is an error that lists the valid ones. The other methods of the Shrinkwrap modifier (`PROJECT`, `TARGET_PROJECT`)
need projection axes and are not offered.

**UV transfer is left out on purpose.** No recipe keeps the topology of the source, and a UV transfer by nearest
point or by interpolation is wrong wherever a face of the result straddles a seam of the source. There is no
`retopo.transfer_uvs`. Unwrap the result with `uv` and bake the detail with `bake`. The `decimate` recipe keeps the UV
layers (distorted at seams). `quadriflow` and `voxel` results have none unless `preserve_attributes` is true; Blender
then projects the attributes of the source, the UV layers among them, by nearest point, which
is wrong where a face straddles a seam (verified that the layer arrives, not how good the UVs are).

Shrinkwrap helps when an earlier step moved vertices off the surface, for example a large merge distance. It does
not improve the result of a recipe whose vertices already lie on the surface: the `voxel` output lies exactly on the
source surface, and for a collapse or a QuadriFlow mesh the deviation is mostly the sag of the faces between the
vertices, which the shrinkwrap makes slightly larger. Judge it with `retopo_max_distance` and `retopo_mean_distance`.

## The result

```
{ "asset": "SM_Rock_High", "name": "SM_Rock_High_low", "recipe": "quadriflow",
  "settings": { "recipe": "quadriflow", "name": "{name}_low", "target_faces": 1500, "quadriflow.seed": 0, ... },
  "requested": { "target_faces": 1500 },
  "reached": { "faces": 1432, "triangles": 2864, "triangle_ratio": 0.14 },
  "measurements": { ... }, "rules": [ ... ], "passed": true }
```

`settings` lists every key that was read, with the value that was used (switches that were not set show `false`).
`requested` is the target of the recipe, `reached` the faces and triangles of the result and its triangles as a
share of the source's. `measurements` are those of `measure_object` for the result plus the deviation ids below;
with `--profile` the document is the report of `gameart.profile` with rules, errors and `passed`, and the exit code is 1
when a rule fails.

### Deviation from the source

All three are measured on the evaluated meshes, in world space, in metres.

- `retopo_max_distance`, `retopo_mean_distance`: two sets of sample points are looked up exactly in a BVH tree of the
  other mesh's triangles. The vertices and face centres of the result go against the source surface, which shows where
  the result lies off the source. The vertices of the source go against the result surface, which shows parts of the
  source that the result does not cover (a missing handle, a hole). The maximum is the largest distance of either set;
  the mean is the mean of the two set means, so the denser mesh does not decide it. More than 200 000 points per set
  are thinned out by taking every n-th. A dent that no sample lies in is not seen.
- `retopo_volume_ratio`: volume of the result over the volume of the source, only when both are closed (every edge
  belongs to exactly two faces). Below 1 means the result lost volume.

## Edge flow: `edge-flow`

```
edge-flow --object SM_Rock_Low --profile art-profile.json
edge-flow --object SM_Hero --joints Hip,Knee --joint-weight-min 0.1 --joint-weight-max 0.9
```

Measurements only, of the evaluated mesh of each named object (`--object` can be repeated, `--all-meshes` takes every
mesh without parent), in world space and metres. Rules on the ids of `docs/measurements.md` decide what is good.

- Face types: `quad_ratio`, `triangle_ratio`, `ngon_ratio`, each over all faces.
- Poles: `poles_3`, `poles_5` (interior vertices, all of whose edges have two faces, with exactly three or five edges),
  `poles_over_5` (vertices with more than five edges, as in `measure`) and `pole_ratio`, all poles over the vertices.
  The counting code is shared with `measure`.
- Edge lengths: `edge_length_min`, `edge_length_max`, `edge_length_mean`.
- Quad quality, without quads left out: `quad_aspect_max` and `quad_aspect_mean` (longest over shortest edge of a
  quad), `quad_skew_max_degrees` (largest deviation of a corner angle from 90 degrees) and `face_planarity_max_degrees`
  (largest angle between the normals of the triangles 0-1-2 and 0-2-3 of a quad; a triangle without area counts as
  90 degrees). Quads with an edge shorter than 1e-9 m are left out of these four (`zero_area_faces` finds them).
- Edge loops: `edge_loops_closed`, and `edge_loop_length_min` and `edge_loop_length_max` (metres, sum of the edge
  lengths) of the closed loops; the lengths are left out without a closed loop. A loop is a chain of edges that runs
  straight on at every vertex: at an interior vertex with exactly four edges, each with two faces, it continues on the
  edge that shares no face with the edge it came in on. At a vertex with exactly two boundary edges the boundary edges
  continue each other, so an open border is a loop and a tube without caps has one closed loop per ring of vertices.
  Everywhere else, at poles, at other valences and at non-manifold edges, a loop ends. It is closed when it ends
  nowhere. Loops are only measured when the mesh has quads. The loops across triangles of a mostly-quad mesh follow
  the same rule (the ring next to the two poles of a UV sphere is a closed loop).
- Loops at joints, with `--joints` (comma separated vertex groups; the name of a bone is the name of its group) or
  `rig.joint_groups`, and the thresholds `edge_flow.joint_weight_min` and `edge_flow.joint_weight_max`
  (`--joint-weight-min`, `--joint-weight-max`; 0 <= min < max <= 1, both needed with joints): a closed loop lies in the
  transition zone of a joint when every vertex on it has a weight in that group strictly between the thresholds; a
  vertex that is not in the group has weight 0, so it is outside. `joint_loops` has one count per joint in the order of
  `joint_names`, and `joint_loops_min` is the smallest, which a rule such as `{"min": 3}` turns into "at least three
  loops where each joint bends". Without joints these three ids are absent. A joint group that the object does not
  have is an error.

## Verified and not verified

Verified by tests (`tests/test_blender_retopo.py`, Blender 5.3.0): the edge-flow ids on a grid, a stretched and a
sheared grid, a bent quad, a cube, a UV sphere, an open cylinder, a five-triangle fan and a hexagon, all against hand
computed values; joint loops on a tube with two vertex groups; `decimate` hits the triangle target, `voxel` gives a
manifold mesh within half the diagonal of a voxel, `quadriflow` gives only quads within 10 percent of the face
target and reports its failure on separate triangles; the source is identical (vertex coordinates and counts) before
and after, and selection, active object and mode are restored; the shrinkwrap lowers both deviations after a merge;
normal transfer sets `custom_normals`; profile settings are read, arguments override them and a rule on
`retopo_max_distance` gives exit code 0 and 1.

Not verified: sources with shape keys, armatures or several materials (the evaluated mesh is used),
`use_symmetry` on an asymmetric mesh, the effect of `preserve_sharp` and `preserve_boundary` on real assets, and loop
counts on meshes with n-gons or non-manifold edges.
