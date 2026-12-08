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
from gameart.blender.asset import LEVEL_PROPERTY, asset_root, unseen_parts
from gameart.blender.shells import measure_shells

DECIMALS = 6  # Floats are rounded to this many decimals; the noise below it is float32 storage.
TRANSFORM_TOLERANCE = 1e-5  # Scale and rotation count as applied when they differ from identity by less.
ZERO_AREA = 1e-10  # Faces with a smaller world area in square metres count as zero area.
UV_ZERO_AREA = 1e-9  # Faces with a smaller UV area in square UV units count as zero area.
UV_BOUNDS_TOLERANCE = 1e-6  # UV coordinates may exceed 0..1 by this much before they count as outside.
UV_JOIN_TOLERANCE = 1e-5  # Two UV coordinates closer than this on both axes are the same point of an island.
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
    valence_max: int  # most edges at one vertex
    triangle_face_min_angle: float | None  # degrees; None without a triangle face
    custom_normals: bool
    bounds_min: np.ndarray
    bounds_max: np.ndarray
    world_area: np.ndarray  # (F,) in square metres
    materials: list  # Material or None for every slot that is used by a face
    empty_material_slots: int
    uv_layers: int
    uv: _UvLayout | None
    island_of_face: np.ndarray | None  # (F,) island of every face in the active UV layer
    islands: int
    lightmap_uv: _UvLayout | None  # layout of the UV layer named by lightmap_layer
    points: np.ndarray  # (V, 3) world positions
    triangles: np.ndarray  # (T, 3) vertex of every triangle corner


def measure_object(
    obj,
    texture_size=None,
    *,
    uv_resolution=UV_RESOLUTION,
    uv_max_samples=UV_MAX_SAMPLES,
    lightmap_layer=None,
    exclude=frozenset(),
    as_asset=False,
    shells=False,
):
    """Return the measurements of an object and its child meshes as a dict of scalars and flat lists.

    texture_size: side of the texture in pixels, used for the texel density. When it is None the largest image
    used by an image texture node of the used materials is taken (the square root of width times height).
    Without either, the texel density ids are left out.

    uv_resolution: edge length of the UV sample grid. Overlaps and gaps smaller than one cell are not seen.

    uv_max_samples: when the UV triangles are so large or so stacked that testing the grid would take more
    samples than this, the grid is made coarser; uv_raster_resolution reports the edge length actually used.

    exclude: objects that are left out together with their children, such as parts that are not exported.

    lightmap_layer: name of a second UV layer whose overlaps and out-of-bounds faces are measured as well. Its ids
    are left out unless every measured mesh has a layer of that name.

    as_asset: measure what the asset looks like and name it by its root (docs/lod-collision.md). The LOD levels
    above 0 and the collision objects below the object are left out, so the triangles are those of level 0, and an
    object that is a LOD level reports the name of its root as `name` and its index as `lod_level`. Without it the
    object and everything below it is measured, as a file that holds the whole asset would be.

    shells: also count the shells and where surfaces cut each other (`shells`, `shell_intersections`,
    `self_intersections`, see shells.py). It tests every triangle against its surroundings, so it is asked for.

    The UV ids are left out when one of the measured meshes has no UV layer.
    """
    name, level = obj.name, {}
    if as_asset:
        exclude = [*exclude, *unseen_parts(obj)]
        if obj is not asset_root(obj):
            name, level = asset_root(obj).name, {"lod_level": obj[LEVEL_PROPERTY]}
    left_out = {part for excluded in exclude for part in (excluded, *excluded.children_recursive)}
    descendants = [child for child in obj.children_recursive if child.type == "MESH" and child not in left_out]
    mesh_objects = ([obj] if obj.type == "MESH" else []) + descendants
    if not mesh_objects:
        raise ValueError(f"Object '{obj.name}' has no mesh geometry")

    unit_scale = scene_unit_scale()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    parts = [_measure_part(mesh_object, depsgraph, unit_scale, lightmap_layer) for mesh_object in mesh_objects]

    counts = Counter()
    for part in parts:
        counts.update(part.counts)
    bounds_min = np.min([part.bounds_min for part in parts], axis=0)
    bounds_max = np.max([part.bounds_max for part in parts], axis=0)
    size = bounds_max - bounds_min
    origin = np.array(obj.matrix_world.translation) * unit_scale
    center = (bounds_min + bounds_max) / 2
    materials = list(dict.fromkeys(material for part in parts for material in part.materials))
    transforms = [transform_applied(transformed) for transformed in [obj, *descendants]]

    measurements = {
        "name": name,
        **level,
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
        "vertex_valence_max": max(part.valence_max for part in parts),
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

    triangle_face_angles = [
        part.triangle_face_min_angle for part in parts if part.triangle_face_min_angle is not None
    ]
    if triangle_face_angles:
        measurements["triangle_face_min_angle_degrees"] = min(triangle_face_angles)
    if shells:
        offsets = np.cumsum([0, *(len(part.points) for part in parts[:-1])])
        measurements.update(measure_shells(
            np.concatenate([part.points for part in parts]),
            np.concatenate([part.triangles + offset for part, offset in zip(parts, offsets)]),
        ))
    if all(part.uv is not None for part in parts):
        measurements.update(_measure_uv(parts, texture_size, materials, uv_resolution, uv_max_samples))
    return {key: _plain(value) for key, value in measurements.items()}


def scene_unit_scale():
    """Metres per Blender unit: the scene's unit scale, or 1 when the unit system is None."""
    unit = bpy.context.scene.unit_settings
    return unit.scale_length if unit.system != "NONE" else 1.0


def _plain(value):
    """Convert numpy scalars to Python ones and round floats, so the value is JSON-ready."""
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        return round(value, DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0
    return value


def transform_applied(obj):
    """Return (scale applied, rotation applied) of the object's own transform; parents are not considered."""
    scale = np.array(obj.scale)
    basis = np.array(obj.matrix_basis.to_3x3())
    # Dividing each column by its length and by the sign of the scale leaves the pure rotation.
    rotation = basis / np.linalg.norm(basis, axis=0) * np.sign(scale)
    return (
        bool(np.allclose(scale, 1.0, rtol=0.0, atol=TRANSFORM_TOLERANCE)),
        bool(np.allclose(rotation, np.eye(3), rtol=0.0, atol=TRANSFORM_TOLERANCE)),
    )


def _measure_part(obj, depsgraph, unit_scale, lightmap_layer):
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        return _measure_mesh(obj, mesh, unit_scale, lightmap_layer)
    finally:
        evaluated.to_mesh_clear()


def _read(collection, attribute, dtype, width=1):
    values = np.empty(len(collection) * width, dtype)
    collection.foreach_get(attribute, values)
    return values.reshape(-1, width) if width > 1 else values


def _measure_mesh(obj, mesh, unit_scale, lightmap_layer):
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
    valence, on_open_edge = vertex_valence(edges, edge_faces, len(points))

    slots = obj.material_slots
    used_slots = np.unique(np.clip(_read(mesh.polygons, "material_index", np.int32), 0, max(len(slots) - 1, 0)))
    layer = mesh.uv_layers.active
    lightmap = None if lightmap_layer is None else mesh.uv_layers.get(lightmap_layer)
    uv = None if layer is None else _read(layer.uv, "vector", np.float32, 2).astype(np.float64)
    island_of_face, islands = (None, 0) if uv is None else _island_labels(face_size, corner_vert, corner_edge, uv)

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
        valence_max=int(valence.max()),
        triangle_face_min_angle=_triangle_face_min_angle(points, face_size, corner_vert),
        custom_normals=mesh.has_custom_normals,
        bounds_min=points.min(axis=0),
        bounds_max=points.max(axis=0),
        world_area=world_area,
        materials=[slots[index].material for index in used_slots] if len(slots) else [],
        empty_material_slots=sum(slot.material is None for slot in slots),
        uv_layers=len(mesh.uv_layers),
        uv=None if uv is None else _uv_layout(uv, face_of_corner, triangle_corners, triangle_face, face_count),
        island_of_face=island_of_face,
        islands=islands,
        lightmap_uv=None if lightmap is None else _uv_layout(
            _read(lightmap.uv, "vector", np.float32, 2).astype(np.float64),
            face_of_corner, triangle_corners, triangle_face, face_count,
        ),
        points=points,
        triangles=corner_vert[triangle_corners],
    )


def _triangle_face_min_angle(points, face_size, corner_vert):
    """Smallest corner angle, in degrees, of the faces that are triangles; None without such a face.

    Quads are left out on purpose: a long quad of a bevel is no defect, a sliver triangle of a fan cap is one.
    """
    first_corner = np.cumsum(face_size) - face_size
    starts = first_corner[face_size == 3]
    if not len(starts):
        return None
    corners = points[corner_vert[starts[:, None] + np.arange(3)]]
    smallest = np.inf
    for index in range(3):
        to_next = corners[:, (index + 1) % 3] - corners[:, index]
        to_previous = corners[:, (index + 2) % 3] - corners[:, index]
        lengths = np.linalg.norm(to_next, axis=1) * np.linalg.norm(to_previous, axis=1)
        valid = lengths > 0
        if valid.any():
            cosine = np.einsum("ij,ij->i", to_next[valid], to_previous[valid]) / lengths[valid]
            smallest = min(smallest, float(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0))).min()))
        if not valid.all():
            smallest = 0.0
    return smallest


def vertex_valence(edges, edge_faces, vertex_count):
    """Return (edges of every vertex, whether the vertex lies on an edge that does not belong to exactly two faces).

    edges: (E, 2) vertex indices; edge_faces: (E,) number of faces of every edge. The pole ids of
    docs/measurements.md count vertices by this valence; `poles_3` ignores vertices on open edges.
    """
    valence = np.bincount(edges.ravel(), minlength=vertex_count)
    on_open_edge = np.zeros(vertex_count, bool)
    on_open_edge[edges[edge_faces != 2].ravel()] = True
    return valence, on_open_edge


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


def _uv_layout(corners, face_of_corner, triangle_corners, triangle_face, face_count):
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


def uv_island_labels(mesh, layer):
    """Return (island of every face, number of islands) of a UV layer; see _island_labels."""
    return _island_labels(
        _read(mesh.polygons, "loop_total", np.int32),
        _read(mesh.loops, "vertex_index", np.int32),
        _read(mesh.loops, "edge_index", np.int32),
        _read(layer.uv, "vector", np.float32, 2),
    )


def _island_labels(face_size, corner_vert, corner_edge, corners):
    """Return (island of every face, number of islands) of a UV layout.

    An island is a set of faces connected through edges along which both faces have the same UV coordinates at
    both ends of the edge. Faces that only touch at a corner, or lie side by side without sharing coordinates,
    belong to different islands. Edges with more than two faces connect the faces next to each other in the
    order the mesh stores them.
    """
    face_count = len(face_size)
    face_start = np.cumsum(face_size) - face_size
    face_of_corner = np.repeat(np.arange(face_count), face_size)
    following = np.arange(len(corner_vert)) + 1
    following[face_start + face_size - 1] = face_start

    # A corner runs along its edge from its own vertex to the vertex of the following corner.
    by_edge = np.argsort(corner_edge, kind="stable")
    first, second = by_edge[:-1], by_edge[1:]
    shared = corner_edge[first] == corner_edge[second]
    first, second = first[shared], second[shared]
    same_direction = corner_vert[first] == corner_vert[second]
    start_of_second = np.where(same_direction, second, following[second])  # corner that sits on the first's start
    end_of_second = np.where(same_direction, following[second], second)
    joined = (
        (np.abs(corners[first] - corners[start_of_second]).max(axis=1) <= UV_JOIN_TOLERANCE)
        & (np.abs(corners[following[first]] - corners[end_of_second]).max(axis=1) <= UV_JOIN_TOLERANCE)
    )
    face_a, face_b = face_of_corner[first[joined]], face_of_corner[second[joined]]

    label = np.arange(face_count)
    while True:  # every face takes the smallest label of its neighbours until nothing changes
        smaller = label.copy()
        np.minimum.at(smaller, face_a, label[face_b])
        np.minimum.at(smaller, face_b, label[face_a])
        smaller = smaller[smaller]  # also follow the label's own label, which shortens the chains
        if (smaller == label).all():
            break
        label = smaller
    _, island = np.unique(label, return_inverse=True)
    return island, int(island.max()) + 1 if face_count else 0


def _cross(a, b):
    return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]


def _triangle_area(triangles):
    return 0.5 * np.abs(_cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]))


def _measure_uv(parts, texture_size, materials, resolution, max_samples):
    face_offsets = np.cumsum([0] + [len(part.world_area) for part in parts])
    triangles, triangle_face = _stack_triangles([part.uv for part in parts], face_offsets)
    uv_area = np.concatenate([part.uv.face_area for part in parts])
    world_area = np.concatenate([part.world_area for part in parts])
    coverage, overlapping_faces, resolution = _rasterise(
        triangles, triangle_face, len(uv_area), resolution, max_samples
    )
    island_offsets = np.cumsum([0] + [part.islands for part in parts])
    triangle_island = np.concatenate(
        [part.island_of_face[part.uv.triangle_face] + offset for part, offset in zip(parts, island_offsets)]
    )

    measurements = {
        "uv_out_of_bounds_faces": sum(part.uv.out_of_bounds_faces for part in parts),
        "uv_overlapping_faces": overlapping_faces,
        "uv_coverage": coverage,
        "uv_raster_resolution": resolution,
        "uv_zero_area_faces": sum(part.uv.zero_area_faces for part in parts),
        "uv_islands": island_offsets[-1],
    }
    if all(part.lightmap_uv is not None for part in parts):
        lightmap_triangles, lightmap_face = _stack_triangles([part.lightmap_uv for part in parts], face_offsets)
        measurements["lightmap_uv_overlapping_faces"] = _rasterise(
            lightmap_triangles, lightmap_face, len(uv_area), resolution, max_samples
        )[1]
        measurements["lightmap_uv_out_of_bounds_faces"] = sum(part.lightmap_uv.out_of_bounds_faces for part in parts)
    if texture_size is None:
        texture_size = _largest_image_size(materials)
    if texture_size is not None:
        gap = _island_gap(triangles, triangle_island, texture_size, max_samples)
        if gap is not None:
            measurements["uv_island_min_gap_pixels"] = gap
        measurements["uv_island_min_width_pixels"] = _island_min_width(triangles, triangle_island) * texture_size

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
    lowest, highest = _extreme_ids(triangles, triangle_face, resolution)
    shared = lowest != highest  # more than one face; samples without a face have highest == -1
    shared &= highest >= 0

    overlapping = np.zeros(face_count, bool)
    for samples, hit in _sample_hits(triangles, resolution):
        overlapping[triangle_face[hit][shared[samples]]] = True
    return float((highest >= 0).mean()), int(overlapping.sum()), resolution


def _stack_triangles(layouts, face_offsets):
    """Join the triangles of several meshes; the faces of the later meshes are numbered after the earlier ones."""
    triangles = np.concatenate([layout.triangles for layout in layouts])
    triangle_face = np.concatenate([layout.triangle_face + offset for layout, offset in zip(layouts, face_offsets)])
    return triangles, triangle_face


def _extreme_ids(triangles, triangle_id, resolution):
    """Return the lowest and the highest id of the triangles over every sample of the grid.

    Both are -1 (highest) and the largest int32 (lowest) for samples outside every triangle; a sample is shared
    when the two differ.
    """
    lowest = np.full(resolution * resolution, np.iinfo(np.int32).max, np.int32)
    highest = np.full(resolution * resolution, -1, np.int32)
    for samples, hit in _sample_hits(triangles, resolution):
        np.minimum.at(lowest, samples, triangle_id[hit])
        np.maximum.at(highest, samples, triangle_id[hit])
    return lowest, highest


def _island_min_width(triangles, triangle_island):
    """Return the smallest side, in UV units, of the axis-aligned bounding boxes of the islands."""
    corners = triangles.reshape(-1, 2)
    island = np.repeat(triangle_island, 3)
    lowest = np.full((triangle_island.max() + 1, 2), np.inf)
    highest = np.full_like(lowest, -np.inf)
    np.minimum.at(lowest, island, corners)
    np.maximum.at(highest, island, corners)
    return (highest - lowest).min()


def _island_gap(triangles, triangle_island, texture_size, max_samples):
    """Return the smallest gap in pixels between two islands and between an island and the 0..1 border.

    The islands are rasterised on a grid of one cell per texture pixel (coarser when the triangles would take more
    than max_samples samples; the gap is then converted to pixels and only as exact as one cell). A cell belongs to
    an island when its sample lies inside one of its triangles. The gap is the number of empty cells between the
    closest cells of two islands, the exact Euclidean distance of the cell centres minus one, so islands whose
    cells touch have gap 0; cells shared by two islands, which is an overlap, also give 0. An island has a gap to
    the border when it reaches 0..1 or leaves it. The result is None without any island.

    Rasterising makes the result as exact as about one pixel: an edge that cuts a cell only counts when the cell's
    sample is inside. Only the boundary cells are compared, and island pairs are visited by the distance of their
    bounding boxes, so the search stops as soon as no other pair can be closer.
    """
    wide = _triangle_area(triangles) >= UV_ZERO_AREA
    triangles, triangle_island = triangles[wide], triangle_island[wide]
    if not len(triangles):
        return None
    box = np.clip(triangles.max(axis=1), 0.0, 1.0) - np.clip(triangles.min(axis=1), 0.0, 1.0)
    box_area = (box[:, 0] * box[:, 1]).sum()
    resolution = int(round(texture_size))
    if box_area * resolution**2 > max_samples:
        resolution = max(int(math.sqrt(max_samples / box_area)), 1)
    lowest, highest = _extreme_ids(triangles, triangle_island, resolution)
    if ((lowest != highest) & (highest >= 0)).any():
        return 0.0

    grid = np.pad(highest.reshape(resolution, resolution), 1, constant_values=-1)
    centre = grid[1:-1, 1:-1]
    interior = (
        (grid[:-2, 1:-1] == centre) & (grid[2:, 1:-1] == centre) & (grid[1:-1, :-2] == centre)
        & (grid[1:-1, 2:] == centre)
    )
    rows, columns = np.nonzero((centre >= 0) & ~interior)
    if not len(rows):
        return None
    order = np.argsort(centre[rows, columns], kind="stable")
    rows, columns = rows[order], columns[order]
    _, starts = np.unique(centre[rows, columns], return_index=True)
    islands = np.split(np.stack([rows, columns], axis=1), starts[1:])
    low = np.array([points.min(axis=0) for points in islands])
    high = np.array([points.max(axis=0) for points in islands])

    # Distance of the cell centres; the border counts as a row of cells outside the grid.
    nearest = min(rows.min(), columns.min(), resolution - 1 - rows.max(), resolution - 1 - columns.max()) + 1.0
    for index, points in enumerate(islands):
        if nearest <= 1.0:
            break
        later = np.arange(index + 1, len(islands))
        apart = np.maximum(np.maximum(low[later] - high[index], low[index] - high[later]), 0)
        lower_bound = np.hypot(apart[:, 0], apart[:, 1])
        for other in np.argsort(lower_bound):
            if lower_bound[other] >= nearest:
                break
            nearest = min(nearest, _closest_distance(points, islands[later[other]], nearest))
    return float((nearest - 1.0) * texture_size / resolution)


def _closest_distance(points, others, limit):
    """Distance of the closest pair of cells of two cell lists; only pairs closer than limit can be found."""
    points = points[((points >= others.min(axis=0) - limit) & (points <= others.max(axis=0) + limit)).all(axis=1)]
    if not len(points):
        return limit
    others = others[((others >= points.min(axis=0) - limit) & (others <= points.max(axis=0) + limit)).all(axis=1)]
    closest = limit**2
    step = max(RASTER_CHUNK // max(len(others), 1), 1)
    for start in range(0, len(points), step):
        offset = points[start:start + step, None, :] - others[None, :, :]
        closest = min(closest, (offset**2).sum(axis=2).min(initial=closest))
    return math.sqrt(closest)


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
    parser.add_argument(
        "--texture-size", type=float,
        help="Texture side in pixels for the texel density; default: uv.texture_size of the profile, else the "
        "largest image of the materials",
    )
    parser.add_argument(
        "--lightmap-layer", help="UV layer measured as lightmap UV; default: uv.lightmap.layer of the profile settings"
    )
    parser.add_argument(
        "--all-levels", action="store_true",
        help="Measure the whole asset: the sum of all LOD levels and the collision objects; default: LOD0 only",
    )
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _settings_layer(settings):
    return settings.get("uv", {}).get("lightmap", {}).get("layer")


def _run_command(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        asset = obj.name if args.all_levels else asset_root(obj).name
        settings = cli.load_settings(args, asset)
        lightmap_layer = args.lightmap_layer or _settings_layer(settings)
        texture_size = args.texture_size or settings.get("uv", {}).get("texture_size")
        measurements = measure_object(
            obj, texture_size, lightmap_layer=lightmap_layer, as_asset=not args.all_levels,
            shells=not args.all_levels,  # the levels of an asset lie in each other
        )
        if profile is None:
            documents.append({"asset": asset, "source": cli.SOURCE, "measurements": measurements})
        else:
            documents.append(
                profiles.build_report(asset, cli.SOURCE, measurements, profile, args.asset_class, args.target)
            )
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
