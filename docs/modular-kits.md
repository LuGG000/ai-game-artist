# Modular kits

A modular kit is a set of pieces (walls, floors, corners, pipes) that snap together on a grid without gaps. `kit-check`
measures how well each piece and each pair of neighbours fits, `kit-snap` moves a piece onto the grid. Nothing is
built in: the grid, the pivot convention, the tolerance and the lip band come from arguments or from the game's art
profile (`kit` settings, `settings.md`), and a missing value is an error (exit code 2) that names the key. Whether a
number is acceptable is decided by the profile's rules (`profiles.md`), not by the tool.

```
blender --background --factory-startup kit.blend --python gameart/blender/run.py -- kit-check --object SM_Wall_A --object SM_Wall_B --neighbour SM_Wall_A:+x:SM_Wall_B --profile art-profile.json --seam-class kit_seam
blender --background --factory-startup kit.blend --python gameart/blender/run.py -- kit-snap --object SM_Wall_A --vertices --profile art-profile.json --save kit_snapped.blend
```

## Settings

| Key | Argument | Meaning |
|---|---|---|
| `kit.grid` | `--grid N` or `--grid X,Y,Z` | Cell size in metres, one number or `[x, y, z]` |
| `kit.pivot` | `--pivot` | Where the origin of a piece must sit: `base_center`, `bounds_min` or `center`; the names of `pivot.origin` |
| `kit.tolerance` | `--tolerance` | Metres a coordinate may be off a grid line and still count as on it, and how far two vertices of a seam may be apart and still meet |
| `kit.border_band` | `--border-band` | Metres; a vertex nearer than this to a bounding plane but not on it is a lip |
| `uv.texture_size` | `--texture-size` | Optional, only for `kit_seam_texel_density_ratio` |

`kit-snap` needs `kit.grid`, and `kit.tolerance` with `--vertices`.

## Conventions of the measurement

Everything is measured in world space and in metres, with modifiers evaluated, like `measure`.

- **The grid of a piece starts at the minimum corner of its bounding box.** A piece is a block of whole cells; where
  its origin sits in the world is the business of `kit.pivot`. The lines of the grid therefore do not move when
  the pivot is changed, and a 1-cell piece with its origin at the centre is on grid. Placing pieces in the
  world on the grid (`kit-snap` snaps the location to multiples of the grid from the world origin) is a
  separate step.
- **A bounding plane** is one of the six faces of the axis-aligned bounding box. A vertex lies on it when it is within
  1e-5 m, the measuring precision. An axis along which the piece has no extent has no sides.
- **A border vertex** lies on a bounding plane. Its in-plane coordinates are those of the two other axes.

## Piece measurements

| Id | Meaning |
|---|---|
| `kit_size_cells_x/y/z` | Bounds size divided by the grid |
| `kit_size_off_grid_max` | Largest distance in metres of a bounds size from a whole number of cells |
| `kit_pivot_offset` | Distance of the origin from where `kit.pivot` says it must sit |
| `kit_border_vertices_off_grid` | Border vertices with an in-plane coordinate further than `kit.tolerance` from a grid line: they would not meet a neighbour's vertices. A vertex on two planes is checked for the coordinates of both |
| `kit_border_vertices_off_plane` | Vertices that are not on a bounding plane but nearer than `kit.border_band` to the nearest one: lips and dents that cause gaps or z-fighting |
| `kit_open_borders`, `kit_open_border_sides` | The sides (`-x`, `+x`, `-y`, `+y`, `-z`, `+z`, in this order) across which the surface is open: a boundary edge (one face only) lies on the plane and its face leaves it. A boundary edge along a face that lies in the plane does not open it |

A profile rule on `kit_open_borders` and `kit_open_border_sides` can require which sides are open: `{"equals": 2}`
for the count; `{"allowed": ["-x", "+x"]}` passes when every open side is one of those.

## Seam measurements

`kit_seam_*` are measured for a copy of piece B placed against a side of piece A, as `kit-check --neighbour A:SIDE:B`
with `SIDE` one of `+x -x +y -y +z -z`. B is moved so that its facing bounding plane meets that of A and its
minimum corner is level with the one of A on the other two axes. `A:SIDE:B@90` turns B about the vertical (z) axis by
90 degrees first; the angle is a multiple of 90, negative or above 270 allowed (`@-90`, `@180`), and a corner piece
gets its second leg that way without a rotated copy in the scene. The objects are not changed. The report of a seam
has the asset name `A|SIDE|B` (`A|SIDE|B@90` when turned); its rules come from the class named by `--seam-class` (without it, the class the
pieces use). The kit settings of a seam are those of piece A.

| Id | Meaning |
|---|---|
| `kit_seam_unmatched_vertices` | Border vertices of A on that side without a border vertex of B within `kit.tolerance`, plus the same from B's side |
| `kit_seam_gap_max` | Largest distance in metres between the two border profiles. A profile is the outline of the piece on the plane: the edges on the plane that belong to at most one face lying in the plane. Each edge is sampled at 32 evenly spaced points and the distance to the nearest edge of the other profile is taken, from A to B and from B to A. Left out when a piece has no such edge |
| `kit_seam_normal_angle_max_degrees` | The shading seam: how different the shading normals at the border look. For every matched border vertex pair, each corner normal (smooth or flat as the mesh is shaded, custom normals included) of the faces of A that continue across the plane at that vertex is compared with the corner normals of B at the matched vertex, and the smallest angle counts; the same from B to A. The value is the largest of those angles. Corner normals, not averaged vertex normals, so that the triangulation of a piece does not matter: two flat walls of the same cross-section give 0, a smooth wall against a flat one gives the real difference (a box corner: 54.7 degrees). The faces lying in the plane are hidden by the neighbour. Left out without matched vertices |
| `kit_seam_texel_density_ratio` | Texel density of A over that of B along the border: the mean of `sqrt(UV area / world area) * texture size` over the faces that touch the border edges and do not lie in the plane, weighted by world area. Left out unless both pieces have UVs and a texture size is given. It does not need `uv.texel_density`, which is a target: the ratio compares the two pieces |

The sampling and the comparison of positions are exact for straight borders; the gap of a curved border is as exact
as the 32 samples per edge.

## kit-snap

`kit-snap --object NAME` moves the location of the object, in world space, to the nearest multiples of the grid. With
`--vertices` it also moves border vertices: each in-plane coordinate that is off a grid line by more than the
measuring precision and at most `kit.tolerance` moves onto the line. Interior vertices (not on a bounding plane) never
move, and neither do coordinates that are further off than the tolerance. The result is the `measure` document of
the object with `location_move` (metres), `vertices_moved` and `vertex_move_max` (metres). Vertex snapping needs a
mesh without modifiers and shared by no other object. `--save` keeps the change.

## In a live Blender

```
from gameart.blender import kit
kit.measure_kit_piece(obj, [0.5, 0.25, 1.0], 0.005, "base_center", 0.005)
kit.measure_kit_seam(obj_a, obj_b, "+x", 0.005, rotation_degrees=90)
kit.snap_kit_piece(obj, [0.5, 0.25, 1.0], 0.02)
```

Selection, active object and mode are restored; the checks change nothing.

## Verified

`tests/test_blender_kit.py` builds walls of 2 x 1 x 3 cells with deliberate defects (3 mm too wide, a border vertex
1 cm off a line, a 2 mm dent, missing end faces, a bumped border, smooth shading, different UV scales) and compares
every id with the number computed by hand, also flat walls of different triangulation and a neighbour turned by 90
degrees. Not covered: pieces with sheared transforms, curved
borders, and seams of pieces of different sizes (they are aligned at the minimum corner).
