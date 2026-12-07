"""Measure a mesh object inside Blender.

Every value is a measurement. Nothing here decides whether a number is acceptable; that is the job of the art
profile (see docs/profiles.md). The tolerances below are measuring precision, not asset rules.

The object is measured as it would be exported: with its modifiers evaluated, in world space, in metres (scene
unit scale applied). The scene is not changed; temporary meshes are freed again. When the object has child meshes
they are measured together with it. The ids and their meaning are listed in docs/measurements.md.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import measure
    measure.measure_object(bpy.data.objects["X"])

Headless: `run.py -- measure`, see run.py and add_command below.
"""
import math
from collections import Counter
from typing import NamedTuple

import bpy
import numpy as np

from gameart import profile as profiles
from gameart.blender import cli

DECIMALS = 6  # Floats are rounded to this many decimals; the noise below it is float32 storage.
TRANSFORM_TOLERANCE = 1e-5  # Scale and rotation count as applied when they differ from identity by less.
ZERO_AREA = 1e-10  # Faces with a smaller world area in square metres count as zero area.
UV_ZERO_AREA = 1e-9  # Faces with a smaller UV area in square UV units count as zero area.
UV_BOUNDS_TOLERANCE = 1e-6  # UV coordinates may exceed 0..1 by this much before they count as outside.
UV_RESOLUTION = 1024  # Edge length of the UV sample grid used for overlap and coverage.
# The samples are not cell centres: a centre can lie exactly on a UV edge shared by two neighbouring faces
# (an axis-aligned edge, a diagonal) and the pair would be counted as overlapping.
UV_SAMPLE_OFFSET = (0.5123, 0.5471)
UV_MAX_SAMPLES = 16_000_000  # Upper bound of samples tested per pass; about three seconds of work.
RASTER_CHUNK = 1 << 20  # Upper bound of samples tested at once; keeps the memory use flat.


class _UvLayout(NamedTuple):
    triangles: np.ndarray  # (T, 3, 2) UV corners of every triangle
    triangle_face: np.ndarray  # (T,) face of every triangle
    face_area: np.ndarray  # (F,) UV area of every face
    out_of_bounds_faces: int
    zero_area_faces: int


class _Part(NamedTuple):
    """Measurements of one evaluated mesh object that can be combined with those of other objects."""

    counts: dict
    custom_normals: bool
    bounds_min: np.ndarray
    bounds_max: np.ndarray
    world_area: np.ndarray  # (F,) in square metres
    materials: list  # Material or None for every slot that is used by a face
    empty_material_slots: int
    uv_layers: int
    uv: _UvLayout | None


def measure_object(
    obj, texture_size=None, *, uv_resolution=UV_RESOLUTION, uv_max_samples=UV_MAX_SAMPLES, exclude=frozenset()
):
    """Return the measurements of an object and its child meshes as a dict of scalars and flat lists.

    texture_size: side of the texture in pixels, used for the texel density. When it is None the largest image
    used by an image texture node of the used materials is taken (the square root of width times height).
    Without either, the texel density ids are left out.

    uv_resolution: edge length of the UV sample grid. Overlaps and gaps smaller than one cell are not seen.

    uv_max_samples: when the UV triangles are so large or so stacked that testing the grid would take more
    samples than this, the grid is made coarser; uv_raster_resolution reports the edge length actually used.

    exclude: objects that are left out together with their children, such as parts that are not exported.

    The UV ids are left out when one of the measured meshes has no UV layer.
    """
    left_out = {part for excluded in exclude for part in (excluded, *excluded.children_recursive)}
    descendants = [child for child in obj.children_recursive if child.type == "MESH" and child not in left_out]
    mesh_objects = ([obj] if obj.type == "MESH" else []) + descendants
    if not mesh_objects:
        raise ValueError(f"Object '{obj.name}' has no mesh geometry")

    unit = bpy.context.scene.unit_settings
    unit_scale = unit.scale_length if unit.system != "NONE" else 1.0
    depsgraph = bpy.context.evaluated_depsgraph_get()
    parts = [_measure_part(mesh_object, depsgraph, unit_scale) for mesh_object in mesh_objects]

    counts = Counter()
    for part in parts:
        counts.update(part.counts)
    bounds_min = np.min([part.bounds_min for part in parts], axis=0)
    bounds_max = np.max([part.bounds_max for part in parts], axis=0)
    size = bounds_max - bounds_min
    origin = np.array(obj.matrix_world.translation) * unit_scale
    center = (bounds_min + bounds_max) / 2
    materials = list(dict.fromkeys(material for part in parts for material in part.materials))
    transforms = [_transform(transformed) for transformed in [obj, *descendants]]

    measurements = {
        "name": obj.name,
        "triangles": counts["triangles"],
        "vertices": counts["vertices"],
        "faces": counts["faces"],
        "quads": counts["quads"],
        "ngons": counts["ngons"],
        "triangle_faces": counts["triangle_faces"],
        "non_manifold_edges": counts["non_manifold_edges"],
        "boundary_edges": counts["boundary_edges"],
        "loose_vertices": counts["loose_vertices"],
        "loose_edges": counts["loose_edges"],
        "zero_area_faces": counts["zero_area_faces"],
        "inconsistent_normals": counts["inconsistent_normals"],
        "poles_over_5": counts["poles_over_5"],
        "poles_3": counts["poles_3"],
        "scale_applied": all(applied for applied, _ in transforms),
        "rotation_applied": all(applied for _, applied in transforms),
        "scale_x": obj.scale.x,
        "scale_y": obj.scale.y,
        "scale_z": obj.scale.z,
        "bounds_x": size[0],
        "bounds_y": size[1],
        "bounds_z": size[2],
        "bounds_max": size.max(),
        "pivot_to_lowest_point": bounds_min[2] - origin[2],
        "pivot_to_center_xy": math.hypot(center[0] - origin[0], center[1] - origin[1]),
        "materials": len(materials),
        "material_names": [material.name for material in materials if material is not None],
        "empty_material_slots": sum(part.empty_material_slots for part in parts),
        "modifiers": counts["modifiers"],
        "uv_layers": min(part.uv_layers for part in parts),
        "custom_normals": any(part.custom_normals for part in parts),
        "sharp_edges": counts["sharp_edges"],
        "uv_seams": counts["uv_seams"],
    }

    if all(part.uv is not None for part in parts):
        measurements.update(_measure_uv(parts, texture_size, materials, uv_resolution, uv_max_samples))
    return {key: _plain(value) for key, value in measurements.items()}


def _plain(value):
    """Convert numpy scalars to Python ones and round floats, so the value is JSON-ready."""
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        return round(value, DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0
    return value


def _transform(obj):
    """Return (scale applied, rotation applied) of the object's own transform; parents are not considered."""
    scale = np.array(obj.scale)
    basis = np.array(obj.matrix_basis.to_3x3())
    # Dividing each column by its length and by the sign of the scale leaves the pure rotation.
    rotation = basis / np.linalg.norm(basis, axis=0) * np.sign(scale)
    return (
        bool(np.allclose(scale, 1.0, rtol=0.0, atol=TRANSFORM_TOLERANCE)),
        bool(np.allclose(rotation, np.eye(3), rtol=0.0, atol=TRANSFORM_TOLERANCE)),
    )


def _measure_part(obj, depsgraph, unit_scale):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        return _measure_mesh(obj, mesh, unit_scale)
    finally:
        evaluated.to_mesh_clear()


def _read(collection, attribute, dtype, width=1):
    values = np.empty(len(collection) * width, dtype)
    collection.foreach_get(attribute, values)
    return values.reshape(-1, width) if width > 1 else values


def _measure_mesh(obj, mesh, unit_scale):
    if not mesh.vertices:
        raise ValueError(f"Mesh object '{obj.name}' has no vertices")
    mesh.calc_loop_triangles()

    local = _read(mesh.vertices, "co", np.float64, 3)
    matrix = np.array(obj.matrix_world)
    points = (local @ matrix[:3, :3].T + matrix[:3, 3]) * unit_scale
    edges = _read(mesh.edges, "vertices", np.int32, 2)
    face_size = _read(mesh.polygons, "loop_total", np.int32)
    corner_vert = _read(mesh.loops, "vertex_index", np.int32)
    corner_edge = _read(mesh.loops, "edge_index", np.int32)
    triangle_corners = _read(mesh.loop_triangles, "loops", np.int32, 3)
    triangle_face = _read(mesh.loop_triangles, "polygon_index", np.int32)
    face_count = len(face_size)
    face_of_corner = np.repeat(np.arange(face_count), face_size)

    world = points[corner_vert[triangle_corners]]
    world_area = np.bincount(
        triangle_face, 0.5 * np.linalg.norm(np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0]), axis=1),
        minlength=face_count,
    )
    stored = local[corner_vert[triangle_corners]]
    face_volume = np.bincount(
        triangle_face, np.einsum("ij,ij->i", stored[:, 0], np.cross(stored[:, 1], stored[:, 2])) / 6.0,
        minlength=face_count,
    )

    edge_faces = np.bincount(corner_edge, minlength=len(edges))
    valence = np.bincount(edges.ravel(), minlength=len(points))
    on_open_edge = np.zeros(len(points), bool)
    on_open_edge[edges[edge_faces != 2].ravel()] = True

    slots = obj.material_slots
    used_slots = np.unique(np.clip(_read(mesh.polygons, "material_index", np.int32), 0, max(len(slots) - 1, 0)))
    layer = mesh.uv_layers.active

    counts = {
        "triangles": int((face_size - 2).sum()),
        "vertices": len(points),
        "faces": face_count,
        "quads": int((face_size == 4).sum()),
        "ngons": int((face_size > 4).sum()),
        "triangle_faces": int((face_size == 3).sum()),
        "non_manifold_edges": int((edge_faces != 2).sum()),
        "boundary_edges": int((edge_faces == 1).sum()),
        "loose_vertices": int((valence == 0).sum()),
        "loose_edges": int((edge_faces == 0).sum()),
        "zero_area_faces": int((world_area < ZERO_AREA).sum()),
        "inconsistent_normals": _count_inconsistent_faces(
            face_size, corner_vert, corner_edge, edge_faces, face_volume
        ),
        "poles_over_5": int((valence > 5).sum()),  # the id names the valence
        "poles_3": int(((valence == 3) & ~on_open_edge).sum()),
        "modifiers": len(obj.modifiers),
        "sharp_edges": int(_read(mesh.edges, "use_edge_sharp", bool).sum()),
        "uv_seams": int(_read(mesh.edges, "use_seam", bool).sum()),
    }
    return _Part(
        counts=counts,
        custom_normals=mesh.has_custom_normals,
        bounds_min=points.min(axis=0),
        bounds_max=points.max(axis=0),
        world_area=world_area,
        materials=[slots[index].material for index in used_slots] if len(slots) else [],
        empty_material_slots=sum(slot.material is None for slot in slots),
        uv_layers=len(mesh.uv_layers),
        uv=None if layer is None else _uv_layout(layer, face_of_corner, triangle_corners, triangle_face, face_count),
    )


def _count_inconsistent_faces(face_size, corner_vert, corner_edge, edge_faces, face_volume):
    """Count faces whose winding disagrees with the consistent orientation of their surface.

    Two faces that share an edge are wound consistently when they run along it in opposite directions. Starting
    from any face, the orientation is propagated over all edges that belong to exactly two faces; each face gets
    the side +1 (wound like the start face) or -1 (wound against it), and every connected surface is judged on
    its own. The reference orientation of a closed surface is the outward one, found from the sign of its
    enclosed volume, so a fully inverted closed surface reports all of its faces. The reference orientation of an
    open surface is the one most faces have. Faces on the other side are inconsistent.

    Edges shared by more than two faces do not connect surfaces. Surfaces that cannot be oriented, such as a
    Moebius strip, are judged by the orientation the propagation found first.
    """
    face_count = len(face_size)
    face_of_corner = np.repeat(np.arange(face_count), face_size)
    by_edge = np.argsort(corner_edge, kind="stable")
    shared = np.flatnonzero(edge_faces == 2)
    first = (np.cumsum(edge_faces) - edge_faces)[shared]
    corner_a, corner_b = by_edge[first], by_edge[first + 1]
    face_a, face_b = face_of_corner[corner_a], face_of_corner[corner_b]
    # Both corners of a shared edge run along the same vertex pair, so equal start vertices mean equal directions.
    against = corner_vert[corner_a] == corner_vert[corner_b]
    distinct = face_a != face_b

    neighbours = [[] for _ in range(face_count)]
    for a, b, flip in zip(face_a[distinct].tolist(), face_b[distinct].tolist(), against[distinct].tolist()):
        neighbours[a].append((b, flip))
        neighbours[b].append((a, flip))
    open_face = np.zeros(face_count, bool)
    open_face[face_of_corner[edge_faces[corner_edge] != 2]] = True

    side = [0] * face_count
    inconsistent = 0
    for seed in range(face_count):
        if side[seed]:
            continue
        side[seed] = 1
        surface = [seed]
        for face in surface:  # the list grows while it is walked: breadth-first search
            for other, flip in neighbours[face]:
                if not side[other]:
                    side[other] = -side[face] if flip else side[face]
                    surface.append(other)
        sides = np.array([side[face] for face in surface])
        closed = not open_face[surface].any()
        balance = (face_volume[surface] * sides).sum() if closed else sides.sum()
        inconsistent += int((sides != (1 if balance >= 0 else -1)).sum())
    return inconsistent


def _uv_layout(layer, face_of_corner, triangle_corners, triangle_face, face_count):
    corners = _read(layer.uv, "vector", np.float32, 2).astype(np.float64)
    triangles = corners[triangle_corners]
    face_area = np.bincount(triangle_face, _triangle_area(triangles), minlength=face_count)
    outside = ((corners < -UV_BOUNDS_TOLERANCE) | (corners > 1.0 + UV_BOUNDS_TOLERANCE)).any(axis=1)
    return _UvLayout(
        triangles=triangles,
        triangle_face=triangle_face,
        face_area=face_area,
        out_of_bounds_faces=int((np.bincount(face_of_corner[outside], minlength=face_count) > 0).sum()),
        zero_area_faces=int((face_area < UV_ZERO_AREA).sum()),
    )


def _cross(a, b):
    return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]


def _triangle_area(triangles):
    return 0.5 * np.abs(_cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]))


def _measure_uv(parts, texture_size, materials, resolution, max_samples):
    face_offsets = np.cumsum([0] + [len(part.world_area) for part in parts])
    triangles = np.concatenate([part.uv.triangles for part in parts])
    triangle_face = np.concatenate([part.uv.triangle_face + offset for part, offset in zip(parts, face_offsets)])
    uv_area = np.concatenate([part.uv.face_area for part in parts])
    world_area = np.concatenate([part.world_area for part in parts])
    coverage, overlapping_faces, resolution = _rasterise(
        triangles, triangle_face, len(uv_area), resolution, max_samples
    )

    measurements = {
        "uv_out_of_bounds_faces": sum(part.uv.out_of_bounds_faces for part in parts),
        "uv_overlapping_faces": overlapping_faces,
        "uv_coverage": coverage,
        "uv_raster_resolution": resolution,
        "uv_zero_area_faces": sum(part.uv.zero_area_faces for part in parts),
    }
    measurable = world_area >= ZERO_AREA
    if not measurable.any():
        return measurements

    density = np.sqrt(uv_area[measurable] / world_area[measurable])
    weights = world_area[measurable]
    uv_density = {
        "min": density.min(),
        "max": density.max(),
        "mean": np.average(density, weights=weights),
    }
    measurements.update({f"uv_density_{name}": value for name, value in uv_density.items()})
    if texture_size is None:
        texture_size = _largest_image_size(materials)
    if texture_size is not None:
        measurements["texture_size_used"] = texture_size
        measurements.update({f"texel_density_{name}": value * texture_size for name, value in uv_density.items()})
    return measurements


def _largest_image_size(materials):
    """Side of the largest image in the materials' image texture nodes; None when there is no image."""
    sizes = [
        math.sqrt(node.image.size[0] * node.image.size[1])
        for material in materials
        if material is not None and material.node_tree is not None
        for node in material.node_tree.nodes
        if node.type == "TEX_IMAGE" and node.image is not None and node.image.size[0] * node.image.size[1] > 0
    ]
    return max(sizes, default=None)


def _rasterise(triangles, triangle_face, face_count, resolution, max_samples):
    """Return (UV coverage, number of faces that overlap another face, grid resolution used).

    Every sample of a resolution x resolution grid over 0..1 is tested against the UV triangles whose bounding box
    contains it. The coverage is the fraction of samples inside at least one triangle. A face overlaps another face
    when one of its samples is also inside a triangle of a different face. Triangles of one face never overlap each
    other, and faces that only touch along an edge do not overlap. Triangles without area are ignored.

    The work grows with the area the triangles' bounding boxes cover, so heavily stacked UVs would take very long.
    When the tests at the requested resolution would exceed max_samples, the resolution is lowered to fit.
    """
    wide = _triangle_area(triangles) >= UV_ZERO_AREA
    triangles, triangle_face = triangles[wide], triangle_face[wide]
    box = np.clip(triangles.max(axis=1), 0.0, 1.0) - np.clip(triangles.min(axis=1), 0.0, 1.0)
    box_area = (box[:, 0] * box[:, 1]).sum()
    if box_area * resolution**2 > max_samples:
        resolution = max(int(math.sqrt(max_samples / box_area)), 1)
    lowest = np.full(resolution * resolution, np.iinfo(np.int32).max, np.int32)
    highest = np.full(resolution * resolution, -1, np.int32)
    for samples, hit in _sample_hits(triangles, resolution):
        np.minimum.at(lowest, samples, triangle_face[hit])
        np.maximum.at(highest, samples, triangle_face[hit])
    shared = lowest != highest  # more than one face; samples without a face have highest == -1
    shared &= highest >= 0

    overlapping = np.zeros(face_count, bool)
    for samples, hit in _sample_hits(triangles, resolution):
        overlapping[triangle_face[hit][shared[samples]]] = True
    return float((highest >= 0).mean()), int(overlapping.sum()), resolution


def _sample_hits(triangles, resolution):
    """Yield (sample index, triangle index) of every grid sample inside a triangle, in chunks of bounded size."""
    offset = np.array(UV_SAMPLE_OFFSET)
    first = np.clip(np.ceil(triangles.min(axis=1) * resolution - offset), 0, resolution - 1).astype(np.int64)
    last = np.clip(np.floor(triangles.max(axis=1) * resolution - offset), 0, resolution - 1).astype(np.int64)
    size = np.maximum(last - first + 1, 0)
    count = size[:, 0] * size[:, 1]
    cumulative = np.cumsum(count)

    start = 0
    while start < len(count):
        done = cumulative[start - 1] if start else 0
        stop = max(int(np.searchsorted(cumulative, done + RASTER_CHUNK, side="right")), start + 1)
        chunk_count = count[start:stop]
        triangle = np.repeat(np.arange(start, stop), chunk_count)
        index = np.arange(len(triangle)) - np.repeat(cumulative[start:stop] - chunk_count - done, chunk_count)
        column = first[triangle, 0] + index % size[triangle, 0]
        row = first[triangle, 1] + index // size[triangle, 0]
        point = (np.stack([column, row], axis=1) + offset) / resolution
        a, b, c = triangles[triangle, 0], triangles[triangle, 1], triangles[triangle, 2]
        orientation = np.sign(_cross(b - a, c - a))
        inside = (
            (_cross(b - a, point - a) * orientation >= 0)
            & (_cross(c - b, point - b) * orientation >= 0)
            & (_cross(a - c, point - c) * orientation >= 0)
        )
        yield (row * resolution + column)[inside], triangle[inside]
        start = stop


def add_command(commands):
    """Register `measure`: measurement documents, or reports when a profile is given.

    One --object gives one JSON object; several --object or --all-meshes give a JSON array.
    """
    parser = commands.add_parser("measure", help="Measure objects, optionally judge them against a profile")
    cli.add_object_arguments(parser)
    cli.add_profile_arguments(parser)
    parser.add_argument("--texture-size", type=float, help="Texture side in pixels for the texel density")
    parser.add_argument("--output", help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _run_command(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        measurements = measure_object(obj, args.texture_size)
        if profile is None:
            documents.append({"asset": obj.name, "source": cli.SOURCE, "measurements": measurements})
        else:
            documents.append(
                profiles.build_report(obj.name, cli.SOURCE, measurements, profile, args.asset_class, args.target)
            )
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
