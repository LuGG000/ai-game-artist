# Measurements

Measurement ids are the keys of a profile's rules. Ids are lower snake case. Lengths are metres, angles are
degrees. A tool that adds a measurement adds a row here.

The same id means the same thing in every source, so one rule can be checked in Blender, in the GLB and in Unity.

| Id | Type | Meaning | Sources |
|---|---|---|---|
| `name` | string | Asset name | - |
| `triangles` | integer | Triangle count after triangulation | - |
| `vertices` | integer | Vertex count as stored by the source; differs between Blender and exported files because seams split vertices | - |
| `materials` | integer | Number of materials used | - |
| `ngons` | integer | Faces with more than four vertices | - |
| `non_manifold_edges` | integer | Edges that do not belong to exactly two faces | - |
| `bounds_max` | number | Largest side of the bounding box | - |
| `pivot_to_lowest_point` | number | Height of the lowest point above the origin | - |

The "Sources" column lists the tools that produce the id; it is filled in as the tools are added.
