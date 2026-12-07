# Measurements

Measurement ids are the keys of a profile's rules. Ids are lower snake case. Lengths are metres, angles are
degrees. A tool that adds a measurement adds a row here.

The same id means the same thing in every source, so one rule can be checked in Blender, in the GLB and in Unity.

| Id | Type | Meaning | Sources |
|---|---|---|---|
| `name` | string | Asset name | gltf |
| `triangles` | integer | Triangle count after triangulation | gltf |
| `vertices` | integer | Vertex count as stored by the source; differs between Blender and exported files because seams split vertices | gltf |
| `materials` | integer | Number of materials used | gltf |
| `ngons` | integer | Faces with more than four vertices | - |
| `non_manifold_edges` | integer | Edges that do not belong to exactly two faces | - |
| `bounds_max` | number | Largest side of the bounding box | gltf |
| `pivot_to_lowest_point` | number | Height of the lowest point above the origin (glTF: relative to the origin of the single root node) | gltf |
| `meshes` | integer | Mesh instances in the default scene; a mesh used by two nodes counts twice | gltf |
| `primitives` | integer | Mesh primitives in the default scene, instances counted; each one is a draw call | gltf |
| `material_names` | list of strings | Names of the materials used by the scene's primitives | gltf |
| `texture_count` | integer | Number of images in the file | gltf |
| `texture_sizes` | list of integers | Longer side in pixels of every image whose size can be read (PNG, JPEG) | gltf |
| `texture_sizes_unknown` | integer | Images in another format, so their size is not in `texture_sizes` | gltf |
| `texture_max_size` | integer | Largest value in `texture_sizes`; 0 without readable images | gltf |
| `textures_non_power_of_two` | integer | Images whose width or height is not a power of two | gltf |
| `image_mime_types` | list of strings | MIME type declared for every image | gltf |
| `animations` | integer | Number of animations | gltf |
| `skins` | integer | Number of skins | gltf |
| `uv_sets_max` | integer | Most UV sets (`TEXCOORD_n`) on one primitive | gltf |
| `has_tangents` | bool | Any primitive has a `TANGENT` attribute | gltf |
| `has_vertex_colors` | bool | Any primitive has a `COLOR_0` attribute | gltf |
| `extensions_used` | list of strings | glTF `extensionsUsed` | gltf |
| `extensions_required` | list of strings | glTF `extensionsRequired` | gltf |
| `file_size_bytes` | integer | Size of the file on disk | gltf |
| `bounds_x`, `bounds_y`, `bounds_z` | number | World-space size of the bounding box along each axis; glTF axes, Y is up | gltf |
| `validator_errors`, `validator_warnings`, `validator_infos`, `validator_hints` | integer | Issue counts of the Khronos glTF-Validator | gltf |
| `validator_messages` | list of strings | `"<code> <pointer>"` for every validator error and warning | gltf |

The "Sources" column lists the tools that produce the id; it is filled in as the tools are added.
