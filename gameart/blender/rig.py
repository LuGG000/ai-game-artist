"""Build, bind, check and pose-test the rig of a mesh in Blender.

The armature is created from an explicit description (a bones list, or a Rigify metarig), the mesh is bound to it
with a chosen weighting method, and the result is measured: the bones, the weights, and how the mesh deforms in
poses that the caller names. Nothing about the rig is built in: bone positions, names, the binding method, the
influence limit and the poses come from arguments or `rig.*` settings (docs/rigging.md); a value that is neither
is an error. The constants below are numeric tolerances and capture settings, not asset rules.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import rig
    rig.measure_rig(bpy.data.objects["SM_Arm_01"])

Headless: `run.py -- rig-build`, `rig-bind`, `rig-check` and `rig-pose-test`, see run.py and add_command below.
"""
import argparse
import json
import math
import re
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import addon_utils
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from gameart import profile as profiles
from gameart.blender import capture, cli, diagnostics
from gameart.blender.measure import DECIMALS, transform_applied

WEIGHT_TOLERANCE = 1e-6  # A weight at or below this counts as no weight; weights are stored as float32.
NORMALIZATION_TOLERANCE = 1e-4  # The deform weights of a vertex are normalised when their sum is within this of 1.
SYMMETRY_TOLERANCE = 1e-4  # Blender units; a vertex this close to the mirrored position is the mirror vertex.
# Blender units; a shorter bone has no length, and a connected bone starts at most this far from its parent's tail.
BONE_TOLERANCE = 1e-5
WELD_DISTANCE = 1e-6  # Blender units; vertices at the same rest position count as one when triangles are compared.
LENGTH_FLOOR = 1e-9  # Blender units; shorter edges and deformed lengths are taken as this long in a ratio.
RIGIFY = "rigify"
METHODS = {"automatic_weights": "ARMATURE_AUTO", "envelope": "ARMATURE_ENVELOPE", "empty_groups": "ARMATURE_NAME"}
FITS = ("none", "height")
AXES = ("X", "Y", "Z")
ROLL_NEEDS_CONTEXT = ("ACTIVE", "VIEW", "CURSOR")  # Roll types that read the viewport, the active bone or the cursor.
BONE_KEYS = ("name", "head", "tail", "parent", "connected", "deform")
POSE_BONE_KEYS = ("rotation_euler_degrees",)
POSE_PROPERTIES = ("location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle", "scale")
DEFAULT_PICTURE_MODE = "face_orientation"  # Shows flipped and folded faces in the colours of `diagnose`.


def rig_parts(obj):
    """Return (armature or None, skinned meshes) of an armature object or of a mesh object.

    The meshes of an armature are the mesh objects that are its children or have an Armature modifier that uses it.
    The armature of a mesh is the object of its Armature modifier, otherwise its parent when that is an armature.
    """
    if obj.type == "ARMATURE":
        meshes = [
            mesh for mesh in bpy.context.scene.objects
            if mesh.type == "MESH" and (mesh.parent == obj or any(_uses(modifier, obj) for modifier in mesh.modifiers))
        ]
        return obj, meshes
    if obj.type != "MESH":
        raise ValueError(f"'{obj.name}' is a {obj.type.lower()} object; a rig is measured from a mesh or an armature")
    armature = next(
        (modifier.object for modifier in obj.modifiers if modifier.type == "ARMATURE" and modifier.object), None
    )
    if armature is None and obj.parent is not None and obj.parent.type == "ARMATURE":
        armature = obj.parent
    return armature, [obj]


def _uses(modifier, armature):
    return modifier.type == "ARMATURE" and modifier.object == armature


def measure_rig(obj, influence_limit=None, symmetry=None):
    """Return the rig measurements of an armature with its skinned meshes, or of one mesh and its armature.

    influence_limit: the most deform bones a vertex may have; `vertices_over_influence_limit` is left out without it.
    symmetry: {"axis": "X", "left": ".L", "right": ".R"}; the symmetry ids are left out without it. The mesh must be
    symmetric across the plane of that axis through the origin of the mesh object.

    The bone ids are left out for a mesh without armature. The mesh ids are left out for an armature without meshes.
    The ids and their meaning are listed in docs/measurements.md.
    """
    armature, meshes = rig_parts(obj)
    measurements = {}
    bone_names = set()
    deform_names = set()
    if armature is not None:
        bone_names, deform_names = _measure_armature(armature, measurements)
    if meshes:
        measurements.update(_measure_meshes(meshes, armature, bone_names, deform_names, influence_limit, symmetry))
    return measurements


def _measure_armature(armature, measurements):
    bones = armature.data.bones
    deform = [bone for bone in bones if bone.use_deform]
    scale_applied, rotation_applied = transform_applied(armature)
    measurements.update(
        {
            "bones": len(bones),
            "deform_bones": len(deform),
            "bone_names": sorted(bone.name for bone in bones),
            "deform_bone_names": sorted(bone.name for bone in deform),
            "bone_chain_depth_max": max((len(bone.parent_recursive) + 1 for bone in bones), default=0),
            "root_bones": sum(bone.parent is None for bone in bones),
            "bones_invalid_transform": sum(not _finite_bone(bone) for bone in bones),
            "armature_scale_applied": scale_applied,
            "armature_rotation_applied": rotation_applied,
        }
    )
    return {bone.name for bone in bones}, {bone.name for bone in deform}


def _finite_bone(bone):
    values = np.array([*bone.head_local, *bone.tail_local, *np.array(bone.matrix_local).ravel()])
    return bool(np.isfinite(values).all())


def _measure_meshes(meshes, armature, bone_names, deform_names, influence_limit, symmetry):
    unweighted = not_normalized = over_limit = unmatched = 0
    influences_max = 0
    weighted_bones, groups_without_bone = set(), set()
    symmetry_errors = []
    for mesh in meshes:
        names = [group.name for group in mesh.vertex_groups]
        weights = vertex_weights(mesh.data, len(names))
        columns = [index for index, name in enumerate(names) if name in deform_names]
        deform = weights[:, columns]
        influences = (deform > WEIGHT_TOLERANCE).sum(axis=1)
        weighted = influences > 0
        unweighted += int((~weighted).sum())
        influences_max = max(influences_max, int(influences.max(initial=0)))
        if influence_limit is not None:
            over_limit += int((influences > influence_limit).sum())
        not_normalized += int((weighted & (np.abs(deform.sum(axis=1) - 1.0) > NORMALIZATION_TOLERANCE)).sum())
        weighted_bones.update(
            names[column] for column, used in zip(columns, (deform > WEIGHT_TOLERANCE).any(axis=0)) if used
        )
        groups_without_bone.update(name for name in names if name not in bone_names)
        if symmetry is not None:
            error, missing = _symmetry_error(mesh, names, weights, deform_names, symmetry)
            unmatched += missing
            if error is not None:
                symmetry_errors.append(error)

    measurements = {
        "mesh_armature_modifiers": max(
            sum(modifier.type == "ARMATURE" for modifier in mesh.modifiers) for mesh in meshes
        ),
        "mesh_parented_to_armature": all(mesh.parent is not None and mesh.parent.type == "ARMATURE" for mesh in meshes),
        "shape_keys": sum(
            max(len(mesh.data.shape_keys.key_blocks) - 1, 0) if mesh.data.shape_keys else 0 for mesh in meshes
        ),
    }
    if armature is not None:
        unused = sorted(deform_names - weighted_bones)
        measurements.update(
            {
                "vertices_unweighted": unweighted,
                "vertex_influences_max": influences_max,
                "weights_not_normalized": not_normalized,
                "deform_bones_without_weights": len(unused),
                "deform_bones_without_weights_names": unused,
            }
        )
        if influence_limit is not None:
            measurements["vertices_over_influence_limit"] = over_limit
        if symmetry is not None:
            measurements["symmetry_vertices_unmatched"] = unmatched
            if symmetry_errors:
                measurements["symmetry_weight_error_max"] = round(max(symmetry_errors), DECIMALS)
    measurements["vertex_groups_without_bone"] = len(groups_without_bone)
    measurements["vertex_groups_without_bone_names"] = sorted(groups_without_bone)
    return measurements


def vertex_weights(mesh, group_count):
    """A (vertices, vertex groups) array with the weight of every vertex in every group; 0 where it has none."""
    weights = np.zeros((len(mesh.vertices), group_count), np.float32)
    for vertex in mesh.vertices:
        for group in vertex.groups:
            weights[vertex.index, group.group] = group.weight
    return weights


def _symmetry_error(mesh, names, weights, deform_names, symmetry):
    """Return (largest left-right weight difference across mirror vertices or None, vertices without a mirror)."""
    left, right = symmetry["left"], symmetry["right"]
    pairs = [
        (name, name[: -len(left)] + right) for name in sorted(deform_names)
        if name.endswith(left) and name[: -len(left)] + right in deform_names
    ]
    points = np.array([vertex.co for vertex in mesh.data.vertices], np.float64).reshape(-1, 3)
    mirror = _mirror_vertices(points, AXES.index(symmetry["axis"]))
    matched = mirror >= 0
    column = {name: index for index, name in enumerate(names)}
    none = np.zeros(len(points), np.float32)  # the weights of a bone that has no vertex group
    errors = []
    for left_name, right_name in pairs:
        left_weights = weights[:, column[left_name]] if left_name in column else none
        right_weights = weights[:, column[right_name]] if right_name in column else none
        errors.append(float(np.abs(left_weights[matched] - right_weights[mirror[matched]]).max(initial=0.0)))
    return (max(errors) if errors and matched.any() else None), int((~matched).sum())


def _mirror_vertices(points, axis):
    """For every point the index of the point at its mirrored position across the plane axis = 0, or -1."""
    tree = KDTree(len(points))
    for index, point in enumerate(points):
        tree.insert(point, index)
    tree.balance()
    mirrored = points.copy()
    mirrored[:, axis] *= -1.0
    mirror = np.full(len(points), -1, np.int64)
    for index, point in enumerate(mirrored):
        _, found, distance = tree.find(point)
        if distance <= SYMMETRY_TOLERANCE:
            mirror[index] = found
    return mirror


def build_rig(obj, bones, armature_name, roll):
    """Create the armature of a mesh from a list of bones and return what was built.

    bones: one dict per bone, all keys required: `name`, `head` and `tail` as [x, y, z] in the object space of
    the mesh, `parent` (a name or null), `connected` (the head must then lie on the parent's tail) and `deform`.
    armature_name: name of the armature object and its data, with `{name}` for the name of the mesh.
    roll: `none` leaves every roll at 0, otherwise the type of Blender's Calculate Roll operator applied to all bones
    (`GLOBAL_POS_Z`, ...); the types that need a viewport, the active bone or the cursor are refused.

    The armature has no transform of its own: bones are placed in world space, so the mesh may carry a transform.
    Returns {"armature", "measurements": measure_rig(armature)}.
    """
    specs = _read_bones(bones)
    if roll != "none" and roll not in _roll_types():
        raise ValueError(f"Setting 'rig.roll' is {roll!r}; allowed are {['none', *_roll_types()]}")
    name = _free_name(armature_name, obj)
    bpy.context.view_layer.update()  # a transform that was just set reaches matrix_world

    data = bpy.data.armatures.new(name)
    armature = bpy.data.objects.new(name, data)
    for collection in obj.users_collection:
        collection.objects.link(armature)
    try:
        with cli.restored_selection():
            bpy.context.view_layer.objects.active = armature
            bpy.ops.object.mode_set(mode="EDIT")
            try:
                _fill_edit_bones(data, specs, obj.matrix_world, roll)
            finally:
                bpy.ops.object.mode_set(mode="OBJECT")
    except Exception:
        bpy.data.objects.remove(armature)
        bpy.data.armatures.remove(data)
        raise
    return {"armature": armature.name, "measurements": measure_rig(armature)}


def _roll_types():
    items = bpy.ops.armature.calculate_roll.get_rna_type().properties["type"].enum_items
    return [item.identifier for item in items if item.identifier not in ROLL_NEEDS_CONTEXT]


def _free_name(pattern, obj):
    name = pattern.format(name=obj.name)
    if name in bpy.data.objects:
        raise ValueError(f"An object named '{name}' exists already")
    return name


def _fill_edit_bones(data, specs, to_world, roll):
    for spec in specs:
        bone = data.edit_bones.new(spec["name"])
        bone.head, bone.tail = to_world @ Vector(spec["head"]), to_world @ Vector(spec["tail"])
        bone.use_deform = spec["deform"]
    for spec in specs:
        bone = data.edit_bones[spec["name"]]
        if spec["parent"] is not None:
            bone.parent = data.edit_bones[spec["parent"]]
            bone.use_connect = spec["connected"]
    if roll != "none":
        bpy.ops.armature.select_all(action="SELECT")
        bpy.ops.armature.calculate_roll(type=roll)


def _read_bones(bones):
    if not isinstance(bones, list) or not bones:
        raise ValueError(f"The bones must be a list with at least one entry, not {bones!r}")
    specs = []
    for bone in bones:
        if not isinstance(bone, dict) or set(bone) != set(BONE_KEYS):
            raise ValueError(f"A bone has exactly the keys {list(BONE_KEYS)}, not {bone!r}")
        if not isinstance(bone["name"], str) or not bone["name"]:
            raise ValueError(f"The name of a bone must be a non-empty string, not {bone['name']!r}")
        for key in ("connected", "deform"):
            if not isinstance(bone[key], bool):
                raise ValueError(f"Bone '{bone['name']}': '{key}' must be true or false, not {bone[key]!r}")
        if bone["parent"] is not None and not isinstance(bone["parent"], str):
            raise ValueError(f"Bone '{bone['name']}': 'parent' must be a bone name or null, not {bone['parent']!r}")
        specs.append({**bone, "head": _point(bone, "head"), "tail": _point(bone, "tail")})

    by_name = {spec["name"]: spec for spec in specs}
    if len(by_name) != len(specs):
        repeated = [name for name, count in Counter(spec["name"] for spec in specs).items() if count > 1]
        raise ValueError(f"Bone names must be unique: {repeated}")
    for spec in specs:
        if (Vector(spec["tail"]) - Vector(spec["head"])).length < BONE_TOLERANCE:
            raise ValueError(f"Bone '{spec['name']}' has no length")
        if spec["parent"] is not None and spec["parent"] not in by_name:
            raise ValueError(f"Bone '{spec['name']}' has the parent '{spec['parent']}', which is not in the list")
        if spec["connected"]:
            if spec["parent"] is None:
                raise ValueError(f"Bone '{spec['name']}' is connected but has no parent")
            if (Vector(spec["head"]) - Vector(by_name[spec["parent"]]["tail"])).length > BONE_TOLERANCE:
                raise ValueError(
                    f"Bone '{spec['name']}' is connected but its head is not on the tail of '{spec['parent']}'"
                )
    for spec in specs:
        seen = {spec["name"]}
        parent = spec["parent"]
        while parent is not None:
            if parent in seen:
                raise ValueError(f"The parents of bone '{spec['name']}' form a loop")
            seen.add(parent)
            parent = by_name[parent]["parent"]
    return specs


def _point(bone, key):
    value = bone[key]
    if not (isinstance(value, list) and len(value) == 3 and all(
        isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(item) for item in value
    )):
        raise ValueError(f"Bone '{bone['name']}': '{key}' must be three numbers [x, y, z], not {value!r}")
    return [float(item) for item in value]


@contextmanager
def _rigify_enabled():
    """Enable the Rigify add-on for the block. It is switched off again if it was off, so preferences stay as found."""
    was_enabled = RIGIFY in bpy.context.preferences.addons
    if not was_enabled and addon_utils.enable(RIGIFY, default_set=True, persistent=False) is None:
        raise ValueError("The Rigify add-on cannot be enabled")
    try:
        yield
    finally:
        if not was_enabled:
            addon_utils.disable(RIGIFY, default_set=True)


def _metarig_types():
    return sorted(
        match[1] for name in dir(bpy.ops.object) if (match := re.fullmatch(r"armature_(.+)_metarig_add", name))
    )


def build_rigify_rig(obj, metarig, fit, generate, armature_name, metarig_name=None):
    """Add a Rigify metarig for a mesh, fit it and optionally generate the control rig; return what was built.

    metarig: the type of the metarig, as the Add menu names it (`human`, `basic_human`, `cat`, ...).
    fit: `none` leaves the metarig where Blender adds it; `height` scales it uniformly so that its bones are as
    tall as the mesh, puts its feet at the lowest point of the mesh and its centre under the centre of the mesh, and
    applies the transform.
    generate: also run Rigify's generate; `armature_name` then names the generated rig and `metarig_name` the metarig.
    Without it the metarig itself is named `armature_name`.

    Game engines need the deform bones only: they are the bones named `DEF-...` of a generated rig; everything
    else is controls and mechanics (see `export.deform_bones_only`). Returns {"armature", "metarig",
    "measurements": measure_rig(armature)}.
    """
    if fit not in FITS:
        raise ValueError(f"Setting 'rig.rigify.fit' is {fit!r}; allowed are {list(FITS)}")
    if obj.type != "MESH":
        raise ValueError(f"'{obj.name}' is not a mesh object")
    name = _free_name(armature_name, obj)
    metarig_object_name = _free_name(metarig_name, obj) if generate else name
    with _rigify_enabled():
        if metarig not in _metarig_types():
            raise ValueError(f"Setting 'rig.rigify.metarig' is {metarig!r}; allowed are {_metarig_types()}")
        with cli.restored_selection():
            getattr(bpy.ops.object, f"armature_{metarig}_metarig_add")()
            meta = bpy.context.view_layer.objects.active
            _fit_metarig(meta, obj, fit)
            meta.name = meta.data.name = metarig_object_name
            result = meta
            if generate:
                bpy.ops.pose.rigify_generate()
                result = meta.data.rigify_target_rig
                result.name = result.data.name = name
    return {"armature": result.name, "metarig": meta.name, "measurements": measure_rig(result)}


def _fit_metarig(meta, mesh, fit):
    if fit == "none":
        return
    corners = np.array([mesh.matrix_world @ Vector(corner) for corner in mesh.bound_box])
    ends = np.array([end for bone in meta.data.bones for end in (bone.head_local, bone.tail_local)])
    low, high = ends.min(axis=0), ends.max(axis=0)
    scale = np.ptp(corners[:, 2]) / (high[2] - low[2])
    centre = (corners.min(axis=0) + corners.max(axis=0)) / 2
    meta.rotation_euler = (0.0, 0.0, 0.0)
    meta.scale = (scale, scale, scale)
    meta.location = (
        centre[0] - scale * (low[0] + high[0]) / 2,
        centre[1] - scale * (low[1] + high[1]) / 2,
        corners[:, 2].min() - scale * low[2],
    )
    for other in bpy.context.view_layer.objects:
        other.select_set(other == meta)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def bind_mesh(mesh, armature, method, limit_influences=None, normalize=None, clean_threshold=None):
    """Bind a mesh to an armature with automatic weights, envelope weights or empty groups and clean the weights.

    method: `automatic_weights` (bone heat), `envelope` or `empty_groups` (a vertex group per deform bone, no weights).
    Weights of an earlier binding to this armature are removed first. The optional steps run in this order, on the
    deform groups only, and are skipped when their value is None or, for normalize, false: `clean_threshold` removes
    weights below it, `limit_influences` keeps the strongest N bones per vertex, `normalize` makes the weights of
    every vertex sum to 1.

    Returns {"mesh", "armature", "method", "bound", "measurements": measure_rig(mesh)}. `bound` is false when the
    method should have weighted every vertex and `vertices_unweighted` is not 0: bone heat fails on non-manifold or
    self-intersecting meshes and leaves those vertices without weights. The mesh is left as it is in that case.
    """
    if method not in METHODS:
        raise ValueError(f"Setting 'rig.bind.method' is {method!r}; allowed are {list(METHODS)}")
    if mesh.type != "MESH" or armature.type != "ARMATURE":
        raise ValueError(f"Binding needs a mesh object and an armature, got '{mesh.name}' and '{armature.name}'")
    if limit_influences is not None and (
        isinstance(limit_influences, bool) or not isinstance(limit_influences, int) or limit_influences < 1
    ):
        raise ValueError(
            f"Setting 'rig.bind.limit_influences' must be a whole number of at least 1, not {limit_influences!r}"
        )
    if normalize is not None and not isinstance(normalize, bool):
        raise ValueError(f"Setting 'rig.bind.normalize' must be true or false, not {normalize!r}")
    if clean_threshold is not None and (
        isinstance(clean_threshold, bool) or not isinstance(clean_threshold, (int, float))
        or not 0 <= clean_threshold <= 1
    ):
        raise ValueError(f"Setting 'rig.bind.clean_threshold' must be a number from 0 to 1, not {clean_threshold!r}")

    for modifier in [modifier for modifier in mesh.modifiers if _uses(modifier, armature)]:
        mesh.modifiers.remove(modifier)
    for group in [group for group in mesh.vertex_groups if group.name in armature.data.bones]:
        mesh.vertex_groups.remove(group)

    with cli.restored_selection():
        view_layer = bpy.context.view_layer
        for obj in view_layer.objects:
            obj.select_set(obj in (mesh, armature))
        view_layer.objects.active = armature
        bpy.ops.object.parent_set(type=METHODS[method], keep_transform=True)
        view_layer.objects.active = mesh
        if clean_threshold is not None:
            bpy.ops.object.vertex_group_clean(group_select_mode="BONE_DEFORM", limit=clean_threshold)
        if limit_influences is not None:
            bpy.ops.object.vertex_group_limit_total(group_select_mode="BONE_DEFORM", limit=limit_influences)
        if normalize:
            bpy.ops.object.vertex_group_normalize_all(group_select_mode="BONE_DEFORM", lock_active=False)

    measurements = measure_rig(mesh, influence_limit=limit_influences)
    bound = method == "empty_groups" or measurements["vertices_unweighted"] == 0
    return {
        "mesh": mesh.name, "armature": armature.name, "method": method, "bound": bound, "measurements": measurements,
    }


def pose_test(mesh, poses, pictures=None):
    """Deform a mesh in each pose and measure the result; the armature's pose is restored afterwards.

    poses: a list of {"name": str, "bones": {bone name: {"rotation_euler_degrees": [x, y, z]}}}. Every pose starts
    from the rest pose; the rotations are Euler XYZ in the space of the pose bone. A pose can also be
    {"name": str, "action": str, "frame": number}: the pose that action gives the armature at that frame (see
    `action_poses`).
    pictures: None, or {"directory", "mode", "views", "size"}: every pose is rendered with `diagnostics` into
    `<directory>/<pose>/`.

    Returns {"mesh", "armature", "rest": {...}, "poses": [{"name", "measurements", "pictures"}]}. The measurements are
    `pose_volume_ratio` (closed meshes only), `pose_self_intersections`, `pose_stretch_max`, `pose_compress_max` and
    `pose_face_flips`. `rest` holds the self-intersections and the volume of the rest pose, so that the
    intersections a pose adds can be told from those the mesh has anyway.
    """
    if mesh.type != "MESH":
        raise ValueError(f"'{mesh.name}' is not a mesh object")
    armature, _ = rig_parts(mesh)
    if armature is None:
        raise ValueError(f"'{mesh.name}' has no armature")
    names = [pose["name"] for pose in poses]
    if len(set(names)) != len(names):
        raise ValueError(f"Pose names must be unique: {names}")

    results = []
    with cli.restored_selection(), _restored_pose(armature):
        _reset_pose(armature)
        rest = _Evaluated(mesh)
        rest_normals = _face_normals(rest, rest.points)
        weld = _weld_ids(rest.points)
        rest_self = _self_intersections(rest, rest.points, weld)
        for pose in poses:
            _apply_pose(armature, pose)
            posed = _Evaluated(mesh)
            results.append(
                {
                    "name": pose["name"],
                    "measurements": _pose_measurements(armature, rest, rest_normals, posed, weld),
                    "pictures": _render_pose(mesh, pose["name"], pictures) if pictures else [],
                }
            )
    return {
        "mesh": mesh.name,
        "armature": armature.name,
        "rest": {"self_intersections": rest_self, "volume": round(rest.volume, DECIMALS) if rest.closed else None},
        "poses": results,
    }


class _Evaluated:
    """The evaluated mesh of an object in world space: positions, topology and the weights of the vertex groups."""

    def __init__(self, obj):
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            matrix = np.array(obj.matrix_world)
            self.points = capture.read_array(mesh.vertices, "co", np.float64, 3) @ matrix[:3, :3].T + matrix[:3, 3]
            self.edges = capture.read_array(mesh.edges, "vertices", np.int32, 2)
            self.face_size = capture.read_array(mesh.polygons, "loop_total", np.int32)
            self.corner_vertex = capture.read_array(mesh.loops, "vertex_index", np.int32)
            corner_edge = capture.read_array(mesh.loops, "edge_index", np.int32)
            self.triangles = self.corner_vertex[capture.read_array(mesh.loop_triangles, "loops", np.int32, 3)]
            self.triangle_face = capture.read_array(mesh.loop_triangles, "polygon_index", np.int32)
            self.group_names = [group.name for group in obj.vertex_groups]
            self.weights = vertex_weights(mesh, len(self.group_names))
            edge_faces = np.bincount(corner_edge, minlength=len(self.edges))
            self.closed = bool(len(self.edges)) and bool((edge_faces == 2).all())
        finally:
            evaluated.to_mesh_clear()
        self.volume = self.signed_volume(self.points)

    def signed_volume(self, points):
        corners = points[self.triangles]
        return float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum() / 6.0)


def _face_normals(evaluated, points):
    corners = points[evaluated.triangles]
    normals = np.zeros((len(evaluated.face_size), 3))
    np.add.at(normals, evaluated.triangle_face, np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]))
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    return normals / np.where(length > 0, length, 1.0)


def _weld_ids(points):
    """An id per vertex; vertices at the same position have the same id."""
    return np.unique(np.round(points / WELD_DISTANCE), axis=0, return_inverse=True)[1].ravel()


def _self_intersections(evaluated, points, weld):
    """Pairs of triangles that intersect and share no vertex; vertices at the same rest position are shared."""
    tree = BVHTree.FromPolygons(points.tolist(), evaluated.triangles.tolist())
    pairs = np.array(tree.overlap(tree), np.int64).reshape(-1, 2)
    pairs = pairs[pairs[:, 0] < pairs[:, 1]]
    first, second = weld[evaluated.triangles[pairs[:, 0]]], weld[evaluated.triangles[pairs[:, 1]]]
    shared = (first[:, :, None] == second[:, None, :]).any(axis=(1, 2))
    return int((~shared).sum())


def _pose_measurements(armature, rest, rest_normals, posed, weld):
    measurements = {}
    if rest.closed and abs(rest.volume) > 0.0:
        measurements["pose_volume_ratio"] = round(posed.volume / rest.volume, DECIMALS)
    measurements["pose_self_intersections"] = _self_intersections(posed, posed.points, weld)
    rest_length = np.linalg.norm(rest.points[rest.edges[:, 0]] - rest.points[rest.edges[:, 1]], axis=1)
    posed_length = np.linalg.norm(posed.points[posed.edges[:, 0]] - posed.points[posed.edges[:, 1]], axis=1)
    measured = rest_length > LENGTH_FLOOR
    if measured.any():
        measurements["pose_stretch_max"] = round(
            float((posed_length[measured] / rest_length[measured]).max()), DECIMALS
        )
        measurements["pose_compress_max"] = round(
            float((rest_length[measured] / np.maximum(posed_length[measured], LENGTH_FLOOR)).max()), DECIMALS
        )
    measurements["pose_face_flips"] = _face_flips(armature, rest, rest_normals, posed)
    return measurements


def _face_flips(armature, rest, rest_normals, posed):
    """Faces whose normal turned by more than 90 degrees from the rest normal moved by the face's dominant bone.

    The dominant bone of a face is the deform bone with the largest sum of weights over its corners; a face without
    weights is expected to keep its normal. The movement of a bone is the rotation of its pose in world space.
    """
    bones = armature.data.bones
    columns = [index for index, name in enumerate(rest.group_names) if name in bones and bones[name].use_deform]
    expected = rest_normals
    if columns:
        face_start = np.cumsum(rest.face_size) - rest.face_size
        face_weights = np.add.reduceat(rest.weights[:, columns][rest.corner_vertex], face_start, axis=0)
        dominant = face_weights.argmax(axis=1)
        rotations = np.array([_pose_rotation(armature, rest.group_names[column]) for column in columns])
        moved = np.einsum("fij,fj->fi", rotations[dominant], rest_normals)
        expected = np.where((face_weights.max(axis=1) > WEIGHT_TOLERANCE)[:, None], moved, rest_normals)
    return int((np.einsum("ij,ij->i", _face_normals(posed, posed.points), expected) < 0).sum())


def _pose_rotation(armature, bone_name):
    """The rotation, as a 3 x 3 array, that the pose gives a bone in world space."""
    world = armature.matrix_world
    pose_bone = armature.pose.bones[bone_name]
    change = world @ pose_bone.matrix @ pose_bone.bone.matrix_local.inverted() @ world.inverted()
    return np.array(change.to_quaternion().to_matrix())


@contextmanager
def _restored_pose(armature):
    """Put the armature in pose position without animation for the block; restore everything it changes afterwards."""
    scene = bpy.context.scene
    data = armature.animation_data
    found = {
        "pose_position": armature.data.pose_position,
        "frame": scene.frame_current,
        "animated": data is not None,
        "action": data.action if data else None,
        "slot": data.action_slot if data else None,
        "bones": {
            bone.name: (bone.rotation_mode, {key: tuple(getattr(bone, key)) for key in POSE_PROPERTIES})
            for bone in armature.pose.bones
        },
    }
    armature.data.pose_position = "POSE"
    if data is not None:
        data.action = None
    try:
        yield
    finally:
        armature.data.pose_position = found["pose_position"]
        if found["animated"]:
            armature.animation_data.action = found["action"]
            if found["action"] is not None:
                armature.animation_data.action_slot = found["slot"]
        else:
            armature.animation_data_clear()
        scene.frame_set(found["frame"])
        for bone in armature.pose.bones:
            mode, values = found["bones"][bone.name]
            bone.rotation_mode = mode
            for key, value in values.items():
                setattr(bone, key, value)
        bpy.context.view_layer.update()


def _reset_pose(armature):
    for bone in armature.pose.bones:
        bone.location = (0.0, 0.0, 0.0)
        bone.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        bone.rotation_euler = (0.0, 0.0, 0.0)
        bone.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)
        bone.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()


def _apply_pose(armature, pose):
    _reset_pose(armature)
    if "frame" in pose:
        data = armature.animation_data or armature.animation_data_create()
        data.action = bpy.data.actions[pose["action"]]
        if data.action_slot is None:
            data.action_slot = next(iter(data.action.slots), None)
        if data.action_slot is None:
            raise ValueError(f"Action '{pose['action']}' has no slot to animate '{armature.name}'")
        whole = math.floor(pose["frame"])
        bpy.context.scene.frame_set(whole, subframe=pose["frame"] - whole)
        return
    for bone_name, change in pose["bones"].items():
        bone = armature.pose.bones[bone_name]
        bone.rotation_mode = "XYZ"
        bone.rotation_euler = [math.radians(angle) for angle in change["rotation_euler_degrees"]]
    bpy.context.view_layer.update()


def read_poses(poses, armature):
    """Validate a list of poses of the JSON form of `pose_test` for an armature and return it."""
    if not isinstance(poses, list) or not poses:
        raise ValueError(f"The poses must be a list with at least one entry, not {poses!r}")
    for pose in poses:
        if not isinstance(pose, dict) or set(pose) != {"name", "bones"} or not isinstance(pose["name"], str):
            raise ValueError(f"A pose has the keys 'name' and 'bones', not {pose!r}")
        if not isinstance(pose["bones"], dict):
            raise ValueError(f"Pose '{pose['name']}': 'bones' must map bone names to changes")
        for bone_name, change in pose["bones"].items():
            if bone_name not in armature.pose.bones:
                raise ValueError(f"Pose '{pose['name']}': the armature '{armature.name}' has no bone '{bone_name}'")
            angles = change.get("rotation_euler_degrees") if isinstance(change, dict) else None
            if not isinstance(change, dict) or set(change) != set(POSE_BONE_KEYS) or not (
                isinstance(angles, list) and len(angles) == 3
                and all(isinstance(angle, (int, float)) and not isinstance(angle, bool) for angle in angles)
            ):
                raise ValueError(
                    f"Pose '{pose['name']}', bone '{bone_name}': expected "
                    f"{{'rotation_euler_degrees': [x, y, z]}}, got {change!r}"
                )
    return poses


def action_poses(action_name):
    """The poses of an action: one per pose marker, or one per keyframe when it has no markers."""
    action = bpy.data.actions.get(action_name)
    if action is None:
        raise ValueError(f"No action named '{action_name}' in the file")
    if action.pose_markers:
        return [{"name": marker.name, "frame": marker.frame, "action": action.name} for marker in action.pose_markers]
    frames = sorted({
        point.co[0] for layer in action.layers for strip in layer.strips for bag in strip.channelbags
        for curve in bag.fcurves for point in curve.keyframe_points
    })
    if not frames:
        raise ValueError(f"Action '{action_name}' has no pose markers and no keyframes")
    return [{"name": f"frame_{frame:g}", "frame": frame, "action": action.name} for frame in frames]


def _render_pose(mesh, name, pictures):
    directory = Path(pictures["directory"]) / re.sub(r"[^\w.-]", "_", name)
    result = diagnostics.render_diagnostics(mesh, [pictures["mode"]], pictures["views"], directory, pictures["size"])
    return result["files"][pictures["mode"]]


def add_command(commands):
    """Register `rig-build`, `rig-bind`, `rig-check` and `rig-pose-test`.

    One --object gives one JSON object; several --object or --all-meshes give a JSON array. `rig-pose-test` always
    gives an array, one document per mesh and pose.
    """
    build = commands.add_parser("rig-build", help="Create the armature of a mesh from a bones list or a Rigify metarig")
    cli.add_object_arguments(build)
    build.add_argument("--bones", type=cli.path_argument, help="JSON file with the bones list; default: rig.bones")
    build.add_argument(
        "--rigify-metarig", help="Type of the Rigify metarig to add instead; default: rig.rigify.metarig"
    )
    build.add_argument(
        "--rigify-fit", choices=FITS, help="How the metarig is fitted to the mesh; default: rig.rigify.fit"
    )
    build.add_argument(
        "--rigify-generate", action=argparse.BooleanOptionalAction,
        help="Also generate the control rig; default: rig.rigify.generate",
    )
    build.add_argument(
        "--roll", help="Roll type of the bones list ('none' or a Calculate Roll type); default: rig.roll"
    )
    build.add_argument(
        "--armature-name", help="Name pattern of the armature, {name} is the mesh; default: rig.armature_name"
    )
    _add_common_arguments(build, save=True)
    build.set_defaults(run=_run_build)

    bind = commands.add_parser("rig-bind", help="Bind meshes to an armature and clean the weights")
    cli.add_object_arguments(bind)
    bind.add_argument("--armature", help="Name of the armature; default: rig.armature_name for the mesh")
    bind.add_argument("--method", choices=list(METHODS), help="Weighting method; default: rig.bind.method")
    bind.add_argument(
        "--limit-influences", type=int, help="Most bones per vertex; default: rig.bind.limit_influences if set"
    )
    bind.add_argument(
        "--normalize", action=argparse.BooleanOptionalAction,
        help="Make the weights of every vertex sum to 1; default: rig.bind.normalize if set",
    )
    bind.add_argument(
        "--clean-threshold", type=float, help="Remove weights below this; default: rig.bind.clean_threshold if set"
    )
    _add_common_arguments(bind, save=True)
    bind.set_defaults(run=_run_bind)

    check = commands.add_parser("rig-check", help="Measure the bones and weights of a rig")
    cli.add_object_arguments(check)
    check.add_argument(
        "--influence-limit", type=int, help="Most bones per vertex; default: rig.bind.limit_influences if set"
    )
    check.add_argument(
        "--symmetry-axis", choices=AXES, help="Mirror axis of the mesh; default: rig.symmetry.axis if set"
    )
    check.add_argument("--symmetry-left", help="Suffix of left bones; default: rig.symmetry.left if set")
    check.add_argument("--symmetry-right", help="Suffix of right bones; default: rig.symmetry.right if set")
    _add_common_arguments(check, save=False)
    check.set_defaults(run=_run_check)

    posed = commands.add_parser("rig-pose-test", help="Deform a mesh in test poses and measure the result")
    cli.add_object_arguments(posed)
    posed.add_argument("--poses", type=cli.path_argument, help="JSON file with the poses; default: rig.test_poses")
    posed.add_argument("--action", help="Name of an action whose pose markers (or keyframes) are the poses")
    posed.add_argument("--pictures", metavar="DIR", type=cli.path_argument, help="Render every pose into DIR/<pose>/")
    posed.add_argument("--views", help=f"Comma list of {','.join(diagnostics.VIEWS)} for --pictures; default: all")
    posed.add_argument(
        "--picture-mode", choices=diagnostics.MODES, default=DEFAULT_PICTURE_MODE, help="Diagnostic mode of --pictures"
    )
    posed.add_argument("--size", type=int, default=diagnostics.DEFAULT_SIZE, help="Edge length of a picture in pixels")
    _add_common_arguments(posed, save=False)
    posed.set_defaults(run=_run_pose_test)


def _add_common_arguments(parser, save):
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
    if save:
        cli.add_save_argument(parser)
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")


def _settings(args, profile, asset):
    """The settings of an asset, with the --set arguments laid over them."""
    settings = {} if profile is None else profiles.resolve_settings(profile, asset, args.asset_class, args.target)[1]
    return cli.apply_setting_arguments(settings, args)


def _report(args, profile, asset, measurements):
    if profile is None:
        return {"asset": asset, "source": cli.SOURCE, "measurements": measurements}
    return profiles.build_report(asset, cli.SOURCE, measurements, profile, args.asset_class, args.target)


def _find_object(name):
    if name not in bpy.data.objects:
        raise ValueError(f"No object named '{name}' in the file")
    return bpy.data.objects[name]


def _flag(value, key):
    if not isinstance(value, bool):
        raise ValueError(f"Setting '{key}' must be true or false, not {value!r}")
    return value


def _build_source(args, settings):
    """Return ('bones', list) or ('rigify', metarig type) from the arguments, else from the settings; one of them."""
    rig = settings.get("rig", {})
    if args.bones and args.rigify_metarig:
        raise ValueError("Give --bones or --rigify-metarig, not both")
    if args.bones:
        return "bones", _read_json(args.bones)
    if args.rigify_metarig:
        return "rigify", args.rigify_metarig
    if "bones" in rig and "metarig" in rig.get("rigify", {}):
        raise ValueError(
            "The settings 'rig.bones' and 'rig.rigify.metarig' are both set; "
            "use one of them or pass --bones or --rigify-metarig"
        )
    if "bones" in rig:
        return "bones", rig["bones"]
    if "metarig" in rig.get("rigify", {}):
        return "rigify", rig["rigify"]["metarig"]
    raise ValueError(
        "Setting 'rig.bones' or 'rig.rigify.metarig' is not set; "
        "pass --bones or --rigify-metarig, or add one of the settings to the profile"
    )


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Cannot read '{path}': {error}") from error


def _run_build(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        settings = _settings(args, profile, obj.name)
        pattern = cli.option(args.armature_name, settings, "rig", "armature_name")
        kind, source = _build_source(args, settings)
        if kind == "bones":
            built = build_rig(obj, source, pattern, cli.option(args.roll, settings, "rig", "roll"))
        else:
            generate = _flag(
                cli.option(args.rigify_generate, settings, "rig", "rigify", "generate"), "rig.rigify.generate"
            )
            built = build_rigify_rig(
                obj, source, cli.option(args.rigify_fit, settings, "rig", "rigify", "fit"), generate, pattern,
                profiles.require_setting(settings, "rig", "rigify", "metarig_name") if generate else None,
            )
        extra = {"metarig": built["metarig"]} if "metarig" in built else {}
        report = _report(args, profile, built["armature"], built["measurements"])
        documents.append({**report, "mesh": obj.name, **extra})
    cli.save_if_asked(args)
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0


def _optional(argument, settings, *path):
    """The argument, else the setting at path; None when neither is given."""
    if argument is not None:
        return argument
    value = settings
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _run_bind(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for mesh in cli.select_objects(args):
        settings = _settings(args, profile, mesh.name)
        armature = _find_object(
            args.armature or profiles.require_setting(settings, "rig", "armature_name").format(name=mesh.name)
        )
        bound = bind_mesh(
            mesh, armature, cli.option(args.method, settings, "rig", "bind", "method"),
            _optional(args.limit_influences, settings, "rig", "bind", "limit_influences"),
            _optional(args.normalize, settings, "rig", "bind", "normalize"),
            _optional(args.clean_threshold, settings, "rig", "bind", "clean_threshold"),
        )
        documents.append(
            {**_report(args, profile, mesh.name, bound["measurements"]), "armature": armature.name,
             "method": bound["method"], "bound": bound["bound"]}
        )
    cli.save_if_asked(args)
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    failed = any(document["bound"] is False or document.get("passed") is False for document in documents)
    return cli.EXIT_FAILED if failed else 0


def _symmetry(args, settings):
    """{"axis", "left", "right"} from the arguments and settings, or None when none of the three is given."""
    given = {
        "axis": _optional(args.symmetry_axis, settings, "rig", "symmetry", "axis"),
        "left": _optional(args.symmetry_left, settings, "rig", "symmetry", "left"),
        "right": _optional(args.symmetry_right, settings, "rig", "symmetry", "right"),
    }
    if all(value is None for value in given.values()):
        return None
    missing = [f"rig.symmetry.{key}" for key, value in given.items() if value is None]
    if missing:
        raise ValueError(f"The symmetry needs axis, left and right; {missing} not set")
    if given["axis"] not in AXES:
        raise ValueError(f"Setting 'rig.symmetry.axis' is {given['axis']!r}; allowed are {list(AXES)}")
    return given


def _run_check(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        settings = _settings(args, profile, obj.name)
        measurements = measure_rig(
            obj, _optional(args.influence_limit, settings, "rig", "bind", "limit_influences"), _symmetry(args, settings)
        )
        documents.append(_report(args, profile, obj.name, measurements))
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0


def _run_pose_test(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    if args.poses and args.action:
        raise ValueError("Give --poses or --action, not both")
    views = [view for view in args.views.split(",") if view] if args.views else list(diagnostics.VIEWS)
    documents = []
    for obj in cli.select_objects(args):
        armature, meshes = rig_parts(obj)
        if armature is None:
            raise ValueError(f"'{obj.name}' has no armature")
        settings = _settings(args, profile, obj.name)
        if args.action:
            poses = action_poses(args.action)
        else:
            poses = read_poses(
                _read_json(args.poses) if args.poses else profiles.require_setting(settings, "rig", "test_poses"),
                armature,
            )
        pictures = (
            {"directory": args.pictures, "mode": args.picture_mode, "views": views, "size": args.size}
            if args.pictures else None
        )
        for mesh in meshes:
            tested = pose_test(mesh, poses, pictures)
            for pose in tested["poses"]:
                documents.append(
                    {**_report(args, profile, f"{mesh.name}|{pose['name']}", pose["measurements"]),
                     "mesh": mesh.name, "pose": pose["name"], "pictures": pose["pictures"], "rest": tested["rest"]}
                )
    cli.write_result(documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
