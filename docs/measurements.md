# Measurements

Measurement ids are the keys of a profile's rules. Ids are lower snake case. Lengths are metres, angles are
degrees. A tool that adds a measurement adds a row here.

The same id means the same thing in every source, so one rule can be checked in Blender, in the GLB and in Unity.

| Id | Type | Meaning | Sources |
|---|---|---|---|
| `name` | string | Asset name. Blender: the name of the asset root, also when a LOD level is measured directly (then `lod_level` is its index) | blender, gltf, unity |
| `lod_level` | integer | Index of the LOD level that was measured directly; only present then | blender |
| `triangles` | integer | Triangle count after triangulation. In Unity: summed over every mesh instance of the object, all LOD levels included. In Blender, an asset root with LOD levels gives level 0 only, collision objects left out; `measure --all-levels` sums every level and the collision objects, as the exported file holds them | blender, gltf, unity |
| `vertices` | integer | Vertex count as stored by the source; differs between Blender and exported files because seams split vertices | blender, gltf, unity |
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
| `vertex_valence_max` | integer | Most edges at one vertex; with child meshes, the largest value. The centre of a triangle fan has as many edges as the fan has triangles | blender |
| `triangle_face_min_angle_degrees` | number | Smallest corner angle of the faces that are triangles before triangulation, so the long quads of a bevel do not count; near 0 for the sliver triangles of a fan cap. Absent without a triangle face | blender |
| `shells` | integer | Connected pieces of the surface over all measured meshes. Vertices at the same place (within 0.000001) count as one, so a part split along its hard edges is one shell. Command `measure` only, and not with `--all-levels` | blender |
| `shell_intersections` | integer | Pairs of shells whose surfaces cut each other: a part stuck into another one. Whether that is wanted is the game's decision (welded, apart, or stuck together); the tool only counts. A shell that lies wholly inside another cuts nothing and is not counted | blender |
| `self_intersections` | integer | Pairs of triangles of one shell that cut each other and share no vertex: a surface folded through itself. Triangles that share a vertex are never compared, so a fold between neighbours is not found | blender |
| `scale_applied` | boolean | The object scale is 1 on every axis; with child meshes, for all of them | blender |
| `rotation_applied` | boolean | The object has no rotation; with child meshes, for all of them | blender |
| `scale_x`, `scale_y`, `scale_z` | number | Object scale on one axis; negative when mirrored | blender |
| `bounds_x`, `bounds_y`, `bounds_z` | number | Size of the world-space bounding box on one axis, in the axes of the source (Blender: Z is up; glTF and Unity: Y is up). In Unity: renderer bounds of an instance at the origin; a skinned mesh is measured by its vertices in the pose it stands in, because its renderer bounds are widened to hold every animation | blender, gltf, unity |
| `bounds_max` | number | Largest side of the bounding box | blender, gltf, unity |
| `pivot_to_lowest_point` | number | Height of the lowest point above the origin; negative when the lowest point is below it (glTF: relative to the origin of the single root node) | blender, gltf, unity |
| `pivot_to_center_xy` | number | Horizontal distance from the origin to the centre of the bounding box (Z is up) | blender |
| `pivot_to_center_xz` | number | Horizontal distance from the origin to the centre of the bounding box (Y is up) | unity |
| `materials` | integer | Number of distinct materials used | blender, gltf, unity |
| `material_names` | list of strings | Names of the used materials | blender, gltf, unity |
| `empty_material_slots` | integer | Material slots without a material, used or not | blender |
| `missing_materials` | integer | Renderer material slots that are empty or use the error shader | unity |
| `shader_names` | list of strings | Names of the distinct shaders of the used materials | unity |
| `modifiers` | integer | Modifiers still on the object; the other ids are measured with them applied | blender |
| `uv_layers` | integer | Number of UV layers | blender |
| `uv_sets_max` | integer | Most UV sets on one mesh or primitive | gltf, unity |
| `has_uv2` | boolean | Every mesh has a second UV set (lightmap UVs); false without meshes | unity |
| `uv_out_of_bounds_faces` | integer | Faces with a UV coordinate outside 0..1 in the active UV layer | blender |
| `uv_overlapping_faces` | integer | Faces whose UV area overlaps the UV area of another face; touching along an edge is not overlapping | blender |
| `uv_coverage` | number | Fraction of the 0..1 UV square covered by faces | blender |
| `uv_raster_resolution` | integer | Edge length of the sample grid behind `uv_overlapping_faces` and `uv_coverage`; overlaps and gaps smaller than one cell are not seen | blender |
| `uv_zero_area_faces` | integer | Faces with a UV area below 1e-9 square UV units | blender |
| `uv_islands` | integer | UV islands of the active UV layer: sets of faces connected along edges where both faces have the same UV coordinates at both ends | blender |
| `uv_island_min_gap_pixels` | number | Smallest distance in pixels, at `texture_size_used`, between two islands and between an island and the border of 0..1; 0 for islands that touch, overlap or leave 0..1. Absent without a known texture size. Exact to about one pixel, see `docs/uv.md` | blender |
| `uv_island_min_width_pixels` | number | Smallest side of the axis-aligned bounding box of any island, in pixels at `texture_size_used`; absent without a known texture size | blender |
| `lightmap_uv_overlapping_faces` | integer | Like `uv_overlapping_faces`, in the UV layer named by `--lightmap-layer` or `uv.lightmap.layer`; absent without that layer | blender |
| `lightmap_uv_out_of_bounds_faces` | integer | Like `uv_out_of_bounds_faces`, in the lightmap UV layer | blender |
| `uv_density_min`, `uv_density_max`, `uv_density_mean` | number | UV units per metre, square root of UV area over world area per face; the mean is weighted by world area | blender |
| `texture_size_used` | number | Texture side in pixels behind the texel density; given by the caller or taken from the largest image of the used materials | blender |
| `texel_density_min`, `texel_density_max`, `texel_density_mean` | number | Pixels per metre, the UV density times `texture_size_used`; absent when no texture size is known | blender |
| `custom_normals` | boolean | The mesh has custom split normals | blender |
| `sharp_edges` | integer | Edges marked sharp | blender |
| `uv_seams` | integer | Edges marked as UV seam | blender |
| `has_tangents` | boolean | Every mesh or primitive has tangents; false without meshes | gltf, unity |
| `has_vertex_colors` | boolean | Every mesh or primitive has vertex colours; false without meshes | gltf, unity |
| `meshes` | integer | Mesh instances; a mesh used twice counts twice. glTF: nodes with a mesh in the default scene. Unity: mesh filters and skinned mesh renderers that have a mesh | gltf, unity |
| `primitives` | integer | Mesh primitives in the default scene, instances counted; each one is a draw call | gltf |
| `submeshes` | integer | Submeshes summed over all mesh instances | unity |
| `renderers` | integer | Renderer components, inactive ones included | unity |
| `texture_count` | integer | Number of textures. glTF: images in the file, used or not. Unity: distinct textures referenced by the materials | gltf, unity |
| `texture_sizes` | list of integers | Longer side in pixels of every texture. glTF: images whose size can be read (PNG, JPEG). Unity: sizes as imported | gltf, unity |
| `texture_sizes_unknown` | integer | Images in another format, so their size is not in `texture_sizes` | gltf |
| `texture_max_size` | integer | Largest value in `texture_sizes`; 0 without textures | gltf, unity |
| `textures_non_power_of_two` | integer | Textures whose width or height is not a power of two | gltf, unity |
| `image_mime_types` | list of strings | MIME type declared for every image | gltf |
| `animations` | integer | Number of animations | gltf |
| `animation_names` | list of strings | Names of the animations, in the order of the file | gltf |
| `animation_seconds` | list of numbers | Length of every animation, in the same order: the time of its last key minus that of its first | gltf |
| `animation_start_seconds` | list of numbers | Time of the first key of every animation. Not 0 when the action did not start on frame 0: Blender's exporter writes a key at frame / frames per second, and an engine plays the clip from time 0 | gltf |
| `clip_first_frame` | integer | Frame of the first key of the action; see `animation_start_seconds` for why a game wants 0 | blender |
| `clip_frames`, `clip_frames_per_second`, `clip_seconds` | number | Length of an action: last frame minus first frame, the frame rate of the scene, and the two divided. Command `clip-check`, one document per action, asset `<armature>\|<action>` | blender |
| `clip_loop_gap` | number | Largest distance in Blender units between where a vertex of the skin is on the first and on the last frame; 0 for a clip that loops | blender |
| `clip_lowest_point_min`, `clip_lowest_point_max` | number | Height of the lowest point of the skin above the ground, the plane through the origin of the armature: the lowest and the highest value over the frames. Negative: the skin sinks into the ground | blender |
| `clip_volume_ratio_min`, `clip_volume_ratio_max`, `clip_stretch_max`, `clip_compress_max`, `clip_self_intersections_max`, `clip_face_flips_max` | number | The `pose_*` measurement of the same name taken on every frame, and its worst value; with several skinned meshes, over all of them | blender |
| `clip_contact_speed_mean`, `clip_contact_speed_max` | number | Speed along the ground, in Blender units per second, of the vertices that are within the contact height of the ground on two frames in a row: the mean over the frame steps and the largest. 0 for feet that stand; for a walk on the spot it is the speed the engine must move the figure at. Only with a contact height (`--contact-height`, `animation.contact_height`); missing when nothing ever touches the ground | blender |
| `clip_frames_without_contact` | integer | Frame steps in which no vertex is within the contact height of the ground. Only with a contact height | blender |
| `skins` | integer | Number of skins | gltf |
| `skinned_meshes` | integer | Skinned mesh renderers | unity |
| `bones` | integer | Unity: distinct bone transforms used by the skinned mesh renderers. Blender: bones of the armature | blender, unity |
| `blend_shapes` | integer | Blend shapes summed over the skinned meshes | unity |
| `animation_clips` | integer | Animation clips the Animators of the object can play, through their controllers. 0 for a model whose clips are not wired to a controller (`art import --animator-controller`) | unity |
| `animation_clip_names`, `animation_clip_seconds` | list | Names and lengths of those clips, in the order of the controller | unity |
| `animation_default_clip` | string | The clip of the state the controller starts in; empty without one | unity |
| `colliders` | integer | Collider components | unity |
| `collider_types` | list of strings | Distinct collider component type names, sorted | unity |
| `lod_levels` | integer | LOD levels. Unity: of the LODGroup, 0 without one. Blender: the children of the asset root that carry the level property `gameart_lod_level`, level 0 included | blender, unity |
| `lod_triangles` | list of integers | Triangles of every LOD level, LOD0 first | blender |
| `lod_ratios` | list of numbers | Triangles of every LOD level as a share of those of LOD0, LOD0 first | blender |
| `lod_surface_distance_max` | list of numbers | For every LOD level, LOD0 first (0): the largest distance in Blender units between its surface and that of LOD0, from 20 000 points on each | blender |
| `lod_base_color_error_mean` | list of numbers | For every LOD level, LOD0 first (0): mean distance in sRGB (0..255 per channel) between the base colour at a point of the level and at the nearest point of LOD0. Missing when a base colour cannot be read; the result then has `base_color_not_compared` | blender |
| `lod_base_color_error_p95` | list of numbers | The same error, as the value that 95 % of the surface of the level stays below | blender |
| `meshes_readable` | integer | Meshes with read/write enabled | unity |
| `importer` | string | Type name of the Unity importer of the source asset; `none` for objects that come from no asset | unity |
| `extensions_used` | list of strings | glTF `extensionsUsed` | gltf |
| `extensions_required` | list of strings | glTF `extensionsRequired` | gltf |
| `file_size_bytes` | integer | Size of the file on disk | gltf |
| `validator_errors`, `validator_warnings`, `validator_infos`, `validator_hints` | integer | Issue counts of the Khronos glTF-Validator | gltf |
| `validator_messages` | list of strings | `"<code> <pointer>"` for every validator error and warning | gltf |
| `export_triangles_delta` | integer | Absolute difference of the triangles between the Blender source and the exported file; the larger one of the readers | blender |
| `export_materials_delta` | integer | Absolute difference of the used materials between source and exported file | blender |
| `export_bounds_max_delta` | number | Largest absolute difference of the bounding box size on one axis between source and exported file, axes converted | blender |
| `export_pivot_delta` | number | Absolute difference of `pivot_to_lowest_point` between source and exported file | blender |
| `export_uv_layers_delta` | integer | Absolute difference of the UV layers between source and exported file | blender |
| `export_checks_failed` | integer | Checks of the export verification that failed, material names included | blender |
| `collision_triangles` | integer | Triangles of the collision mesh | blender |
| `collision_bounds_x`, `collision_bounds_y`, `collision_bounds_z` | number | Size of the world-space bounding box of the collision mesh on one axis | blender |
| `collision_volume_ratio` | number | Volume of the collision mesh over the volume of the box of the visual meshes, both in the axes of the asset root; 1 for a box. Absent when the visual meshes are flat | blender |
| `collision_max_distance` | number | Largest distance in metres from a sample point of the visual meshes to the collision surface; the samples are the vertices, edge midpoints and face centres | blender |
| `sockets` | integer | Sockets of the asset: empties that match the socket pattern below the asset root | blender |
| `socket_names` | list of strings | Names of the sockets, sorted | blender |
| `deform_bones` | integer | Bones of the armature that deform (`use_deform`) | blender |
| `bone_names`, `deform_bone_names` | list of strings | Names of all bones, and of the deform bones, sorted | blender |
| `bone_chain_depth_max` | integer | Longest chain of bones from a root bone to a leaf, counted in bones; 1 when no bone has a parent | blender |
| `root_bones` | integer | Bones without parent | blender |
| `bones_invalid_transform` | integer | Bones whose rest transform is not finite (for example a roll that is not a number); the children of such a bone are counted too | blender |
| `armature_scale_applied` | boolean | The armature object has scale 1 on every axis | blender |
| `armature_rotation_applied` | boolean | The armature object has no rotation | blender |
| `vertices_unweighted` | integer | Vertices of the skinned meshes without a weight above 0 in any deform bone's group | blender |
| `vertex_influences_max` | integer | Most deform bones with a weight above 0 on one vertex | blender |
| `vertices_over_influence_limit` | integer | Vertices with more deform bones than the influence limit; absent without a limit (`rig.bind.limit_influences`) | blender |
| `weights_not_normalized` | integer | Weighted vertices whose deform weights do not sum to 1 within 0.0001; unweighted vertices are not counted | blender |
| `deform_bones_without_weights`, `deform_bones_without_weights_names` | integer, list of strings | Deform bones that no vertex of the skinned meshes is weighted to, and their names, sorted | blender |
| `vertex_groups_without_bone`, `vertex_groups_without_bone_names` | integer, list of strings | Vertex groups of the skinned meshes named like no bone of the armature, and their names, sorted | blender |
| `mesh_armature_modifiers` | integer | Armature modifiers on the skinned mesh; with several meshes the largest count | blender |
| `mesh_parented_to_armature` | boolean | Every skinned mesh has an armature as parent | blender |
| `shape_keys` | integer | Shape keys of the skinned meshes, the basis key not counted | blender |
| `symmetry_weight_error_max` | number | Largest difference between the weight of a vertex for a left bone and the weight of its mirror vertex for the matching right bone; absent without `rig.symmetry.*`, without bone pairs or without mirror vertices | blender |
| `symmetry_vertices_unmatched` | integer | Vertices that have no vertex at their mirrored position; present with `rig.symmetry.*` | blender |
| `pose_volume_ratio` | number | Volume of the mesh in a test pose over its volume at rest; absent for meshes that are not closed. Measured per pose, asset `<mesh>\|<pose>` | blender |
| `pose_self_intersections` | integer | Pairs of triangles of the posed mesh that intersect and share no vertex; pairs that exist at rest are included, `rig-pose-test` reports the rest count next to it | blender |
| `pose_stretch_max`, `pose_compress_max` | number | Largest ratio of an edge's length in the pose to its length at rest, and the largest ratio of rest length to pose length | blender |
| `pose_face_flips` | integer | Faces whose normal turned by more than 90 degrees from the rest normal moved by the face's dominant bone, see `docs/rigging.md` | blender |
| `silhouette_iou_<view>` | number | Intersection over union, 0..1, of the object's silhouette and the one in the reference image of the view (`front`, `back`, `left`, `right`, `top`), both fitted to the same bounding box | blender |
| `silhouette_coverage_object_only_<view>`, `silhouette_coverage_reference_only_<view>` | number | Fraction of the union of both silhouettes that only the object, or only the reference image, covers | blender |
| `silhouette_aspect_object_<view>`, `silhouette_aspect_reference_<view>` | number | Width over height of the bounding box of the object's silhouette, or of the reference silhouette | blender |
| `kit_size_cells_x`, `kit_size_cells_y`, `kit_size_cells_z` | number | Size of the bounding box on one axis divided by the kit grid | blender |
| `kit_size_off_grid_max` | number | Largest distance in metres of a bounding box size from a whole number of grid cells | blender |
| `kit_pivot_offset` | number | Distance in metres of the origin from where `kit.pivot` says it must sit | blender |
| `kit_border_vertices_off_grid` | integer | Vertices on a bounding plane with an in-plane coordinate further than `kit.tolerance` from a grid line; the grid starts at the minimum corner of the bounds | blender |
| `kit_border_vertices_off_plane` | integer | Vertices not on a bounding plane but nearer than `kit.border_band` to the nearest one: lips | blender |
| `kit_open_borders` | integer | Bounding planes across which the surface is open (a boundary edge lies on the plane and its face leaves it) | blender |
| `kit_open_border_sides` | list of strings | Those planes as `-x`, `+x`, `-y`, `+y`, `-z`, `+z` | blender |
| `kit_seam_unmatched_vertices` | integer | Border vertices of two neighbouring pieces without a border vertex of the other piece within `kit.tolerance`, both sides summed. Reports of seams are named `A\|SIDE\|B` | blender |
| `kit_seam_gap_max` | number | Largest distance in metres between the border profiles of two neighbouring pieces, see `modular-kits.md` | blender |
| `kit_seam_normal_angle_max_degrees` | number | Shading seam between two neighbouring pieces: the largest, over the corner normals of the faces that continue across the plane at matched border vertices, of the smallest angle in degrees to a corner normal of the other piece at the matched vertex, both directions; 0 for flat walls whatever their triangulation, see `modular-kits.md` | blender |
| `kit_seam_texel_density_ratio` | number | Texel density of the faces along the border, first piece over second; absent without UVs or a texture size | blender |
| `tile_seam_error_x`, `tile_seam_error_y` | number | Mean absolute difference between the first and the last pixel column (row) over the mean absolute difference of neighbouring columns (rows) of an image: about 1 when the wrap-around step looks like any other, several times 1 for a seam; 1 for an image that does not vary along the axis. Hard-edged textures read high even when they tile, see `tiling-materials.md` | blender |
| `tile_seam_max_step_x`, `tile_seam_max_step_y` | number | Largest absolute difference between a pixel of the first and the opposite pixel of the last column (row), values 0..1 | blender |
| `tile_low_frequency_ratio` | number | Share of the variance of the grey image at up to 2 cycles per tile; 0 for a flat image | blender |
| `tile_mean`, `tile_contrast` | number | Mean and standard deviation of the grey image, values 0..1 | blender |
| `tile_flat` | boolean | The grey image varies by less than 1e-6 | blender |
| `width`, `height`, `power_of_two`, `channels`, `has_alpha`, `alpha_min`, `colorspace` | integer, integer, boolean, integer, boolean, number, string | Facts of a texture image: size in pixels, both sides powers of two, channels stored in the file, an alpha channel among them, smallest alpha of the used texels (1 without alpha), colour space Blender assigns to the file on loading | blender |
| `mean`, `min`, `max`, `p01`, `p05`, `p50`, `p95`, `p99`, `contrast` | number | Statistics of the values of a texture map, 0..1; `contrast` is the standard deviation. Definition of the value per role in `docs/texture-checks.md` | blender |
| `flat`, `unique_values`, `clipped_low_fraction`, `clipped_high_fraction` | boolean, integer, number | The values differ by less than 1e-6; distinct 8-bit values (at most 256); fraction of texels at exactly 0 and at exactly 1 | blender |
| `luminance_p01`, `luminance_p05`, `luminance_p50`, `luminance_p95`, `luminance_p99` | number | Percentiles of the linear luminance of a base colour map, 0..1 | blender |
| `luminance_srgb_p05`, `luminance_srgb_p95` | number | The 5th and 95th percentile of the luminance of a base colour map as an sRGB value of 0..255, the scale of PBR reference charts | blender |
| `saturation_p95`, `saturation_max` | number | HSV saturation of the stored colours of a base colour map: 95th percentile and maximum | blender |
| `mid_fraction`, `binary_fraction` | number | Metallic map: fraction of texels strictly between `textures.metallic.mid_low` and `mid_high`, and of the others; absent without both bounds | blender |
| `range` | number | Roughness map: `p99` minus `p01` | blender |
| `dark_fraction` | number | Ambient occlusion map: fraction of texels below `textures.ao.dark_below`; absent without it | blender |
| `lit_fraction` | number | Emission map: fraction of texels above `textures.emission.lit_above`; absent without it | blender |
| `z_min`, `z_mean`, `length_error_max`, `length_error_mean`, `negative_z_fraction`, `flat_fraction`, `red_mean`, `green_mean`, `strength_p95` | number | Tangent-space normal map: the decoded Z, the deviation of the vector length from 1, texels that point into the surface or are flat, the stored red and green means, the angle from flat in degrees at the 95th percentile | blender |
| `sizes_equal`, `size_ratio_max` | boolean, number | Combined document of one asset: all maps have the same size; largest ratio of the widths or of the heights between two maps | blender |
| `<role>_<id>` | | In the combined document of `texture-check --asset`, every id above with the role of its map in front: `base_color_luminance_srgb_p05`, `normal_green_mean`, `ao_dark_fraction`. A packed image gives `orm_width` for the file and `ao_mean` for each channel | blender |
| `palette_share_<name>` | number | Share, 0..1, of the surface the views of `style.palette_views` see that has the palette colour `<name>` of `style.palette` as its base colour, within `style.palette_tolerance`. `docs/palette.md` | blender |
| `palette_unmatched_share` | number | Share of that surface whose base colour is no palette colour | blender |
| `palette_unmatched_colors` | list of strings | The most common colours outside the palette as `#rrggbb`, most common first, at most 5; colours within a step of 16 per channel form one group, named by its mean | blender |
| `palette_visible_samples` | integer | Surface points, out of 40000, that at least one view sees | blender |
| `retopo_max_distance` | number | Largest distance in metres between a retopology result and its source: vertices and face centres of the result against the source surface, vertices of the source against the result surface. `docs/retopo.md` | blender |
| `retopo_mean_distance` | number | Mean of the mean distances of those two sample sets, in metres | blender |
| `retopo_volume_ratio` | number | Volume of the retopology result over the volume of its source; absent unless both are closed | blender |
| `quad_ratio`, `triangle_ratio`, `ngon_ratio` | number | Share of the faces with four, three, or more than four vertices | blender |
| `poles_5` | integer | Vertices with exactly five edges whose edges all belong to exactly two faces | blender |
| `pole_ratio` | number | Vertices that are poles (`poles_3`, `poles_5`, `poles_over_5`) over all vertices | blender |
| `edge_loops_closed` | integer | Closed edge loops: chains of edges that run straight on at interior vertices with four edges and along open borders; absent without quads. Exact definition in `docs/retopo.md` | blender |
| `edge_loop_length_min`, `edge_loop_length_max` | number | Shortest and longest closed edge loop, summed edge lengths in metres; absent without a closed loop | blender |
| `quad_aspect_max`, `quad_aspect_mean` | number | Longest over shortest edge of a quad: the largest and the mean value; absent without quads | blender |
| `quad_skew_max_degrees` | number | Largest deviation of a quad corner angle from 90 degrees | blender |
| `face_planarity_max_degrees` | number | Largest angle between the normals of the two triangles a quad is split into along its 0-2 diagonal | blender |
| `edge_length_min`, `edge_length_max`, `edge_length_mean` | number | Edge lengths in metres, world space | blender |
| `joint_names` | list of strings | Vertex groups (bones) whose transition zones were checked | blender |
| `joint_loops` | list of integers | Closed edge loops inside the weight transition zone of each joint, in the order of `joint_names` | blender |
| `joint_loops_min` | integer | Smallest value of `joint_loops`; absent without joints | blender |

The UV ids except `uv_layers` are absent when a measured mesh has no UV layer. The "Sources" column lists the
tools that produce the id.

## Blender source

`gameart/blender/measure.py` measures an object with its modifiers evaluated, in world space and in metres (scene
unit scale applied). Child meshes of the object are measured together with it. See `README.md` for how to run it.
