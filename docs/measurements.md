# Measurements

Measurement ids are the keys of a profile's rules. Ids are lower snake case. Lengths are metres, angles are
degrees. A tool that adds a measurement adds a row here.

The same id means the same thing in every source, so one rule can be checked in Blender, in the GLB and in Unity.

| Id | Type | Meaning | Sources |
|---|---|---|---|
| `name` | string | Asset name | unity |
| `triangles` | integer | Triangle count after triangulation. In Unity: summed over every mesh instance of the object, all LOD levels included | unity |
| `vertices` | integer | Vertex count as stored by the source; differs between Blender and exported files because seams split vertices | unity |
| `materials` | integer | Number of materials used | unity |
| `ngons` | integer | Faces with more than four vertices | - |
| `non_manifold_edges` | integer | Edges that do not belong to exactly two faces | - |
| `bounds_max` | number | Largest side of the bounding box | unity |
| `pivot_to_lowest_point` | number | Height of the lowest point above the origin | unity |
| `meshes` | integer | Mesh instances: mesh filters and skinned mesh renderers that have a mesh | unity |
| `submeshes` | integer | Submeshes summed over all mesh instances | unity |
| `renderers` | integer | Renderer components, inactive ones included | unity |
| `material_names` | list of strings | Names of the distinct materials | unity |
| `shader_names` | list of strings | Names of the distinct shaders of those materials | unity |
| `texture_count` | integer | Distinct textures referenced by the materials | unity |
| `texture_sizes` | list of integers | Larger side in pixels of each distinct texture, as imported | unity |
| `texture_max_size` | integer | Largest entry of `texture_sizes`; 0 without textures | unity |
| `textures_non_power_of_two` | integer | Textures whose width or height is not a power of two | unity |
| `bounds_x` | number | Size along X of the world-space renderer bounds of an instance at the origin | unity |
| `bounds_y` | number | Size along Y of the same bounds | unity |
| `bounds_z` | number | Size along Z of the same bounds | unity |
| `pivot_to_center_xz` | number | Horizontal distance from the origin to the centre of the bounds | unity |
| `uv_sets_max` | integer | Most UV sets present on one mesh | unity |
| `has_uv2` | boolean | Every mesh has a second UV set (lightmap UVs); false without meshes | unity |
| `has_tangents` | boolean | Every mesh has tangents; false without meshes | unity |
| `has_vertex_colors` | boolean | Every mesh has vertex colours; false without meshes | unity |
| `colliders` | integer | Collider components | unity |
| `collider_types` | list of strings | Distinct collider component type names, sorted | unity |
| `lod_levels` | integer | LOD levels of the LODGroup; 0 without one | unity |
| `skinned_meshes` | integer | Skinned mesh renderers | unity |
| `bones` | integer | Distinct bone transforms used by the skinned mesh renderers | unity |
| `blend_shapes` | integer | Blend shapes summed over the skinned meshes | unity |
| `meshes_readable` | integer | Meshes with read/write enabled | unity |
| `importer` | string | Type name of the Unity importer of the source asset; `none` for objects that come from no asset | unity |
| `missing_materials` | integer | Renderer material slots that are empty or use the error shader | unity |

The "Sources" column lists the tools that produce the id; it is filled in as the tools are added.
