"""Build the collision mesh of an asset in Blender and measure how tightly it fits.

The collision mesh is a child of the asset root, so it is exported with the asset. It is flagged so that tools know
it is not a visual mesh: not rendered, shown as wire frame, custom property `gameart_collision`. It is made from the
visual meshes of the asset (LOD0 when there are levels), in the local space of the root. Its name comes from the
pattern of `collision.name`; nothing about kind, name or triangle count is built in (docs/lod-collision.md).

Building again with the same name replaces the collision mesh.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import collision
    collision.build_collision(bpy.data.objects["SM_Crate_01"], "convex_hull", "{name}_COL")

Headless: `run.py -- collision`, see run.py and add_command below.
"""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from gameart import profile as profiles
from gameart.blender import cli, lod
from gameart.blender.asset import COLLISION_PROPERTY
from gameart.blender.measure import DECIMALS, measure_object

KINDS = ("box", "convex_hull", "decimated_hull")
HULL_ATTEMPTS = 8  # A decimated hull is made again with a corrected ratio at most this often; a bound on work.
DISTANCE_MAX_SAMPLES = 200_000  # More samples than this are thinned out evenly; a bound on the time of the query.


def build_collision(obj, kind, name_pattern, max_triangles=None):
    """Create the collision mesh of the asset that obj belongs to and return what was built.

    kind: `box` (the box of the visual meshes in the axes of the root), `convex_hull` (the convex hull of all their
    vertices) or `decimated_hull` (a hull of at most max_triangles triangles).
    name_pattern: the name of the collision object with `{name}` for the name of the asset root.
    max_triangles: needed for `decimated_hull`, at least 4.

    Returns {"root", "name", "kind", "measurements"}: the `collision_*` ids of docs/measurements.md. The samples of
    `collision_max_distance` are the vertices, edge midpoints and face centres of the visual meshes.
    """
    if kind not in KINDS:
        raise ValueError(f"Setting 'collision.kind' is {kind!r}; allowed are {list(KINDS)}")
    if kind == "decimated_hull" and (isinstance(max_triangles, bool) or not isinstance(max_triangles, int)
                                     or max_triangles < 4):
        raise ValueError(
            f"Setting 'collision.max_triangles' must be a whole number of at least 4, not {max_triangles!r}"
        )
    root = lod.asset_root(obj)
    name = name_pattern.format(name=root.name)
    existing = bpy.data.objects.get(name)
    if existing is not None and not existing.get(COLLISION_PROPERTY):
        raise ValueError(f"An object named '{name}' exists already and is not a collision mesh")

    bpy.context.view_layer.update()  # transforms that were just set reach matrix_world
    visual = visual_meshes(root)
    if not visual:
        raise ValueError(f"'{root.name}' has no visual mesh")
    to_local = root.matrix_world.inverted()
    vertices, samples = _sample_points(visual, to_local)

    bm = bmesh.new()
    try:
        if kind == "box":
            _build_box(bm, vertices)
        else:
            _build_hull(bm, vertices, max_triangles if kind == "decimated_hull" else None)
        volume = bm.calc_volume()
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
    finally:
        bm.free()

    if existing is not None:
        _remove(existing)
    collision = bpy.data.objects.new(name, mesh)
    for collection in root.users_collection:
        collection.objects.link(collision)
    collision.parent = root
    collision.matrix_parent_inverse = Matrix.Identity(4)
    collision.hide_render = True
    collision.display_type = "WIRE"
    collision[COLLISION_PROPERTY] = True

    bpy.context.view_layer.update()
    measured = measure_object(collision)
    measurements = {
        "collision_triangles": measured["triangles"],
        "collision_bounds_x": measured["bounds_x"],
        "collision_bounds_y": measured["bounds_y"],
        "collision_bounds_z": measured["bounds_z"],
        "collision_max_distance": round(_max_distance(collision, samples), DECIMALS),
    }
    box_volume = float(np.prod(vertices.max(axis=0) - vertices.min(axis=0)))
    if box_volume > 0:
        measurements["collision_volume_ratio"] = round(volume / box_volume, DECIMALS)
    return {"root": root.name, "name": name, "kind": kind, "measurements": measurements}


def visual_meshes(root):
    """Mesh objects of the asset that are seen: no collision meshes, no LOD level above 0."""
    left_out = set()
    for index, level in lod.level_objects(root).items():
        if index > 0:
            left_out.update((level, *level.children_recursive))
    return [
        obj for obj in (root, *root.children_recursive)
        if obj.type == "MESH" and not obj.get(COLLISION_PROPERTY) and obj not in left_out
    ]


def _remove(obj):
    mesh = obj.data
    bpy.data.objects.remove(obj)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _sample_points(objects, to_local):
    """Return (vertices in the root's space, samples in world space) of the evaluated meshes.

    The samples are every vertex, every edge midpoint and every face centre.
    """
    depsgraph = bpy.context.evaluated_depsgraph_get()
    vertices, samples = [], []
    for obj in objects:
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
        try:
            world = np.array(obj.matrix_world)
            points = np.empty(len(mesh.vertices) * 3)
            mesh.vertices.foreach_get("co", points)
            points = points.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
            edges = np.empty(len(mesh.edges) * 2, np.int32)
            mesh.edges.foreach_get("vertices", edges)
            centres = np.empty(len(mesh.polygons) * 3)
            mesh.polygons.foreach_get("center", centres)
            centres = centres.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
        finally:
            bpy.data.meshes.remove(mesh)
        edges = edges.reshape(-1, 2)
        vertices.append(points)
        samples += [points, (points[edges[:, 0]] + points[edges[:, 1]]) / 2, centres]
    local = np.array(to_local)
    vertices = np.concatenate(vertices)
    return vertices @ local[:3, :3].T + local[:3, 3], np.concatenate(samples)


def _build_box(bm, vertices):
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    bmesh.ops.create_cube(bm, size=1.0)
    for vertex in bm.verts:
        vertex.co = low + (np.array(vertex.co) + 0.5) * (high - low)


def _build_hull(bm, vertices, max_triangles):
    """Fill bm with the convex hull of the vertices; with max_triangles, with a hull that has no more triangles."""
    _hull(bm, vertices)
    for _ in range(HULL_ATTEMPTS):
        triangles = _triangles(bm)
        if max_triangles is None or triangles <= max_triangles:
            return
        # Collapsing the hull moves its vertices; the hull of the survivors is convex again.
        _hull(bm, _collapsed_vertices(bm, max_triangles / triangles, triangles))
    if _triangles(bm) > max_triangles:
        raise ValueError(f"No hull with at most {max_triangles} triangles found; the best one has {_triangles(bm)}")


def _collapsed_vertices(bm, ratio, triangles):
    mesh = bpy.data.meshes.new("gameart_hull")
    bm.to_mesh(mesh)
    source = bpy.data.objects.new(mesh.name, mesh)
    bpy.context.scene.collection.objects.link(source)
    try:
        reduced = lod.decimated_mesh(source, "COLLAPSE", {"ratio": ratio}, triangles, {})
    finally:
        bpy.data.objects.remove(source)
        bpy.data.meshes.remove(mesh)
    try:
        return np.array([vertex.co for vertex in reduced.vertices])
    finally:
        bpy.data.meshes.remove(reduced)


def _hull(bm, points):
    bm.clear()
    for point in points:
        bm.verts.new(point)
    result = bmesh.ops.convex_hull(bm, input=bm.verts[:])
    bmesh.ops.delete(bm, geom=list({*result["geom_unused"], *result["geom_interior"]}), context="VERTS")
    if not bm.faces:
        raise ValueError("The visual meshes are flat or a line, so they have no convex hull")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])


def _triangles(bm):
    return sum(len(face.verts) - 2 for face in bm.faces)


def _max_distance(collision, samples):
    """Largest distance in metres from a sample point to the surface of the collision mesh.

    Each sample is looked up exactly in a BVH tree of the collision triangles. More than DISTANCE_MAX_SAMPLES
    samples are thinned out by taking every n-th. Only the samples are probed, so a dent that no vertex, edge
    midpoint or face centre lies in is not seen.
    """
    mesh = collision.data
    world = collision.matrix_world
    tree = BVHTree.FromPolygons(
        [world @ vertex.co for vertex in mesh.vertices], [polygon.vertices[:] for polygon in mesh.polygons]
    )
    samples = samples[:: math.ceil(len(samples) / DISTANCE_MAX_SAMPLES)]
    unit = bpy.context.scene.unit_settings
    unit_scale = unit.scale_length if unit.system != "NONE" else 1.0
    nearest = (tree.find_nearest(Vector(sample)) for sample in samples)
    return max(distance for _, _, _, distance in nearest) * unit_scale


def add_command(commands):
    """Register `collision`: build the collision mesh of each asset and report how tight it is.

    One --object gives one JSON object; several --object or --all-meshes give a JSON array.
    """
    parser = commands.add_parser("collision", help="Build the collision mesh of an asset and measure its fit")
    cli.add_object_arguments(parser)
    parser.add_argument("--kind", choices=KINDS, help="Kind of collision mesh; default: collision.kind")
    parser.add_argument(
        "--max-triangles", type=int, help="Triangle limit of decimated_hull; default: collision.max_triangles"
    )
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
    cli.add_save_argument(parser)
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _run_command(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        root = lod.asset_root(obj)
        class_name, settings = (
            (args.asset_class, {}) if profile is None
            else profiles.resolve_settings(profile, root.name, args.asset_class, args.target)
        )
        settings = cli.apply_setting_arguments(settings, args)
        kind = cli.option(args.kind, settings, "collision", "kind")
        name_pattern = profiles.require_setting(settings, "collision", "name")
        max_triangles = (
            cli.option(args.max_triangles, settings, "collision", "max_triangles") if kind == "decimated_hull" else None
        )
        built = build_collision(obj, kind, name_pattern, max_triangles)
        if profile is None:
            document = {"asset": built["root"], "source": cli.SOURCE, "measurements": built["measurements"]}
        else:
            document = profiles.build_report(
                built["root"], cli.SOURCE, built["measurements"], profile, class_name, args.target
            )
        documents.append({**document, "collision": built["name"], "kind": kind})
    cli.save_if_asked(args)
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
