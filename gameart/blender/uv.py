"""Mark seams, unwrap, set the texel density, pack and fit the UV islands of a mesh object inside Blender.

Every step is a function that takes the object and explicit values; none of them has a built-in value. What a
step does is documented in docs/uv.md, the values come from arguments or from the game's art profile (settings
under `uv`, see docs/settings.md). The steps work on the stored mesh, not on the evaluated one: modifiers are not
applied. Texture sizes are the side of a square texture in pixels.

Each function restores the selection, the active object and its mode, and changes only the object it was given.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import uv
    uv.mark_seams(bpy.data.objects["X"], from_sharp=True, from_material_borders=True)

Headless: `run.py -- uv`, see run.py and add_command below.
"""
import argparse
import json
import math
from contextlib import contextmanager

import bpy
import numpy as np

from gameart import profile as profiles
from gameart.blender import cli, measure

SCALE_TOLERANCE = 1e-4  # Island scales that differ by a smaller fraction count as unchanged.
PACK_EPSILON = 1e-9  # UV units; a rectangle that is this far from fitting a free space still fits (float noise).
PACKER_BLENDER, PACKER_RECTANGLES = "blender", "rectangles"
PACK_UDIM_SOURCE = "ACTIVE_UDIM"  # Pack into the tile of the active image, which is 0..1 without an image.
PACK_MARGIN_METHOD = "ADD"  # The margin is the distance between islands in UV units, not a share of the island size.
PACK_ROTATE_METHOD = "CARDINAL"  # Islands may only turn by multiples of 90 degrees, so their texels stay aligned.
SMART_PROJECT = "smart_project"
TRIM_FITS = ("height", "width", "stretch")
STEPS = ("seams", "unwrap", "density", "pack", "lightmap", "trims")


def _read(collection, attribute, dtype, width=1):
    values = np.empty(len(collection) * width, dtype)
    collection.foreach_get(attribute, values)
    return values.reshape(-1, width) if width > 1 else values


@contextmanager
def _working_on(obj, edit):
    """Make obj the only selected and active object, in edit mode when asked, and restore the scene on exit.

    Restored are the selection, the active object and its mode, the selection of the mesh elements and the UV
    selection sync. In edit mode the whole mesh is selected, with the UV selection following it, so that the UV
    operators take every face.
    """
    view_layer = bpy.context.view_layer
    active = view_layer.objects.active
    selected = [other for other in view_layer.objects if other.select_get()]
    mode = active.mode if active is not None else "OBJECT"
    tool_settings = bpy.context.scene.tool_settings
    sync = tool_settings.use_uv_select_sync
    mesh = obj.data
    elements = (mesh.vertices, mesh.edges, mesh.polygons)
    selection = None
    try:
        if mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")  # also writes the edit mode's changes to the mesh
        for other in selected:
            other.select_set(False)
        obj.select_set(True)
        view_layer.objects.active = obj
        selection = [_read(items, "select", bool) for items in elements]
        if edit:
            if _read(mesh.polygons, "hide", bool).any():
                raise ValueError(f"Object '{obj.name}' has hidden faces; show them first")
            for items in elements:
                items.foreach_set("select", np.ones(len(items), bool))
            tool_settings.use_uv_select_sync = True
            bpy.ops.object.mode_set(mode="EDIT")
        yield
    finally:
        if obj.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        if selection is not None:
            for items, flags in zip(elements, selection):
                items.foreach_set("select", flags)
        tool_settings.use_uv_select_sync = sync
        obj.select_set(False)
        for other in selected:
            other.select_set(True)
        view_layer.objects.active = active
        if mode != "OBJECT":
            bpy.ops.object.mode_set(mode=mode)


def _active_layer(obj):
    layer = obj.data.uv_layers.active
    if layer is None:
        raise ValueError(f"Object '{obj.name}' has no UV layer")
    return layer


def _check_positive(**values):
    for name, value in values.items():
        if not value > 0:
            raise ValueError(f"{name} must be greater than 0, got {value}")


def _face_areas(obj, mesh, uv):
    """Return (UV area, world area in square metres) of every face; the world area has the object's scale."""
    mesh.calc_loop_triangles()
    corners = _read(mesh.loop_triangles, "loops", np.int32, 3)
    triangle_face = _read(mesh.loop_triangles, "polygon_index", np.int32)
    local = _read(mesh.vertices, "co", np.float64, 3)
    matrix = np.array(obj.matrix_world)
    points = (local @ matrix[:3, :3].T + matrix[:3, 3]) * measure.scene_unit_scale()
    world = points[_read(mesh.loops, "vertex_index", np.int32)[corners]]
    flat = uv[corners]
    face_count = len(mesh.polygons)
    return (
        np.bincount(triangle_face, _uv_triangle_area(flat), minlength=face_count),
        np.bincount(
            triangle_face, 0.5 * np.linalg.norm(np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0]), axis=1),
            minlength=face_count,
        ),
    )


def _uv_triangle_area(triangles):
    edge_a, edge_b = triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    return 0.5 * np.abs(edge_a[:, 0] * edge_b[:, 1] - edge_a[:, 1] * edge_b[:, 0])


def _island_densities(uv_area, world_area, island_of_face, islands, texture_size):
    """Return (texel density in pixels per metre, world area, measurable) of every island.

    The density is the square root of the island's UV area over its world area. An island whose UV or world
    area is too small to measure has no density and is not measurable.
    """
    uv_total = np.bincount(island_of_face, uv_area, minlength=islands)
    world_total = np.bincount(island_of_face, world_area, minlength=islands)
    measurable = (uv_total >= measure.UV_ZERO_AREA) & (world_total >= measure.ZERO_AREA)
    density = np.zeros(islands)
    density[measurable] = np.sqrt(uv_total[measurable] / world_total[measurable]) * texture_size
    return density, world_total, measurable


def _summary(density, weights):
    return {
        "min": round(float(density.min()), measure.DECIMALS),
        "max": round(float(density.max()), measure.DECIMALS),
        "mean": round(float(np.average(density, weights=weights)), measure.DECIMALS),
    }


def _island_boxes(uv, island_of_corner, islands):
    """Return the (lowest, highest) UV coordinate of every island."""
    lowest = np.full((islands, 2), np.inf)
    highest = np.full((islands, 2), -np.inf)
    np.minimum.at(lowest, island_of_corner, uv)
    np.maximum.at(highest, island_of_corner, uv)
    return lowest, highest


def _corner_faces(mesh):
    return np.repeat(np.arange(len(mesh.polygons)), _read(mesh.polygons, "loop_total", np.int32))


def mark_seams(obj, from_sharp, from_material_borders, angle_degrees=None, clear=False):
    """Mark UV seams on sharp edges, on borders between materials and on edges with a large face angle.

    from_sharp: mark edges that are marked sharp. from_material_borders: mark edges whose two faces use different
    materials. angle_degrees: when given, mark edges whose two faces enclose a greater angle (0 for flat). clear:
    remove the existing seams first; without it edges keep the seams they have.

    Returns the seams before and after and, for every criterion that was asked for, the number of edges that
    meet it, whether or not they were marked already.
    """
    with _working_on(obj, edit=False):
        mesh = obj.data
        seam = _read(mesh.edges, "use_seam", bool)
        result = {"seams_before": int(seam.sum())}
        if clear:
            seam[:] = False

        corner_edge = _read(mesh.loops, "edge_index", np.int32)
        edge_faces = np.bincount(corner_edge, minlength=len(mesh.edges))
        by_edge = np.argsort(corner_edge, kind="stable")
        faces_of_corner = _corner_faces(mesh)
        inner = np.flatnonzero(edge_faces == 2)  # edges that border two faces
        first_corner = (np.cumsum(edge_faces) - edge_faces)[inner]
        face_a, face_b = faces_of_corner[by_edge[first_corner]], faces_of_corner[by_edge[first_corner + 1]]

        if from_sharp:
            matched = _read(mesh.edges, "use_edge_sharp", bool)
            result["sharp_edges"] = int(matched.sum())
            seam |= matched
        if from_material_borders:
            slots = [slot.material for slot in obj.material_slots]
            kind = np.array([slots.index(material) for material in slots])  # slots with one material share a kind
            index = np.clip(_read(mesh.polygons, "material_index", np.int32), 0, max(len(slots) - 1, 0))
            face_kind = kind[index] if slots else np.zeros(len(index), int)
            matched = np.zeros(len(mesh.edges), bool)
            matched[inner] = face_kind[face_a] != face_kind[face_b]
            result["material_border_edges"] = int(matched.sum())
            seam |= matched
        if angle_degrees is not None:
            normals = _read(mesh.polygons, "normal", np.float64, 3)
            angle = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", normals[face_a], normals[face_b]), -1.0, 1.0)))
            matched = np.zeros(len(mesh.edges), bool)
            matched[inner] = angle > angle_degrees
            result["angle_edges"] = int(matched.sum())
            seam |= matched

        mesh.edges.foreach_set("use_seam", seam)
        mesh.update()
        result["seams"] = int(seam.sum())
        return result


def unwrap_methods():
    """The unwrap methods this Blender offers: the operator's methods in lower case and smart_project."""
    items = bpy.ops.uv.unwrap.get_rna_type().properties["method"].enum_items
    return [item.identifier.lower() for item in items] + [SMART_PROJECT]


def unwrap(obj, method, angle_degrees=None):
    """Unwrap all faces into the active UV layer along the seams; every previous layout of the layer is lost.

    method: one of unwrap_methods(). smart_project ignores the seams and cuts where the angle between faces is
    larger than angle_degrees, which is required for it and not used by the other methods.
    """
    if method not in unwrap_methods():
        raise ValueError(f"Unknown unwrap method '{method}'; the choices are {unwrap_methods()}")
    if method == SMART_PROJECT:
        if angle_degrees is None:
            raise ValueError("Unwrap method smart_project needs an angle in degrees")
        operator, options = bpy.ops.uv.smart_project, {"angle_limit": math.radians(angle_degrees)}
    else:
        operator, options = bpy.ops.uv.unwrap, {"method": method.upper()}
    with _working_on(obj, edit=False):
        with _working_on(obj, edit=True):
            operator(**options)
        mesh = obj.data
        return {"method": method, "islands": measure.uv_island_labels(mesh, _active_layer(obj))[1]}


def normalize_texel_density(obj, texel_density, texture_size):
    """Scale every UV island about its centre so that its texel density is texel_density pixels per metre.

    The density of an island is the square root of its UV area over its world area, times texture_size, the side
    of the square texture in pixels. Islands without measurable area are left alone. Neither the islands' places
    nor their sizes are corrected afterwards: they may overlap or leave 0..1, and they are never shrunk to fit.
    Pack them next, with keep_scale.

    Returns the number of islands, the density before and after (min, max and mean weighted by world area) and
    whether the islands can fit 0..1 at all: fits_unit_square is false when one island is larger than 0..1 or all
    islands together have more area than 0..1 (necessary, not sufficient; the packing decides). Then
    fit_scale_factor is the factor, below 1, by which the density would have to shrink to meet both conditions;
    it is 1 when they hold.
    """
    _check_positive(texel_density=texel_density, texture_size=texture_size)
    with _working_on(obj, edit=False):
        mesh = obj.data
        layer = _active_layer(obj)
        uv = _read(layer.uv, "vector", np.float32, 2).astype(np.float64)
        island_of_face, islands = measure.uv_island_labels(mesh, layer)
        island_of_corner = island_of_face[_corner_faces(mesh)]
        uv_area, world_area = _face_areas(obj, mesh, uv)
        before, weights, measurable = _island_densities(uv_area, world_area, island_of_face, islands, texture_size)
        if not measurable.any():
            raise ValueError(f"No UV island of '{obj.name}' has an area that can be measured")

        lowest, highest = _island_boxes(uv, island_of_corner, islands)
        scale = np.ones(islands)
        scale[measurable] = texel_density / before[measurable]
        centre = (lowest + highest) / 2
        uv = centre[island_of_corner] + (uv - centre[island_of_corner]) * scale[island_of_corner, None]
        layer.uv.foreach_set("vector", uv.astype(np.float32).ravel())
        mesh.update()

        uv_area, _ = _face_areas(obj, mesh, uv)
        after = _island_densities(uv_area, world_area, island_of_face, islands, texture_size)[0]
        lowest, highest = _island_boxes(uv, island_of_corner, islands)
        largest = max((highest - lowest).max(), math.sqrt(uv_area.sum()))  # the larger side of what has to fit
        fits = largest <= 1.0 + measure.UV_BOUNDS_TOLERANCE
        return {
            "islands": islands,
            "skipped_islands": int((~measurable).sum()),
            "texel_density_before": _summary(before[measurable], weights[measurable]),
            "texel_density_after": _summary(after[measurable], weights[measurable]),
            "fits_unit_square": bool(fits),
            "fit_scale_factor": 1.0 if fits else round(1.0 / largest, measure.DECIMALS),
        }


def _pack(obj, padding_pixels, texture_size, rotate, scale):
    with _working_on(obj, edit=True):
        bpy.ops.uv.pack_islands(
            udim_source=PACK_UDIM_SOURCE, rotate=rotate, rotate_method=PACK_ROTATE_METHOD, scale=scale,
            margin_method=PACK_MARGIN_METHOD, margin=padding_pixels / texture_size,
        )


def _inside_unit_square(uv):
    return bool(((uv >= -measure.UV_BOUNDS_TOLERANCE) & (uv <= 1.0 + measure.UV_BOUNDS_TOLERANCE)).all())


def _pack_rectangles(sizes, side, rotate):
    """Place rectangles of the sizes (width, height) without overlap in a square of the given side.

    MaxRects with the best short side fit. The rectangles are tried by falling area, longest side, width and height,
    in that order of attempts, ties by their index, and the first order that places all of them wins, so the result
    is the same on every run. Returns the lower left corner and whether the rectangle is turned by 90 degrees for
    each, or None when no order fits them.
    """
    for key in (sizes.prod(axis=1), sizes.max(axis=1), sizes[:, 0], sizes[:, 1]):
        order = np.lexsort((np.arange(len(sizes)), -key))
        placed = _place_rectangles(sizes, order, side, rotate)
        if placed is not None:
            return placed
    return None


def _place_rectangles(sizes, order, side, rotate):
    free = [(0.0, 0.0, side, side)]  # x, y, width, height of the free rectangles; they may overlap
    placed = [None] * len(sizes)
    for index in order:
        best = None
        for x, y, free_width, free_height in free:
            for turned in (False, True) if rotate else (False,):
                width, height = sizes[index][::-1] if turned else sizes[index]
                if width <= free_width + PACK_EPSILON and height <= free_height + PACK_EPSILON:
                    left_over = (free_width - width, free_height - height)
                    score = (min(left_over), max(left_over), y, x)
                    if best is None or score < best[0]:
                        best = (score, x, y, width, height, turned)
        if best is None:
            return None
        _, x, y, width, height, turned = best
        placed[index] = (x, y, turned)
        free = _without_contained(
            [piece for rectangle in free for piece in _cut(rectangle, x, y, width, height)]
        )
    return placed


def _cut(rectangle, x, y, width, height):
    """What is left of a free rectangle when the rectangle x, y, width, height is taken out of it."""
    left, bottom, free_width, free_height = rectangle
    if (x >= left + free_width - PACK_EPSILON or x + width <= left + PACK_EPSILON
            or y >= bottom + free_height - PACK_EPSILON or y + height <= bottom + PACK_EPSILON):
        return [rectangle]
    pieces = []
    if x > left:
        pieces.append((left, bottom, x - left, free_height))
    if x + width < left + free_width:
        pieces.append((x + width, bottom, left + free_width - x - width, free_height))
    if y > bottom:
        pieces.append((left, bottom, free_width, y - bottom))
    if y + height < bottom + free_height:
        pieces.append((left, y + height, free_width, bottom + free_height - y - height))
    return pieces


def _without_contained(rectangles):
    """The rectangles that no other rectangle contains; of two that contain each other the first stays."""
    return [
        inner for index, inner in enumerate(rectangles)
        if not any(
            other != index and _contains(outer, inner) and (other < index or not _contains(inner, outer))
            for other, outer in enumerate(rectangles)
        )
    ]


def _contains(outer, inner):
    return (
        outer[0] <= inner[0] + PACK_EPSILON and outer[1] <= inner[1] + PACK_EPSILON
        and outer[0] + outer[2] >= inner[0] + inner[2] - PACK_EPSILON
        and outer[1] + outer[3] >= inner[1] + inner[3] - PACK_EPSILON
    )


def _pack_boxes(uv, island_of_corner, islands, padding, rotate):
    """The UV coordinates with every island moved, and turned by 90 degrees when it helps and rotate is set, so that
    the bounding boxes of the islands, each with the padding on two sides, fit 0..1; None when they do not fit.

    The islands keep their size. Their boxes are packed, not their shapes, so the room around an island that is
    not a rectangle is lost.
    """
    lowest, highest = _island_boxes(uv, island_of_corner, islands)
    size = highest - lowest
    placed = _pack_rectangles(size + padding, 1.0 - padding, rotate)
    if placed is None:
        return None
    origin = np.array([(x + padding, y + padding) for x, y, _ in placed])
    turned = np.array([turned for _, _, turned in placed])[island_of_corner]
    relative = uv - lowest[island_of_corner]
    turned_relative = np.stack([size[island_of_corner, 1] - relative[:, 1], relative[:, 0]], axis=1)
    return np.where(turned[:, None], turned_relative, relative) + origin[island_of_corner]


def pack(obj, padding_pixels, texture_size, rotate, keep_scale):
    """Pack the islands of the active UV layer into 0..1 with padding_pixels between them and to the border.

    The padding is measured at a texture of texture_size pixels. rotate lets islands turn by multiples of 90
    degrees. keep_scale packs without changing the size of any island, which a density set before needs. Blender's
    pack operator does that, but it can leave islands outside 0..1 that fit. When it does, the bounding boxes of the
    islands are packed as rectangles instead (_pack_boxes), which wastes the room around islands that are not
    rectangles but finds a fit more often. When neither fits, the islands do not fit, and the result is Blender's,
    with some islands partly outside 0..1.

    Returns the island count, coverage (the sum of the UV areas of the faces, which is the covered part of 0..1
    when nothing overlaps), whether every UV lies inside 0..1, which packer made the layout (`blender` or
    `rectangles`) and whether the islands kept their scale: scale_kept is measured as the largest change of an
    island's density (island_scale_change), so it is false when the packing resized islands against the request or
    when keep_scale was not asked for.
    """
    _check_positive(texture_size=texture_size)
    if padding_pixels < 0:
        raise ValueError(f"padding_pixels must not be negative, got {padding_pixels}")
    with _working_on(obj, edit=False):
        mesh = obj.data
        layer = _active_layer(obj)
        uv = _read(layer.uv, "vector", np.float32, 2).astype(np.float64)
        island_of_face, islands = measure.uv_island_labels(mesh, layer)
        uv_area, world_area = _face_areas(obj, mesh, uv)
        before, _, measurable = _island_densities(uv_area, world_area, island_of_face, islands, texture_size)

        _pack(obj, padding_pixels, texture_size, rotate, scale=not keep_scale)

        packer = PACKER_BLENDER
        packed = _read(_active_layer(obj).uv, "vector", np.float32, 2).astype(np.float64)
        if keep_scale and not _inside_unit_square(packed):
            island_of_corner = island_of_face[_corner_faces(mesh)]
            boxes = _pack_boxes(uv, island_of_corner, islands, padding_pixels / texture_size, rotate)
            if boxes is not None:
                _active_layer(obj).uv.foreach_set("vector", boxes.astype(np.float32).ravel())
                mesh.update()
                packer, packed = PACKER_RECTANGLES, boxes.astype(np.float32).astype(np.float64)

        uv_area, _ = _face_areas(obj, mesh, packed)
        after = _island_densities(uv_area, world_area, island_of_face, islands, texture_size)[0]
        change = float(np.abs(after[measurable] / before[measurable] - 1.0).max(initial=0.0))
        return {
            "islands": islands,
            "coverage": round(float(uv_area.sum()), measure.DECIMALS),
            "fits_unit_square": _inside_unit_square(packed),
            "packer": packer,
            "scale_kept": change <= SCALE_TOLERANCE,
            "island_scale_change": round(change, measure.DECIMALS),
        }


def make_lightmap_uv(obj, layer_name, padding_pixels, texture_size, rotate):
    """Create or update a second UV layer for lightmaps: no overlaps, every island inside 0..1.

    The layer starts as a copy of the first UV layer, so it has its islands. They are then scaled to the same
    texel density and packed, scaled together to fill 0..1, with padding_pixels between them at a lightmap of
    texture_size pixels. The first layer is not changed and is the active layer, also for rendering, afterwards.
    """
    _check_positive(texture_size=texture_size)
    with _working_on(obj, edit=False):
        mesh = obj.data
        layers = mesh.uv_layers
        if not len(layers):
            raise ValueError(f"Object '{obj.name}' has no UV layer")
        if layer_name == layers[0].name:
            raise ValueError(f"The lightmap layer must not be the first UV layer '{layer_name}'")
        copied = _read(layers[0].uv, "vector", np.float32, 2)
        created = layer_name not in layers
        if created:
            layers.new(name=layer_name)
        layers[layer_name].uv.foreach_set("vector", copied.ravel())
        try:
            layers.active = layers[layer_name]  # the operators work on the active layer
            with _working_on(obj, edit=True):
                bpy.ops.uv.average_islands_scale()
            _pack(obj, padding_pixels, texture_size, rotate, scale=True)
        finally:
            layers.active = layers[0]  # every layer has to be looked up again after the mode switches
            layers[0].active_render = True
        return {
            "layer": layer_name,
            "created": created,
            "islands": measure.uv_island_labels(mesh, layers[layer_name])[1],
        }


def fit_faces_to_trim(obj, material_name, rect, fit):
    """Map every UV island of the faces that use a material into a rectangle of a trim sheet.

    rect is [u_min, v_min, u_max, v_max]. Each island is scaled uniformly, about its own centre, until its height
    (fit "height") or its width (fit "width") is as large as the rectangle's. The islands then lie flush with the
    rectangle's minimum in the other direction: at u_min for "height", at v_min for "width". An island that is too
    large in the other direction is scaled down until it fits and counted in islands_limited; then it fills the
    other direction instead. fit "stretch" scales both directions separately so that each island fills the
    rectangle exactly. Faces of other materials are not touched, so the islands must not contain any: mark seams
    on material borders and unwrap first.

    Returns the face and island counts and islands_limited.
    """
    if fit not in TRIM_FITS:
        raise ValueError(f"Unknown trim fit '{fit}'; the choices are {list(TRIM_FITS)}")
    if len(rect) != 4 or not rect[0] < rect[2] or not rect[1] < rect[3]:
        raise ValueError(f"Trim rect must be [u_min, v_min, u_max, v_max] with min < max, got {rect}")
    with _working_on(obj, edit=False):
        mesh = obj.data
        layer = _active_layer(obj)
        slots = [
            index for index, slot in enumerate(obj.material_slots)
            if slot.material is not None and slot.material.name == material_name
        ]
        if not slots:
            raise ValueError(f"Object '{obj.name}' has no material slot with material '{material_name}'")
        material_index = np.clip(_read(mesh.polygons, "material_index", np.int32), 0, len(obj.material_slots) - 1)
        uses = np.isin(material_index, slots)
        if not uses.any():
            raise ValueError(f"No face of '{obj.name}' uses material '{material_name}'")

        uv = _read(layer.uv, "vector", np.float32, 2).astype(np.float64)
        island_of_face, islands = measure.uv_island_labels(mesh, layer)
        trim_islands = np.unique(island_of_face[uses])
        if (~uses & np.isin(island_of_face, trim_islands)).any():
            raise ValueError(
                f"Islands of material '{material_name}' contain faces of other materials; "
                "mark seams on material borders and unwrap again"
            )
        island_of_corner = island_of_face[_corner_faces(mesh)]
        lowest, highest = _island_boxes(uv, island_of_corner, islands)
        size = highest - lowest
        if (size[trim_islands] <= 0).any():
            raise ValueError(f"An island of material '{material_name}' has no width or no height")

        ratio = np.array([rect[2] - rect[0], rect[3] - rect[1]]) / np.where(size > 0, size, 1.0)
        if fit == "stretch":
            scale, limited = ratio, 0
        else:
            scale = np.repeat(ratio.min(axis=1, keepdims=True), 2, axis=1)  # the largest factor that stays inside
            limited = int((ratio[trim_islands, 1 if fit == "height" else 0] > scale[trim_islands, 0]).sum())
        flush = np.array([fit == "height", fit == "width"])  # the direction in which islands start at the minimum
        source = np.where(flush, lowest, (lowest + highest) / 2)
        destination = np.where(flush, rect[:2], [(rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2])

        moved = np.isin(island_of_corner, trim_islands)
        island = island_of_corner[moved]
        uv[moved] = destination + (uv[moved] - source[island]) * scale[island]
        layer.uv.foreach_set("vector", uv.astype(np.float32).ravel())
        mesh.update()
        return {
            "material": material_name,
            "fit": fit,
            "faces": int(uses.sum()),
            "islands": len(trim_islands),
            "islands_limited": limited,
        }


# What a value is called as an argument and in the settings of the art profile, and the type of the argument.
_VALUES = (
    ("seams-from-sharp", bool, "uv.seams.from_sharp"),
    ("seams-from-material-borders", bool, "uv.seams.from_material_borders"),
    ("seams-angle", float, "uv.seams.angle"),
    ("seams-clear", bool, "uv.seams.clear"),
    ("unwrap-method", str, "uv.unwrap.method"),
    ("unwrap-angle", float, "uv.unwrap.angle"),
    ("texel-density", float, "uv.texel_density"),
    ("texture-size", float, "uv.texture_size"),
    ("padding-pixels", float, "uv.padding_pixels"),
    ("pack-rotate", bool, "uv.pack.rotate"),
    ("pack-keep-scale", bool, "uv.pack.keep_scale"),
    ("lightmap-layer", str, "uv.lightmap.layer"),
    ("lightmap-padding-pixels", float, "uv.lightmap.padding_pixels"),
    ("lightmap-texture-size", float, "uv.lightmap.texture_size"),
    ("trims", json.loads, "uv.trims"),
)
_KEYS = {option: key for option, _, key in _VALUES}


def add_command(commands):
    """Register `uv`: run the chosen UV steps on objects, in the order given, and optionally save the file.

    Every value is an argument or a setting of the art profile under `uv`; the argument wins. A step whose value
    is missing in both fails with exit code 2 before the object is changed. One --object gives one JSON object;
    several --object or --all-meshes give a JSON array.
    """
    parser = commands.add_parser("uv", help="Mark seams, unwrap, set the texel density, pack and fit UV islands")
    cli.add_object_arguments(parser)
    cli.add_profile_arguments(parser)
    parser.add_argument("--steps", required=True, help=f"Comma-separated steps, run in this order: {', '.join(STEPS)}")
    parser.add_argument(
        "--save", type=cli.path_argument, help="Save the changed file here; without it the file is not written"
    )
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    for option, kind, key in _VALUES:
        if kind is bool:
            parser.add_argument(f"--{option}", action=argparse.BooleanOptionalAction, help=f"Setting {key}")
        else:
            parser.add_argument(f"--{option}", type=kind, help=f"Setting {key}")
    parser.set_defaults(run=_run_command)


def _parse_steps(text):
    steps = [step.strip() for step in text.split(",")]
    unknown = [step for step in steps if step not in STEPS]
    if unknown or len(set(steps)) != len(steps):
        raise ValueError(f"--steps takes each of {list(STEPS)} at most once, got {text!r}")
    return steps


def _value(args, settings, option, required=True):
    """The argument, or else the setting of the profile; None when an optional value is in neither."""
    given = getattr(args, option.replace("-", "_"))
    if given is not None:
        return given
    try:
        return profiles.require_setting(settings, *_KEYS[option].split("."))
    except profiles.ProfileError:
        if required:
            raise profiles.ProfileError(
                f"Value '{_KEYS[option]}' is not set; pass --{option} or add it to the settings of the art profile"
            ) from None
        return None


def _trims(trims):
    if not isinstance(trims, list) or not trims:
        raise ValueError("uv.trims must be a list of {material, rect, fit}")
    for trim in trims:
        if not isinstance(trim, dict) or set(trim) != {"material", "rect", "fit"}:
            raise ValueError(f"A trim needs exactly the keys material, rect and fit, got {trim}")
    return [{"material_name": trim["material"], "rect": trim["rect"], "fit": trim["fit"]} for trim in trims]


def _step_values(args, settings, steps):
    """The keyword arguments of every chosen step; a missing required value is an error."""
    def get(option, required=True):
        return _value(args, settings, option, required)

    values = {}
    for step in steps:
        if step == "seams":
            values[step] = {
                "from_sharp": get("seams-from-sharp"),
                "from_material_borders": get("seams-from-material-borders"),
                "angle_degrees": get("seams-angle", required=False),
                "clear": bool(get("seams-clear", required=False)),
            }
        elif step == "unwrap":
            method = get("unwrap-method")
            values[step] = {"method": method, "angle_degrees": get("unwrap-angle", required=method == SMART_PROJECT)}
        elif step == "density":
            values[step] = {"texel_density": get("texel-density"), "texture_size": get("texture-size")}
        elif step == "pack":
            keep_scale = get("pack-keep-scale", required=False)
            values[step] = {
                "padding_pixels": get("padding-pixels"),
                "texture_size": get("texture-size"),
                "rotate": get("pack-rotate"),
                # Without a say of the caller the scale is kept exactly when a density was set before.
                "keep_scale": "density" in steps[: steps.index(step)] if keep_scale is None else keep_scale,
            }
        elif step == "lightmap":
            values[step] = {
                "layer_name": get("lightmap-layer"),
                "padding_pixels": get("lightmap-padding-pixels"),
                "texture_size": get("lightmap-texture-size"),
                "rotate": get("pack-rotate"),
            }
        else:
            values[step] = _trims(get("trims"))
    return values


def _run_step(step, obj, values):
    if step == "trims":
        return [fit_faces_to_trim(obj, **trim) for trim in values]
    function = {
        "seams": mark_seams, "unwrap": unwrap, "density": normalize_texel_density, "pack": pack,
        "lightmap": make_lightmap_uv,
    }[step]
    return function(obj, **values)


def _run_command(args):
    steps = _parse_steps(args.steps)
    documents = []
    for obj in cli.select_objects(args):
        settings = cli.load_settings(args, obj.name)
        values = _step_values(args, settings, steps)
        results = {step: _run_step(step, obj, values[step]) for step in steps}
        measurements = measure.measure_object(
            obj, _value(args, settings, "texture-size", required=False),
            lightmap_layer=_value(args, settings, "lightmap-layer", required=False),
        )
        documents.append({"asset": obj.name, "source": cli.SOURCE, "steps": results, "measurements": measurements})
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=args.save)
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return 0
