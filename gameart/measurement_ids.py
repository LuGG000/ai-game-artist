"""Every measurement id a tool of the toolkit produces, so that a rule on a misspelt id is noticed.

docs/measurements.md describes the ids; tests/test_measurement_ids.py keeps this list and that table equal.
"""
import difflib

IDS = frozenset("""
    name lod_level triangles vertices faces quads ngons triangle_faces non_manifold_edges boundary_edges
    loose_vertices loose_edges zero_area_faces inconsistent_normals poles_over_5 poles_3 scale_applied
    rotation_applied scale_x scale_y scale_z bounds_x bounds_y bounds_z bounds_max pivot_to_lowest_point
    pivot_to_center_xy pivot_to_center_xz materials material_names empty_material_slots missing_materials
    shader_names modifiers uv_layers uv_sets_max has_uv2 uv_out_of_bounds_faces uv_overlapping_faces uv_coverage
    uv_raster_resolution uv_zero_area_faces uv_islands uv_island_min_gap_pixels uv_island_min_width_pixels
    lightmap_uv_overlapping_faces lightmap_uv_out_of_bounds_faces uv_density_min uv_density_max uv_density_mean
    texture_size_used texel_density_min texel_density_max texel_density_mean custom_normals sharp_edges uv_seams
    has_tangents has_vertex_colors meshes primitives submeshes renderers texture_count texture_sizes
    texture_sizes_unknown texture_max_size textures_non_power_of_two image_mime_types animations skins
    skinned_meshes bones blend_shapes animation_clips animation_clip_names animation_clip_seconds
    animation_default_clip colliders collider_types lod_levels lod_triangles lod_ratios
    lod_surface_distance_max lod_base_color_error_mean lod_base_color_error_p95
    meshes_readable importer extensions_used extensions_required file_size_bytes validator_errors
    validator_warnings validator_infos validator_hints validator_messages export_triangles_delta
    export_materials_delta export_bounds_max_delta export_pivot_delta export_uv_layers_delta
    export_checks_failed collision_triangles collision_bounds_x collision_bounds_y collision_bounds_z
    collision_volume_ratio collision_max_distance sockets socket_names deform_bones bone_names deform_bone_names
    bone_chain_depth_max root_bones bones_invalid_transform armature_scale_applied armature_rotation_applied
    vertices_unweighted vertex_influences_max vertices_over_influence_limit weights_not_normalized
    deform_bones_without_weights deform_bones_without_weights_names vertex_groups_without_bone
    vertex_groups_without_bone_names mesh_armature_modifiers mesh_parented_to_armature shape_keys
    symmetry_weight_error_max symmetry_vertices_unmatched pose_volume_ratio pose_self_intersections
    pose_stretch_max pose_compress_max pose_face_flips kit_size_cells_x kit_size_cells_y kit_size_cells_z
    kit_size_off_grid_max kit_pivot_offset kit_border_vertices_off_grid kit_border_vertices_off_plane
    kit_open_borders kit_open_border_sides kit_seam_unmatched_vertices kit_seam_gap_max
    kit_seam_normal_angle_max_degrees kit_seam_texel_density_ratio tile_seam_error_x tile_seam_error_y
    tile_seam_max_step_x tile_seam_max_step_y tile_low_frequency_ratio tile_mean tile_contrast tile_flat width
    height power_of_two channels has_alpha alpha_min colorspace mean min max p01 p05 p50 p95 p99 contrast flat
    unique_values clipped_low_fraction clipped_high_fraction luminance_p01 luminance_p05 luminance_p50
    luminance_p95 luminance_p99 luminance_srgb_p05 luminance_srgb_p95 saturation_p95 saturation_max mid_fraction
    binary_fraction range dark_fraction lit_fraction z_min z_mean length_error_max length_error_mean
    negative_z_fraction flat_fraction red_mean green_mean strength_p95 sizes_equal size_ratio_max
    retopo_max_distance retopo_mean_distance retopo_volume_ratio quad_ratio triangle_ratio ngon_ratio poles_5
    pole_ratio edge_loops_closed edge_loop_length_min edge_loop_length_max quad_aspect_max quad_aspect_mean
    quad_skew_max_degrees face_planarity_max_degrees edge_length_min edge_length_max edge_length_mean
    joint_names joint_loops joint_loops_min
    vertex_valence_max triangle_face_min_angle_degrees shells shell_intersections self_intersections
    animation_names animation_seconds animation_start_seconds clip_first_frame clip_frames clip_frames_per_second clip_seconds clip_loop_gap
    clip_lowest_point_min clip_lowest_point_max clip_volume_ratio_min clip_volume_ratio_max clip_stretch_max
    clip_compress_max clip_self_intersections_max clip_face_flips_max clip_frames_without_contact
    clip_contact_speed_mean clip_contact_speed_max
    palette_unmatched_share palette_unmatched_colors palette_visible_samples
""".split())

# Ids that carry a name: silhouette ids end in the view, a combined texture document puts the map's role in front.
SILHOUETTE_PREFIXES = (
    "silhouette_iou_", "silhouette_coverage_object_only_", "silhouette_coverage_reference_only_",
    "silhouette_aspect_object_", "silhouette_aspect_reference_",
)
VIEWS = ("front", "back", "left", "right", "top")
TEXTURE_ROLES = ("base_color", "normal", "ao", "emission", "mask", "metallic", "roughness", "orm")
PALETTE_SHARE = "palette_share_"  # followed by a name of the game's palette


def is_known(measurement_id):
    if measurement_id in IDS:
        return True
    if any(measurement_id == prefix + view for prefix in SILHOUETTE_PREFIXES for view in VIEWS):
        return True
    if measurement_id.startswith(PALETTE_SHARE) and len(measurement_id) > len(PALETTE_SHARE):
        return True
    return any(
        measurement_id.startswith(role + "_") and measurement_id[len(role) + 1:] in IDS for role in TEXTURE_ROLES
    )


def suggestions(measurement_id, count=3):
    """Known ids that look like this one, best first."""
    candidates = sorted(IDS | {role + "_" + known for role in TEXTURE_ROLES for known in IDS})
    return difflib.get_close_matches(measurement_id, candidates, n=count, cutoff=0.6)
