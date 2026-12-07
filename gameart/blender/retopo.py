"""Retopologise a dense or messy mesh into a low-poly in Blender, and measure the edge flow of a mesh.

`build_retopo` makes a new object from the evaluated mesh of a source object with one recipe (QuadriFlow, voxel
remesh, collapse decimate) and then the post steps that the settings switch on. The source is never changed. Nothing
about the recipe, the budget or the steps is built in: every value comes from arguments or `retopo.*` settings
(docs/retopo.md). The result is measured, and its deviation from the source is a measurement that a profile rule can
judge (`retopo_max_distance`, `retopo_mean_distance`, `retopo_volume_ratio`).

`measure_edge_flow` measures how a mesh is built: face types, poles, closed edge loops, quad quality, edge lengths and
the loops that lie in the transition zone of a joint's weights. It only measures; the limits belong in the profile.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import retopo
    retopo.measure_edge_flow(bpy.data.objects["SM_Crate_01"])

Headless: `run.py -- retopo` and `run.py -- edge-flow`, see run.py and add_command below.
"""
import argparse
import math
from typing import NamedTuple

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from gameart import profile as profiles
from gameart.blender import cli, measure
from gameart.blender.measure import DECIMALS, measure_object

RESULT_PROPERTY = "gameart_retopo"  # custom property of a result object; its value is the name of the source
RECIPES = ("quadriflow", "voxel", "decimate")
# Shrinkwrap methods that need no further option (projection axes, subdivision of the target).
SHRINKWRAP_METHODS = ("NEAREST_SURFACEPOINT", "NEAREST_VERTEX")
DISTANCE_MAX_SAMPLES = 200_000  # More samples per direction than this are thinned out evenly; a bound on the time.
DEGENERATE_LENGTH = 1e-9  # Metres; quads with a shorter edge are left out of the quad quality ids.
FLOAT_FLOOR = 1e-30  # Keeps the division by the size of a zero vector from being 0 / 0.


class _Options:
    """The `retopo` settings of one run. Reading a key that is not set is an error; every key read is remembered."""

    def __init__(self, settings):
        self._settings = settings
        self.used = {}

    def has(self, *path):
        value = self._settings.get("retopo", {})
        for key in path:
            if not isinstance(value, dict) or key not in value:
                return False
            value = value[key]
        return True

    def get(self, *path):
        value = profiles.require_setting(self._settings, "retopo", *path)
        self.used[".".join(path)] = value
        return value

    def flag(self, *path):
        value = self.get(*path)
        if not isinstance(value, bool):
            raise ValueError(f"Setting '{_key(path)}' must be true or false, not {value!r}")
        return value

    def switch(self, *path):
        """A post step: on when the setting is true, off when it is false or not set."""
        if not self.has(*path):
            self.used[".".join(path)] = False
            return False
        return self.flag(*path)

    def number(self, *path, whole=False, minimum=0, strict=True):
        """A number above `minimum` (at least `minimum` when strict is false); no limit when `minimum` is None."""
        value = self.get(*path)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or (whole and value != int(value)):
            raise ValueError(f"Setting '{_key(path)}' must be a {'whole ' if whole else ''}number, not {value!r}")
        if minimum is not None and (value < minimum or (strict and value == minimum)):
            comparison = "above" if strict else "at least"
            raise ValueError(f"Setting '{_key(path)}' must be {comparison} {minimum}, not {value!r}")
        return int(value) if whole else value

    def choice(self, *path, allowed):
        value = self.get(*path)
        if value not in allowed:
            raise ValueError(f"Setting '{_key(path)}' is {value!r}; allowed are {list(allowed)}")
        return value


def _key(path):
    return "retopo." + ".".join(path)


def build_retopo(obj, settings):
    """Create the retopologised copy of a mesh object and return what was built.

    obj: the source mesh object; its evaluated mesh (modifiers applied) is the input. It is not changed.
    settings: the resolved settings of the asset; the `retopo` section holds `recipe`, `name` (a pattern with `{name}`
    for the source's name) and the keys of the recipe and of the post steps that docs/retopo.md lists. An existing
    object of that name is replaced when an earlier run made it; any other object of that name is an error.

    The recipe runs first, then the steps that are switched on, always in this order: `merge_distance`,
    `shrinkwrap`, `triangulate`, `transfer_normals`. Lengths in the settings are metres.

    Returns {"source", "name", "recipe", "settings", "requested", "reached", "measurements"}: the settings that were
    read, the target the recipe was asked for, the faces and triangles reached with their share of the source's
    triangles, and `measure_object` of the result with the `retopo_*` ids of measure_deviation.
    """
    if obj.type != "MESH":
        raise ValueError(f"Object '{obj.name}' is not a mesh object")
    options = _Options(settings)
    recipe = options.choice("recipe", allowed=RECIPES)
    pattern = options.get("name")
    if not isinstance(pattern, str) or not pattern:
        raise ValueError(f"Setting 'retopo.name' must be a name pattern such as '{{name}}_low', not {pattern!r}")
    name = pattern.format(name=obj.name)
    if name == obj.name:
        raise ValueError(f"The result would replace the source '{obj.name}'; change 'retopo.name'")

    bpy.context.view_layer.update()  # transforms that were just set reach matrix_world
    source_triangles = len(_surface(obj).triangles)
    with cli.restored_selection():
        result = _new_result(obj, name)
        try:
            requested = RECIPE_FUNCTIONS[recipe](result, options)
            _post_steps(result, obj, options)
        except Exception:
            _remove(result)
            raise
        bpy.context.view_layer.update()
        measurements = {**measure_object(result), **measure_deviation(obj, result)}
    return {
        "source": obj.name,
        "name": result.name,
        "recipe": recipe,
        "settings": options.used,
        "requested": requested,
        "reached": {
            "faces": measurements["faces"],
            "triangles": measurements["triangles"],
            "triangle_ratio": round(measurements["triangles"] / source_triangles, DECIMALS),
        },
        "measurements": measurements,
    }


def quadriflow(result, options):
    """QuadriFlow remesh of the result to `retopo.target_faces` faces; returns the requested target.

    The remesh aims at the face count; it ends within some percent of it, usually below. A mesh QuadriFlow cannot
    process (open or non-manifold input, for example) is a ValueError that carries Blender's reason.
    """
    target = options.number("target_faces", whole=True)
    flags = {
        "use_mesh_symmetry": options.flag("quadriflow", "use_symmetry"),
        "use_preserve_sharp": options.flag("quadriflow", "preserve_sharp"),
        "use_preserve_boundary": options.flag("quadriflow", "preserve_boundary"),
        "preserve_attributes": options.flag("quadriflow", "preserve_attributes"),
        "smooth_normals": options.flag("quadriflow", "smooth_normals"),
    }
    seed = options.number("quadriflow", "seed", whole=True, minimum=0, strict=False)
    _activate(result)
    _run_operator(
        bpy.ops.object.quadriflow_remesh, "quadriflow", mode="FACES", target_faces=target, seed=seed, **flags
    )
    return {"target_faces": target}


def voxel(result, options):
    """Voxel remesh of the result at `retopo.voxel_size` metres, then a collapse to `retopo.target_triangles` if set.

    The voxel size is converted into the object's local units, so the object needs a uniform scale.
    """
    size = options.number("voxel_size")
    mesh = result.data
    mesh.remesh_mode = "VOXEL"
    mesh.remesh_voxel_size = _local_length(result, size)
    mesh.remesh_voxel_adaptivity = options.number("voxel", "adaptivity", minimum=0, strict=False)
    mesh.use_remesh_fix_poles = options.flag("voxel", "fix_poles")
    mesh.use_remesh_preserve_volume = options.flag("voxel", "preserve_volume")
    mesh.use_remesh_preserve_attributes = options.flag("voxel", "preserve_attributes")
    _activate(result)
    _run_operator(bpy.ops.object.voxel_remesh, "voxel")
    requested = {"voxel_size": size}
    if options.has("target_triangles"):
        requested["target_triangles"] = _collapse_to(result, options, target_triangles=True)
    return requested


def decimate(result, options):
    """Collapse decimate of the result to `retopo.target_triangles` or to the share `retopo.ratio`."""
    if options.has("target_triangles") == options.has("ratio"):
        raise ValueError("Set exactly one of 'retopo.target_triangles' and 'retopo.ratio' for the decimate recipe")
    if options.has("ratio"):
        return {"ratio": _collapse_to(result, options, target_triangles=False)}
    return {"target_triangles": _collapse_to(result, options, target_triangles=True)}


RECIPE_FUNCTIONS = {"quadriflow": quadriflow, "voxel": voxel, "decimate": decimate}


def _collapse_to(result, options, target_triangles):
    """Collapse the result to the triangle count or ratio in the options and return that target."""
    triangles = _triangles(result.data)
    if target_triangles:
        target = options.number("target_triangles", whole=True)
        if target > triangles:
            raise ValueError(f"'retopo.target_triangles' is {target}, the mesh has only {triangles} triangles")
        ratio = target / triangles
    else:
        target = ratio = options.number("ratio")
        if ratio > 1:
            raise ValueError(f"Setting 'retopo.ratio' must not exceed 1, not {ratio!r}")
    symmetry = options.flag("decimate", "use_symmetry")
    properties = {"decimate_type": "COLLAPSE", "ratio": ratio, "use_symmetry": symmetry}
    if symmetry:
        axes = _enum(bpy.types.DecimateModifier, "symmetry_axis")
        properties["symmetry_axis"] = options.choice("decimate", "symmetry_axis", allowed=axes)
    _apply_modifier(result, "DECIMATE", **properties)
    return target


def _post_steps(result, source, options):
    if options.has("merge_distance"):
        distance = options.number("merge_distance")
        _apply_modifier(result, "WELD", mode="ALL", merge_threshold=_local_length(result, distance))
    if options.switch("shrinkwrap"):
        method = options.choice("shrinkwrap_method", allowed=SHRINKWRAP_METHODS)
        mode = options.choice("shrinkwrap_mode", allowed=_enum(bpy.types.ShrinkwrapModifier, "wrap_mode"))
        offset = options.number("shrinkwrap_offset", minimum=None)
        _apply_modifier(
            result, "SHRINKWRAP", target=source, wrap_method=method, wrap_mode=mode,
            offset=_local_length(result, offset),
        )
    if options.switch("triangulate"):
        _apply_modifier(
            result, "TRIANGULATE", min_vertices=4,
            quad_method=options.choice(
                "triangulate_quad_method", allowed=_enum(bpy.types.TriangulateModifier, "quad_method")
            ),
            ngon_method=options.choice(
                "triangulate_ngon_method", allowed=_enum(bpy.types.TriangulateModifier, "ngon_method")
            ),
        )
    if options.switch("transfer_normals"):
        _apply_modifier(
            result, "DATA_TRANSFER", object=source, use_object_transform=True, use_loop_data=True,
            data_types_loops={"CUSTOM_NORMAL"}, mix_mode="REPLACE", mix_factor=1.0,
            loop_mapping=options.choice(
                "transfer_normals_mapping", allowed=_enum(bpy.types.DataTransferModifier, "loop_mapping")
            ),
        )


def _new_result(source, name):
    """A new object `name` with the evaluated mesh, transform, parent and collections of the source."""
    existing = bpy.data.objects.get(name)
    if existing is not None and RESULT_PROPERTY not in existing:
        raise ValueError(f"An object named '{name}' exists already and is not a retopo result")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(
        source.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph
    )
    if existing is not None:
        _remove(existing)
    mesh.name = name
    result = bpy.data.objects.new(name, mesh)
    for collection in source.users_collection:
        collection.objects.link(result)
    result.parent = source.parent
    result.matrix_parent_inverse = source.matrix_parent_inverse.copy()
    result.matrix_basis = source.matrix_basis.copy()
    result[RESULT_PROPERTY] = source.name
    bpy.context.view_layer.update()  # the transform reaches matrix_world, which the lengths in metres need
    return result


def _remove(obj):
    mesh = obj.data
    bpy.data.objects.remove(obj)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _activate(obj):
    """Make obj the only selected and the active object, as the operators need; the caller restores the selection."""
    for other in bpy.context.view_layer.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def _run_operator(operator, label, **arguments):
    try:
        outcome = operator(**arguments)
    except RuntimeError as error:  # Blender reports the reason of a failed operator as the message of the error
        raise ValueError(f"The recipe '{label}' failed: {str(error).removeprefix('Error: ').strip()}") from error
    if outcome != {"FINISHED"}:
        raise ValueError(f"The recipe '{label}' did not finish: {sorted(outcome)}")


def _apply_modifier(obj, modifier_type, **properties):
    """Replace the mesh of obj with its evaluation after one modifier of this type."""
    modifier = obj.modifiers.new(modifier_type.title(), modifier_type)
    try:
        for key, value in properties.items():
            setattr(modifier, key, value)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(
            obj.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph
        )
    finally:
        obj.modifiers.remove(modifier)
    old = obj.data
    mesh.name = old.name
    obj.data = mesh
    if old.users == 0:
        bpy.data.meshes.remove(old)


def _enum(rna_type, prop):
    """The identifiers of an enum property of a Blender type, as this Blender offers them."""
    return [item.identifier for item in rna_type.bl_rna.properties[prop].enum_items]


def _local_length(obj, metres):
    """A length in metres as a length in the local units of obj; needs the same scale on every axis."""
    scale = np.abs(np.array(obj.matrix_world.to_scale()))
    if scale.max() - scale.min() > measure.TRANSFORM_TOLERANCE * scale.max():
        raise ValueError(
            f"'{obj.name}' is scaled by {scale.tolist()}; a length in metres cannot be converted. Apply the scale "
            "(apply-transforms --scale) or use a uniform scale"
        )
    return metres / (measure.scene_unit_scale() * scale.max())


def _triangles(mesh):
    return sum(len(polygon.vertices) - 2 for polygon in mesh.polygons)


def _read(collection, attribute, dtype, width=1):
    values = np.empty(len(collection) * width, dtype)
    collection.foreach_get(attribute, values)
    return values.reshape(-1, width) if width > 1 else values


def _round(value):
    return round(float(value), DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0


class _Surface(NamedTuple):
    points: np.ndarray  # (V, 3) world space, metres
    triangles: np.ndarray  # (T, 3) vertex indices
    centres: np.ndarray  # (F, 3) face centres, world space, metres
    closed: bool  # every edge belongs to exactly two faces


def _surface(obj):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        if not mesh.polygons:
            raise ValueError(f"Mesh object '{obj.name}' has no faces")
        mesh.calc_loop_triangles()
        matrix = np.array(obj.matrix_world)
        unit_scale = measure.scene_unit_scale()
        corner_vert = _read(mesh.loops, "vertex_index", np.int32)
        edge_faces = np.bincount(_read(mesh.loops, "edge_index", np.int32), minlength=len(mesh.edges))
        return _Surface(
            points=(_read(mesh.vertices, "co", np.float64, 3) @ matrix[:3, :3].T + matrix[:3, 3]) * unit_scale,
            triangles=corner_vert[_read(mesh.loop_triangles, "loops", np.int32, 3)],
            centres=(_read(mesh.polygons, "center", np.float64, 3) @ matrix[:3, :3].T + matrix[:3, 3]) * unit_scale,
            closed=bool((edge_faces == 2).all()),
        )
    finally:
        evaluated.to_mesh_clear()


def _volume(surface):
    corners = surface.points[surface.triangles]
    return abs(float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum()) / 6.0)


def _distances(samples, surface):
    """Distance in metres of every sample point to the nearest point of the surface, found exactly in a BVH tree."""
    tree = BVHTree.FromPolygons(surface.points.tolist(), surface.triangles.tolist(), all_triangles=True)
    samples = samples[:: math.ceil(len(samples) / DISTANCE_MAX_SAMPLES)]
    return np.array([tree.find_nearest(Vector(sample))[3] for sample in samples])


def measure_deviation(source, result):
    """How far a retopology result lies from its source: the `retopo_*` ids of docs/measurements.md.

    Both objects are taken as evaluated, in world space, in metres. Two sets of sample points are looked up in a BVH
    tree of the other mesh: the vertices and face centres of the result against the source surface, which shows
    where the result lies off the source, and the vertices of the source against the result surface, which shows
    parts of the source that the result does not cover. `retopo_max_distance` is the largest distance of either set,
    `retopo_mean_distance` the mean of the two set means (so the denser mesh does not decide it). More than
    DISTANCE_MAX_SAMPLES points per set are thinned out by taking every n-th. A dent that no sample lies in is not seen.
    `retopo_volume_ratio` is the volume of the result over that of the source and only present when both are closed.
    """
    source_surface, result_surface = _surface(source), _surface(result)
    to_source = _distances(np.concatenate([result_surface.points, result_surface.centres]), source_surface)
    to_result = _distances(source_surface.points, result_surface)
    measurements = {
        "retopo_max_distance": _round(max(to_source.max(), to_result.max())),
        "retopo_mean_distance": _round((to_source.mean() + to_result.mean()) / 2),
    }
    if source_surface.closed and result_surface.closed and _volume(source_surface) > 0:
        measurements["retopo_volume_ratio"] = _round(_volume(result_surface) / _volume(source_surface))
    return measurements


def measure_edge_flow(obj, joints=(), weight_min=None, weight_max=None):
    """Measure how the evaluated mesh of an object is built; the ids are listed in docs/measurements.md.

    Lengths are metres in world space. The ids of the quads are left out without quads, and without a closed edge loop
    the loop lengths are left out.

    An edge loop is a chain of edges that runs straight on at every vertex it passes. At an interior vertex with four
    edges, each with two faces, the loop continues on the edge opposite to the one it came in on (the edge that shares
    no face with it). At a vertex that has exactly two boundary edges, the boundary edges continue each other, so an
    open border is a loop as well. Everywhere else, at poles, at vertices with other valences and at non-manifold
    edges, a loop ends. A loop is closed when it ends nowhere; its length is the sum of its edge lengths.

    joints: names of vertex groups (the names of the bones of an armature work the same). For each one the closed
    loops are counted whose every vertex has a weight in that group strictly between weight_min and weight_max, the
    transition zone of the joint; a vertex that is not in the group has weight 0. A loop with a vertex outside the zone
    is not counted. Adds `joint_names`, `joint_loops` (one count per joint, in the order given) and `joint_loops_min`.
    """
    if obj.type != "MESH":
        raise ValueError(f"Object '{obj.name}' is not a mesh object")
    joints = list(joints)
    if joints and (weight_min is None or weight_max is None or not 0 <= weight_min < weight_max <= 1):
        raise ValueError(f"The joint weights must satisfy 0 <= min < max <= 1, not {weight_min!r} and {weight_max!r}")

    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        if not mesh.polygons:
            raise ValueError(f"Mesh object '{obj.name}' has no faces")
        matrix = np.array(obj.matrix_world)
        scale = measure.scene_unit_scale()
        points = (_read(mesh.vertices, "co", np.float64, 3) @ matrix[:3, :3].T + matrix[:3, 3]) * scale
        edges = _read(mesh.edges, "vertices", np.int32, 2)
        face_size = _read(mesh.polygons, "loop_total", np.int32)
        corner_vert = _read(mesh.loops, "vertex_index", np.int32)
        corner_edge = _read(mesh.loops, "edge_index", np.int32)
        weights = _joint_weights(obj, mesh, joints)
    finally:
        evaluated.to_mesh_clear()

    face_count = len(face_size)
    edge_faces = np.bincount(corner_edge, minlength=len(edges))
    valence, on_open_edge = measure.vertex_valence(edges, edge_faces, len(points))
    poles_3 = int(((valence == 3) & ~on_open_edge).sum())
    poles_5 = int(((valence == 5) & ~on_open_edge).sum())
    poles_over_5 = int((valence > 5).sum())
    edge_length = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)
    quads = face_size == 4

    measurements = {
        "quad_ratio": _round(quads.sum() / face_count),
        "triangle_ratio": _round((face_size == 3).sum() / face_count),
        "ngon_ratio": _round((face_size > 4).sum() / face_count),
        "poles_3": poles_3,
        "poles_5": poles_5,
        "poles_over_5": poles_over_5,
        "pole_ratio": _round((poles_3 + poles_5 + poles_over_5) / len(points)),
        "edge_length_min": _round(edge_length.min()),
        "edge_length_max": _round(edge_length.max()),
        "edge_length_mean": _round(edge_length.mean()),
    }
    if quads.any():
        measurements.update(_quad_quality(points, face_size, corner_vert))
        loop_of_edge, closed = _edge_loops(edges, edge_faces, corner_vert, corner_edge, face_size, len(points))
        lengths = np.bincount(loop_of_edge[loop_of_edge >= 0], edge_length[loop_of_edge >= 0], minlength=len(closed))
        measurements["edge_loops_closed"] = int(closed.sum())
        if closed.any():
            measurements["edge_loop_length_min"] = _round(lengths[closed].min())
            measurements["edge_loop_length_max"] = _round(lengths[closed].max())
        if joints:
            inside = (weights > weight_min) & (weights < weight_max)
            counts = [_loops_in_zone(zone[edges].all(axis=1), loop_of_edge, closed) for zone in inside]
            measurements.update({"joint_names": joints, "joint_loops": counts, "joint_loops_min": min(counts)})
    return measurements


def _joint_weights(obj, mesh, names):
    """(joints, vertices) weights of the vertex groups of the evaluated mesh; 0 where a vertex is not in the group."""
    column = {}
    for position, name in enumerate(names):
        group = obj.vertex_groups.get(name)
        if group is None:
            raise ValueError(f"Object '{obj.name}' has no vertex group '{name}'")
        column[group.index] = position
    weights = np.zeros((len(names), len(mesh.vertices)))
    if names:
        for vertex in mesh.vertices:
            for entry in vertex.groups:
                if entry.group in column:
                    weights[column[entry.group], vertex.index] = entry.weight
    return weights


def _quad_quality(points, face_size, corner_vert):
    """Aspect, skew and planarity of the quads; quads with an edge shorter than DEGENERATE_LENGTH are left out."""
    start = (np.cumsum(face_size) - face_size)[face_size == 4]
    corners = points[corner_vert[start[:, None] + np.arange(4)]]  # (Q, 4, 3)
    sides = np.roll(corners, -1, axis=1) - corners  # side i runs from corner i to corner i + 1
    lengths = np.linalg.norm(sides, axis=2)
    valid = lengths.min(axis=1) > DEGENERATE_LENGTH
    if not valid.any():
        return {}
    corners, sides, lengths = corners[valid], sides[valid], lengths[valid]
    aspect = lengths.max(axis=1) / lengths.min(axis=1)
    incoming, outgoing = -np.roll(sides, 1, axis=1), sides  # the two sides at every corner, both pointing away
    cosine = np.einsum("qci,qci->qc", incoming, outgoing) / (np.roll(lengths, 1, axis=1) * lengths)
    skew = np.abs(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0))) - 90.0)
    normal_a = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normal_b = np.cross(corners[:, 2] - corners[:, 0], corners[:, 3] - corners[:, 0])
    size = np.linalg.norm(normal_a, axis=1) * np.linalg.norm(normal_b, axis=1)
    # A triangle without area has no normal; its dot product is 0, so the quad counts as 90 degrees bent.
    planarity = np.degrees(np.arccos(np.clip((normal_a * normal_b).sum(axis=1) / np.maximum(size, FLOAT_FLOOR), -1, 1)))
    return {
        "quad_aspect_max": _round(aspect.max()),
        "quad_aspect_mean": _round(aspect.mean()),
        "quad_skew_max_degrees": _round(skew.max()),
        "face_planarity_max_degrees": _round(planarity.max()),
    }


def _edge_loops(edges, edge_faces, corner_vert, corner_edge, face_size, vertex_count):
    """Return (loop of every edge, closed flag of every loop) for the loops defined in measure_edge_flow.

    The loop of an edge that continues nowhere is -1.
    """
    face_start = np.cumsum(face_size) - face_size
    previous = np.arange(len(corner_vert)) - 1
    previous[face_start] = face_start + face_size - 1
    side_a, side_b = corner_edge[previous], corner_edge
    share_a_face = set(zip(np.minimum(side_a, side_b).tolist(), np.maximum(side_a, side_b).tolist()))

    around = [[] for _ in range(vertex_count)]
    for edge, (first, second) in enumerate(edges.tolist()):
        around[first].append(edge)
        around[second].append(edge)
    faces_of = edge_faces.tolist()
    links = []
    for incident in around:
        boundary = [edge for edge in incident if faces_of[edge] == 1]
        if len(incident) == 4 and all(faces_of[edge] == 2 for edge in incident):
            first = incident[0]
            opposite = [edge for edge in incident[1:] if (min(first, edge), max(first, edge)) not in share_a_face]
            if len(opposite) == 1:
                rest = [edge for edge in incident[1:] if edge != opposite[0]]
                links += [(first, opposite[0]), (rest[0], rest[1])]
        elif len(boundary) == 2 and all(faces_of[edge] in (1, 2) for edge in incident):
            links.append(tuple(boundary))

    parent = list(range(len(edges)))

    def root(edge):
        while parent[edge] != edge:
            parent[edge] = parent[parent[edge]]
            edge = parent[edge]
        return edge

    degree = np.zeros(len(edges), int)
    for first, second in links:
        parent[root(first)] = root(second)
        degree[first] += 1
        degree[second] += 1
    linked = np.flatnonzero(degree)
    loop_ids, loop_of_linked = np.unique([root(edge) for edge in linked], return_inverse=True)
    loop_of_edge = np.full(len(edges), -1)
    loop_of_edge[linked] = loop_of_linked
    # An edge is passed through at both of its ends in a closed loop, and at only one end where a loop ends.
    open_edges = np.bincount(loop_of_linked, (degree[linked] < 2).astype(int), minlength=len(loop_ids))
    return loop_of_edge, open_edges == 0


def _loops_in_zone(edge_inside, loop_of_edge, closed):
    """Number of closed loops all of whose edges are inside the zone."""
    linked = loop_of_edge >= 0
    outside = np.bincount(loop_of_edge[linked], (~edge_inside[linked]).astype(int), minlength=len(closed))
    return int((closed & (outside == 0)).sum())


def add_command(commands):
    """Register `retopo` and `edge-flow`."""
    parser = commands.add_parser("retopo", help="Make a low-poly from a dense mesh with a recipe, measure the result")
    cli.add_object_arguments(parser)
    parser.add_argument("--recipe", choices=RECIPES, help="Default: retopo.recipe")
    parser.add_argument("--name", help="Name of the result, `{name}` is the source's name; default: retopo.name")
    parser.add_argument("--target-faces", type=int, help="quadriflow: value of retopo.target_faces")
    parser.add_argument("--target-triangles", type=int, help="decimate, voxel: value of retopo.target_triangles")
    parser.add_argument("--ratio", type=float, help="decimate: value of retopo.ratio")
    parser.add_argument("--voxel-size", type=float, help="voxel: value of retopo.voxel_size in metres")
    parser.add_argument("--merge-distance", type=float, help="Value of retopo.merge_distance in metres")
    for step in ("shrinkwrap", "transfer-normals", "triangulate"):
        parser.add_argument(
            f"--{step}", dest=step.replace("-", "_"), action=argparse.BooleanOptionalAction,
            help=f"Value of retopo.{step.replace('-', '_')}; wins over the profile",
        )
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
    cli.add_save_argument(parser)
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_retopo)

    parser = commands.add_parser("edge-flow", help="Measure the edge flow of meshes, optionally judge them")
    cli.add_object_arguments(parser)
    parser.add_argument("--joints", help="Comma separated vertex groups of the joints; default: rig.joint_groups")
    parser.add_argument("--joint-weight-min", type=float, help="Value of edge_flow.joint_weight_min")
    parser.add_argument("--joint-weight-max", type=float, help="Value of edge_flow.joint_weight_max")
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_edge_flow)


def _run_retopo(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    objects = cli.select_objects(args)
    if len(objects) != 1:
        raise ValueError("Name exactly one source object with --object")
    obj = objects[0]
    class_name, settings = (
        (args.asset_class, {}) if profile is None
        else profiles.resolve_settings(profile, obj.name, args.asset_class, args.target)
    )
    settings = cli.apply_setting_arguments(settings, args)
    given = {
        key: value for key, value in {
            "recipe": args.recipe, "name": args.name, "target_faces": args.target_faces,
            "target_triangles": args.target_triangles, "ratio": args.ratio, "voxel_size": args.voxel_size,
            "merge_distance": args.merge_distance, "shrinkwrap": args.shrinkwrap,
            "transfer_normals": args.transfer_normals, "triangulate": args.triangulate,
        }.items() if value is not None
    }
    # A target given on the command line replaces the other kind of target of the profile.
    section = {
        key: value for key, value in settings.get("retopo", {}).items()
        if not (key == "ratio" and "target_triangles" in given) and not (key == "target_triangles" and "ratio" in given)
    }
    built = build_retopo(obj, {**settings, "retopo": {**section, **given}})
    if profile is None:
        document = {"asset": obj.name, "source": cli.SOURCE, "measurements": built["measurements"]}
    else:
        document = profiles.build_report(obj.name, cli.SOURCE, built["measurements"], profile, class_name, args.target)
    cli.save_if_asked(args)
    cli.write_result(
        {**document, **{key: built[key] for key in ("name", "recipe", "settings", "requested", "reached")}}, args.output
    )
    return cli.EXIT_FAILED if document.get("passed") is False else 0


def _run_edge_flow(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        class_name, settings = (
            (args.asset_class, {}) if profile is None
            else profiles.resolve_settings(profile, obj.name, args.asset_class, args.target)
        )
        settings = cli.apply_setting_arguments(settings, args)
        joints = args.joints.split(",") if args.joints else settings.get("rig", {}).get("joint_groups", [])
        weight_min = weight_max = None
        if joints:
            weight_min = cli.option(args.joint_weight_min, settings, "edge_flow", "joint_weight_min")
            weight_max = cli.option(args.joint_weight_max, settings, "edge_flow", "joint_weight_max")
        measurements = measure_edge_flow(obj, joints, weight_min, weight_max)
        if profile is None:
            documents.append({"asset": obj.name, "source": cli.SOURCE, "measurements": measurements})
        else:
            documents.append(
                profiles.build_report(obj.name, cli.SOURCE, measurements, profile, class_name, args.target)
            )
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
