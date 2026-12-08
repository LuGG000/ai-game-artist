# LOD levels, collision meshes, pivots and sockets

Four Blender-side tools shape an asset for the engine. Like every tool that changes an asset they have no built-in
value: each value comes from the game's art profile (`settings`, see `docs/settings.md`) or from an argument, and
an argument wins. A value that is neither is an error (exit code 2) that names the key. `--set KEY=VALUE` sets any
setting for one run. All commands run as

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> --object SM_Crate_01 [--profile art-profile.json] [--output result.json]
```

and give a measurement document, or with `--profile` a report that judges it. The Python functions work in a live
Blender, for example through the Blender MCP. A headless run changes the scene in memory only: `lod`, `collision`,
`pivot` and `apply-transforms` take `--save changed.blend`, which writes the file after the change, and the next
command opens that file.

## Asset structure

An **asset root** is the object that names the asset. With LOD levels it is an empty `<name>` whose children are
the levels, named by the pattern `lod.name`, for example `<name>_LOD0`, `<name>_LOD1`, ... The pattern is the
convention of the engine or of its importer; the Unity package (`art import --lod-screen-heights`) expects the
suffix `_LOD<n>`, so use `{name}_LOD{index}` for Unity. Other engines read other names (`docs/engines.md`). Collision meshes and sockets are children of the root as well, so `export` writes the
whole asset to one file (`docs/export.md`): one root node, the levels, the collision mesh and the sockets below it.
Build the LOD levels first, then collision and sockets. Every tool accepts the root, a level or the plain mesh.

**Measuring an asset with levels.** `measure` measures what the asset looks like: for a root with levels that is
level 0, with the other levels and the collision objects left out, so `triangles` is the triangle count of level 0
and `name` is the name of the root. A level object measured directly also reports the name of its root, so the
profile's `name` rule applies to it, and adds `lod_level`, its index. `measure --all-levels` measures the whole
asset instead: the sum of all levels and the collision objects, which is what the exported file holds (`export`
verifies against that sum). In Python this is `measure_object(obj, as_asset=True)`; without the argument the object
and everything below it is measured.

## LOD levels: `lod`

```
lod --object SM_Crate_01 --ratios 0.5,0.25 --method collapse --name-pattern '{name}_LOD{index}'
lod --object SM_Crate_01 --set lod.levels='[{"triangles": 400}]' --set lod.name='{name}.lod{index}'
```

`build_lods(obj, levels, method, preserve, name_pattern)` works on a mesh object. `name_pattern` (`--name-pattern`,
`lod.name`) has the placeholders `{name}`, the name of the asset root, and `{index}`, the level with 0 for the
original mesh. It must contain `{index}` so that every level gets its own name; a pattern without it, or with
another placeholder, is an error (exit 2) that names `lod.name`. No pattern is built in.

- A plain mesh object `<name>` is **wrapped**: it is renamed to the name of level 0, and a new empty `<name>` is created at
  its place with its parent, location, rotation and scale. LOD0 keeps an identity transform below the root, so
  nothing moves in the world and `measure_object` of the root gives the numbers the original had.
- The other levels are decimated copies of LOD0 with the same transform and collections. Each level is made from
  LOD0, never from the level before it. They get the number of their position in `lod.levels`.
- **Levels are recognised by a custom property, not by their name.** Every level object, LOD0 included, carries
  `gameart_lod_level` with its index. `lod`, `collision`, `sockets` and the others find the levels of an asset, and
  the root of a level, by that property, so they work without knowing the pattern, and a later command or a
  rebuild may use a different one. The pattern only names. Objects named like a level but without the property are
  not levels. A `.blend` file whose levels were built before this property existed has none; add it to each level
  (`obj["gameart_lod_level"] = n`) before using these commands on it.
- Building again **replaces** the levels 1 and up, also fewer of them, and never touches LOD0 or its children. LOD0
  keeps the name it has, even when the pattern changed. An object that carries the property is replaced whatever
  its name; any other object with the name of a new level is an error.
- Levels are given by `--ratios` (`collapse` and `meshopt`) or `lod.levels`, one entry per level: `{"ratio": r}`
  is a share of the triangles of LOD0, `{"triangles": n}` an absolute count, both for `collapse` and `meshopt`;
  `{"angle": degrees}` for `planar`; `{"iterations": n}` for `unsubdivide`.
- The result lists LOD0 and every level with the `requested` target, the `triangles` and `ratio` reached, the
  `difference` from level 0 and the full `measure_object` numbers, and the measurements `lod_levels`,
  `lod_triangles`, `lod_ratios` and the three difference lists below. Triangles are those of the level's own mesh.
  The Decimate modifier ends within a few triangles of a ratio request (the tests allow 2 percentage points);
  `planar` and `unsubdivide` have no triangle target, so the ratio is only reported.

### Methods

| Method | How | Use it for |
|---|---|---|
| `collapse` | Edge collapse of Blender's Decimate modifier | Meshes whose texture has no pattern, or none at all |
| `planar` | Dissolves faces that lie in one plane | Hard-surface meshes with large flat areas |
| `unsubdivide` | Undoes subdivision steps | Meshes that are a subdivided grid |
| `meshopt` | gltfpack's simplifier (meshoptimizer) on a temporary glTF copy of level 0 | Meshes with a baked or painted texture: UV seams stay where they are |

The options to keep features of the mesh:

| Setting | `collapse`, `unsubdivide` | `planar` | `meshopt` |
|---|---|---|---|
| `lod.preserve_uv_seams` | not available | do not dissolve across seams and UV borders (delimit `SEAM` and `UV`) | true: seams and hard edges collapse only along themselves; false: also across them (`-sp`) |
| `lod.preserve_sharp` | not available | delimit `SHARP` | the same switch as `lod.preserve_uv_seams`; the two must be equal |
| `lod.preserve_boundaries` | not available | do not dissolve boundaries | every vertex of an open border stays (`-slb`) |

"Not available" is the Decimate modifier's: edge collapse has only a vertex group weight and no seam or boundary
option, so a `true` value is an error and no option is ever dropped silently. `planar` and `meshopt` need all three
set. Material borders are not delimited by `planar`; `meshopt` keeps them. Look at `uv_seams`, `sharp_edges` and
`boundary_edges` of each level to see what survived: `planar` merges collinear seam edges, so the seam is kept but
its edge count can fall.

**`collapse` moves the texture.** It cannot keep UV seams, so the UVs next to a seam slide: a texture with a
pattern (bark, bricks, a painted motif) shows a break on the lower levels that level 0 does not have. Use
`meshopt` for such assets.

**`meshopt`** also needs `lod.error_limit` (`--error-limit`), the largest error as a share of the size of the
mesh, and the gltfpack executable: `--gltfpack PATH`, else the entry `gltfpack` of the machine file
(`python -m gameart tools`). The simplifier stops at the error limit, so a level can keep more triangles than
requested; `ratio` of the level shows what was reached. The level takes a round trip through a temporary glTF
file, which carries positions, normals, every UV layer and the material of every face:

- The normals come back as custom normals, so a level shades like level 0 also where level 0 used sharp edges.
- Vertices at the same place are welded again (glTF stores one vertex per UV and normal), so a closed mesh stays
  closed. Seams are marked where the UVs of two faces differ along an edge, sharp edges where their normals do.
- Shape keys, vertex groups (so skinned meshes) and colour attributes are not carried; a mesh that has them is
  refused. Use `collapse` for those.

### How far a level is from level 0

Every level is compared with level 0, whatever the method:

- `lod_surface_distance_max`: the largest distance between the two surfaces, in Blender units, measured from
  20 000 points on each to the other, so a part that vanished counts too.
- `lod_base_color_error_mean` and `lod_base_color_error_p95`: 20 000 points spread evenly over the level have a
  base colour (a constant or the texture at their UV); the nearest point of level 0 has one too. The distance of
  the two colours in sRGB (0..255 per channel; black to white is 441.7) is the error of the point. The mean and the
  value 95 % of the surface stays below are reported. Lighting and the normal map play no part.

Each is a list with one entry per level, level 0 first with 0; a rule on it (`"max"`) judges every level. The
colour lists are missing when a base colour cannot be read (a face without a material, or a colour that is neither
a constant nor an image texture); the result then says why in `base_color_not_compared`.

Measured on a tree stump with painted bark (2864 triangles, levels at 50 % and 25 %): `collapse` gave a mean
colour error of 5.25 and 9.17, `meshopt` 2.36 and 5.75, and the break that the pictures of the `collapse` levels
showed was gone. The surface of the `meshopt` levels lies further from level 0 (4.5 and 11.4 mm against 3.6 and
7.3 mm): it gives up some shape to keep the texture. The numbers do not replace the picture: render each level
alone (`look --object <level>`) and compare it with level 0.

## Collision meshes: `collision`

```
collision --object SM_Crate_01 --kind convex_hull --set collision.name='{name}_COL'
collision --object SM_Crate_01 --kind decimated_hull --max-triangles 64 --set collision.name='UCX_{name}_00'
```

`build_collision(obj, kind, name_pattern, max_triangles)` builds one mesh from the visual meshes of the asset (the
levels above LOD0 and other collision meshes are left out), in the local space of the root:

- `box`: the bounding box in the axes of the root, 12 triangles.
- `convex_hull`: the convex hull of all vertices (`bmesh.ops.convex_hull`).
- `decimated_hull`: a hull of at most `collision.max_triangles` triangles. The hull is collapsed, the surviving
  vertices are hulled again, and this repeats (at most 8 times) until the limit holds, so the result is convex but
  can reach slightly outside the full hull. If no hull fits, it is an error.

The object is a child of the asset root, named by `collision.name` (`{name}` is the root's name; no pattern is
built in), not rendered (`hide_render`), shown as wire frame and marked with the custom property
`gameart_collision`. A collision mesh of the same name is replaced; any other object with that name is an error.

How tightly it fits is measured, so that a profile can judge it:

- `collision_volume_ratio`: volume of the collision mesh over the volume of the box of the visual meshes, in the
  axes of the root. 1 for a box. For an L-shaped prism of 3 m2 footprint in a 2 x 2 m box, the hull has a
  footprint of 3.5 m2, so the ratio is 0.875.
- `collision_max_distance`: the largest distance in metres from a sample point of the visual meshes to the
  collision surface. The samples are every vertex, every edge midpoint and every face centre, and each is looked up
  exactly in a BVH tree of the collision triangles. More than 200 000 samples are thinned out by taking every n-th.
  A dent that no sample lies in is not seen. A sample inside the collision volume counts with its distance to the
  surface, so a notch in a hull shows as a distance.
- `collision_triangles` and `collision_bounds_x`, `_y`, `_z`.

The engine does not know that a collision mesh is not visual: glTF has no such flag, so the file carries the name.
Unity's `art import --collision-objects "<glob>"` turns the child objects named like the glob into mesh colliders and
removes their renderers; pass the glob that fits `collision.name`.

## Pivot and transforms: `pivot`, `apply-transforms`

```
pivot --object SM_Crate_01 --origin base_center
apply-transforms --object SM_Crate_01 --rotation --scale
```

`set_pivot(obj, origin)` moves the origin. `origin` is `base_center` (centre of the world box in X and Y, lowest
height), `center`, `bounds_min` or a world position `x,y,z` (a list in `pivot.origin`). The box is that of the
evaluated meshes of the object and its children. Mesh and children stay where they are in world space, which
`world_bounds_shift` of the result proves; it is not 0 only when a modifier depends on the origin. Verify with
`pivot_to_lowest_point` and `pivot_to_center_xy`.

`apply_transforms(obj, location, rotation, scale)` bakes the chosen parts into the mesh: the part becomes identity,
the geometry and the children keep their world place, a negative scale flips the faces. Name each part with its
own flag; without one it is an error. The mesh of a shared object cannot be changed; make it single-user first.

## Sockets: `sockets`

```
sockets --object SM_Crate_01 --pattern 'SOCKET_*'
```

A socket is an empty that is a direct child of the asset root and whose name matches `sockets.pattern`. Create it
in Blender like any empty; it is exported as a node, so the engine finds it by name. `list_sockets(obj, pattern)`
returns each socket's name, `location` and `rotation_degrees` (Euler XYZ) relative to the root, and the command
the measurements `sockets` (count) and `socket_names`. A profile rule requires sockets with
`"sockets": { "min": 2 }` or limits their names with `"socket_names": { "allowed": ["SOCKET_Hand"] }`.

## Verified and not verified

Verified by tests: the ratios and triangle targets on an icosphere, replacing levels, `meshopt` on a wavy sphere
with a checker texture (ratios reached, mesh closed, a mean colour error below 60 % of that of `collapse`, stopping
at the error limit) and on a cube with flat faces and two materials (8 vertices, 12 sharp edges, both materials on
their faces, the name of the UV layer), the difference numbers against two squares 0.25 m apart in red and blue, levels named by another
pattern (found again by a rebuild, by `collision` and by `export`), the errors for a pattern without `{index}` and for
a missing `lod.name`, `planar` with and without
seam preservation, the refusal of unsupported options, hull and box of a cube and an L-shaped prism against hand
computed numbers, the triangle limit of a decimated hull, pivot and transforms with a child that stays in place,
sockets and a profile rule on them, and the export of the crate with two levels, a hull and a socket.

Not verified: `unsubdivide` on anything but a plain grid (only that it reduces triangles), `collapse` levels of
objects with several materials or custom normals (collapse drops custom normals), `meshopt` with several UV layers
or with open borders (`lod.preserve_boundaries`), shape keys and armatures, wrapping an object
that has a non-object parent type, and the Unity import of the exported asset.
