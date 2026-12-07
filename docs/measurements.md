# Measurements

Measurement ids are the keys of a profile's rules. Ids are lower snake case. Lengths are metres, angles are
degrees. A tool that adds a measurement adds a row here.

The same id means the same thing in every source, so one rule can be checked in Blender, in the GLB and in Unity.

| Id | Type | Meaning | Sources |
|---|---|---|---|
| `name` | string | Asset name | blender |
| `triangles` | integer | Triangle count after triangulation | blender |
| `vertices` | integer | Vertex count as stored by the source; differs between Blender and exported files because seams split vertices | blender |
| `faces` | integer | Face count before triangulation | blender |
| `quads` | integer | Faces with exactly four vertices | blender |
| `ngons` | integer | Faces with more than four vertices | blender |
| `triangle_faces` | integer | Faces with exactly three vertices | blender |
| `non_manifold_edges` | integer | Edges that do not belong to exactly two faces; includes boundary edges and loose edges | blender |
| `boundary_edges` | integer | Edges that belong to exactly one face | blender |
| `loose_vertices` | integer | Vertices that belong to no edge | blender |
| `loose_edges` | integer | Edges that belong to no face | blender |
| `zero_area_faces` | integer | Faces with a world-space area below 1e-10 square metres | blender |
| `inconsistent_normals` | integer | Faces wound against the consistent orientation of their surface; the outward orientation for closed surfaces, the majority for open ones | blender |
| `poles_over_5` | integer | Vertices with more than five edges | blender |
| `poles_3` | integer | Vertices with exactly three edges whose edges all belong to exactly two faces | blender |
| `scale_applied` | boolean | The object scale is 1 on every axis; with child meshes, for all of them | blender |
| `rotation_applied` | boolean | The object has no rotation; with child meshes, for all of them | blender |
| `scale_x`, `scale_y`, `scale_z` | number | Object scale on one axis; negative when mirrored | blender |
| `bounds_x`, `bounds_y`, `bounds_z` | number | Size of the world-space bounding box on one axis, in metres | blender |
| `bounds_max` | number | Largest side of the bounding box | blender |
| `pivot_to_lowest_point` | number | Height of the lowest point above the origin; negative when the lowest point is below it | blender |
| `pivot_to_center_xy` | number | Horizontal distance from the origin to the centre of the bounding box | blender |
| `materials` | integer | Number of materials used by at least one face | blender |
| `material_names` | list of strings | Names of the used materials | blender |
| `empty_material_slots` | integer | Material slots without a material, used or not | blender |
| `modifiers` | integer | Modifiers still on the object; the other ids are measured with them applied | blender |
| `uv_layers` | integer | Number of UV layers | blender |
| `uv_out_of_bounds_faces` | integer | Faces with a UV coordinate outside 0..1 in the active UV layer | blender |
| `uv_overlapping_faces` | integer | Faces whose UV area overlaps the UV area of another face; touching along an edge is not overlapping | blender |
| `uv_coverage` | number | Fraction of the 0..1 UV square covered by faces | blender |
| `uv_raster_resolution` | integer | Edge length of the sample grid behind `uv_overlapping_faces` and `uv_coverage`; overlaps and gaps smaller than one cell are not seen | blender |
| `uv_zero_area_faces` | integer | Faces with a UV area below 1e-9 square UV units | blender |
| `uv_density_min`, `uv_density_max`, `uv_density_mean` | number | UV units per metre, square root of UV area over world area per face; the mean is weighted by world area | blender |
| `texture_size_used` | number | Texture side in pixels behind the texel density; given by the caller or taken from the largest image of the used materials | blender |
| `texel_density_min`, `texel_density_max`, `texel_density_mean` | number | Pixels per metre, the UV density times `texture_size_used`; absent when no texture size is known | blender |
| `custom_normals` | boolean | The mesh has custom split normals | blender |
| `sharp_edges` | integer | Edges marked sharp | blender |
| `uv_seams` | integer | Edges marked as UV seam | blender |

The UV ids except `uv_layers` are absent when a measured mesh has no UV layer. The "Sources" column lists the
tools that produce the id; it is filled in as the tools are added.

## Blender source

`gameart/blender/measure.py` measures an object with its modifiers evaluated, in world space and in metres (scene
unit scale applied). Child meshes of the object are measured together with it. See `README.md` for how to run it.
