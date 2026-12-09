"""Render diagnostic pictures of an object that make specific defects visible.

The pictures are real renders of the object and its child meshes, isolated from the rest of the scene (see
capture.py), flat and without shadows so that the diagnostic colours can be read. They need no viewport. The ids
of the modes and their colours are listed in docs/diagnostics.md. The sizes below are capture precision, not asset
rules; what a texel density should be comes from the caller or the art profile.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import diagnostics
    diagnostics.render_diagnostics(bpy.data.objects["X"], ["face_orientation"], ["front"], r"<directory>")

Headless: `run.py -- diagnose`, see run.py and add_command below.
"""
import math
from pathlib import Path
from typing import NamedTuple

import bpy
import numpy as np

from gameart import profile as profiles
from gameart.blender import capture, cli

MODES = ("face_orientation", "uv_checker", "texel_density", "wireframe", "seams_sharp", "uv_layout")
VIEWS = tuple(capture.VIEWS)
SHEET_COLUMNS = 3  # Pictures per row of a contact sheet.
DEFAULT_SIZE = 768  # Edge length of a picture in pixels; large enough to read a mesh, small enough to view fast.

FRONT_FACE = (30, 110, 255)
BACK_FACE = (255, 50, 50)
SURFACE = (200, 200, 205)  # Neutral surface under lines.
WIRE = (12, 12, 16)
SEAM = (255, 50, 40)
SHARP = (0, 200, 255)
OUTLINE = (0, 0, 0)

# Width of the drawn lines in pixels. A sharp edge is wider than a seam, so an edge that is both shows both colours.
WIRE_WIDTH = 1.5
SEAM_WIDTH = 2.0
SHARP_WIDTH = 5.0
OUTLINE_WIDTH = 1.0
LINE_LIFT = 3.0  # Lines are moved this many pixel widths towards the camera so that the surface does not hide them.

# Direction towards a fixed light that shows form without shadows, in the camera space of the Vector Transform
# node: X right, Y up, Z away from the viewer. The light sits upper left of the viewer.
LIGHT_DIRECTION = (-0.45, 0.65, -0.6)
SHADING = 0.55  # How much of the colour the light takes: 0 shows flat colour, 1 turns unlit faces black.

CHECKER_SIZE = 1024
CHECKER_CELLS = 8  # Cells per UV tile in each direction.
CHECKER_BORDER = 2  # Pixels of the dark line between cells.
CHECKER_SATURATION = 0.6
CHECKER_GLYPH_DARKNESS = 0.3  # The F in each cell is the cell colour times this.
CHECKER_ALTERNATE_VALUE = (0.95, 0.65)  # Brightness of the two alternating cell colours.
GOLDEN_RATIO = 0.6180339887

# Ratio to the target texel density -> label, sRGB colour. Between stops the colour is interpolated on a log scale.
TEXEL_STOPS = (
    (0.25, "quarter", (40, 70, 255)),
    (0.5, "half", (0, 200, 255)),
    (1.0, "target", (60, 200, 60)),
    (2.0, "double", (255, 215, 0)),
    (4.0, "quadruple", (255, 50, 0)),
)

UV_CANVAS = (40, 40, 44)
UV_SQUARE = (70, 70, 78)
UV_ISLAND = (110, 170, 230)
UV_OUTSIDE = (255, 190, 40)  # A face with a corner outside 0..1.
UV_OVERLAP = (255, 40, 20)
UV_FACE_EDGE = (20, 30, 50)
UV_BORDER = (235, 235, 235)
UV_BORDER_WIDTH = 2
UV_MARGIN = 0.05  # Canvas border around the UV square or around the UVs that lie outside it.
UV_BOUNDS_TOLERANCE = 1e-6  # UV coordinates may exceed 0..1 by this much before they count as outside.
# Where inside its pixel a UV sample is taken. Not the centre: a centre can lie exactly on an edge two faces share.
UV_SAMPLE_OFFSET = (0.5123, 0.5471)
UV_MIN_AREA = 1e-9  # Triangles with a smaller area in square pixels are not drawn.


class _Edges(NamedTuple):
    start: np.ndarray  # (E, 3) world-space end points
    end: np.ndarray
    seam: np.ndarray  # (E,) marked as UV seam
    sharp: np.ndarray  # (E,) marked sharp


class _Lines(NamedTuple):
    mask: np.ndarray  # (E,) the edges to draw
    rgb: tuple
    width: float  # in pixels


class _Look(NamedTuple):
    legend: dict | None
    lines: list


def render_diagnostics(
    obj, modes, views, output_dir, size=DEFAULT_SIZE, texel_density=None, texture_size=None, sheet=False
):
    """Render diagnostic pictures of an object and its child meshes into a directory.

    modes: names from MODES. views: names from capture.VIEWS; the pictures are orthographic, centred on the
    object and framed with a small border. uv_layout is a flat picture of the UVs and has no view.
    texel_density: target pixels per metre, texture_size: texture side in pixels; both are needed for texel_density
    and there is no default for either.

    Files are named `<object>_<mode>_<view>.png`, `<object>_uv_layout.png` for the UV layout. Returns
    {"object": name, "files": {mode: [path, ...]}, "legend": {mode: what its colours mean}}.
    With sheet every mode also gets one contact sheet of its pictures, `<object>_<mode>_sheet.png`, named under
    "sheets".
    """
    _check_request(modes, views, size, texel_density, texture_size)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    result = {"object": obj.name, "files": {}, "legend": {}}

    with capture.temporary_scene(obj) as stage:
        edges = _edges(stage.parts)
        for mode in modes:
            if mode == "uv_layout":
                image, legend = _uv_layout(stage.parts, size)
                path = output_dir / f"{obj.name}_uv_layout.png"
                capture.write_png(path, image)
                result["files"][mode] = [str(path)]
                result["legend"][mode] = legend
                continue
            look = _look(mode, stage, edges, texel_density, texture_size)
            result["files"][mode] = []
            for view in views:
                path = output_dir / f"{obj.name}_{mode}_{view}.png"
                _render_view(stage, view, size, look.lines, edges, path)
                result["files"][mode].append(str(path))
            if look.legend is not None:
                result["legend"][mode] = look.legend
    if sheet:
        result["sheets"] = {}
        for mode, files in result["files"].items():
            if len(files) > 1:
                result["sheets"][mode] = str(output_dir / f"{obj.name}_{mode}_sheet.png")
                capture.write_sheet(files, result["sheets"][mode], SHEET_COLUMNS)
    return result


def _check_request(modes, views, size, texel_density, texture_size):
    unknown_modes = [mode for mode in modes if mode not in MODES]
    unknown_views = [view for view in views if view not in capture.VIEWS]
    if unknown_modes or unknown_views:
        raise ValueError(
            f"Unknown mode(s) {unknown_modes} or view(s) {unknown_views}; modes: {list(MODES)}, views: {list(VIEWS)}"
        )
    if not modes:
        raise ValueError(f"Name at least one mode of {list(MODES)}")
    if size < 1:
        raise ValueError("The picture size must be positive")
    if "texel_density" in modes and (not texel_density or not texture_size):
        raise ValueError("Mode texel_density needs a target texel density and a texture size; none is assumed")


def _render_view(stage, view, size, lines, edges, path):
    pixel = stage.frame(view, size)
    try:
        for level, line in enumerate(lines, start=1):
            if not line.mask.any():
                continue
            mesh = _ribbons(
                f"Lines{level}", edges.start[line.mask], edges.end[line.mask], stage.forward,
                half_width=0.5 * line.width * pixel, lift=level * LINE_LIFT * pixel,
            )
            stage.add_overlay(mesh, capture.flat_material(f"Lines{level}", line.rgb))
        stage.render(path)
    finally:
        stage.clear_overlays()


def _edges(parts):
    vertices = [capture.read_array(part.mesh.edges, "vertices", np.int32, 2) for part in parts]
    return _Edges(
        start=np.concatenate([part.points[ends[:, 0]] for part, ends in zip(parts, vertices)]),
        end=np.concatenate([part.points[ends[:, 1]] for part, ends in zip(parts, vertices)]),
        seam=np.concatenate([capture.read_array(part.mesh.edges, "use_seam", bool) for part in parts]),
        sharp=np.concatenate([capture.read_array(part.mesh.edges, "use_edge_sharp", bool) for part in parts]),
    )


def _ribbons(name, start, end, forward, half_width, lift):
    """A mesh with a flat quad along every line from start to end, turned to the camera that looks along forward.

    The quads reach half_width beyond the line ends so that lines meet without gaps, and are moved against the
    viewing direction by lift. Lines that point at the camera have no extent in the picture and are left out.
    """
    along = end - start
    length = np.linalg.norm(along, axis=1)
    side = np.cross(along, forward)
    side_length = np.linalg.norm(side, axis=1)
    seen = side_length > 1e-6 * np.maximum(length, 1e-12)
    unit = along[seen] / length[seen, None]
    side = side[seen] / side_length[seen, None]
    first, last = start[seen] - unit * half_width, end[seen] + unit * half_width
    quads = np.stack([first - side * half_width, first + side * half_width, last + side * half_width,
                      last - side * half_width], axis=1) - forward * lift
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(quads.reshape(-1, 3).tolist(), [], np.arange(len(quads) * 4).reshape(-1, 4).tolist())
    return mesh


def _look(mode, stage, edges, texel_density, texture_size):
    everything = np.ones(len(edges.start), bool)
    if mode == "face_orientation":
        stage.show(capture.emission_material("FaceOrientation", _face_orientation_colour))
        return _Look({"front": list(FRONT_FACE), "back": list(BACK_FACE)}, [_Lines(everything, OUTLINE, OUTLINE_WIDTH)])
    if mode == "uv_checker":
        _use_active_uv_for_rendering(stage.parts)
        stage.show(capture.emission_material("UvChecker", _uv_checker_colour))
        return _Look(None, [])
    if mode == "texel_density":
        legend = _show_texel_density(stage, texel_density, texture_size)
        return _Look(legend, [_Lines(everything, OUTLINE, OUTLINE_WIDTH)])
    stage.show(capture.emission_material("Surface", _surface_colour))
    if mode == "wireframe":
        return _Look({"wire": list(WIRE)}, [_Lines(everything, WIRE, WIRE_WIDTH)])
    return _Look(
        {"seam": list(SEAM), "sharp": list(SHARP)},
        [_Lines(edges.sharp, SHARP, SHARP_WIDTH), _Lines(edges.seam, SEAM, SEAM_WIDTH)],
    )


def _surface_colour(tree):
    return _shaded(tree, capture.constant_colour(tree, SURFACE))


def _shaded(tree, colour):
    """The colour socket lit by one fixed light: facing the light is full colour, facing away is SHADING darker."""
    normal = tree.nodes.new("ShaderNodeNewGeometry").outputs["Normal"]
    to_camera = tree.nodes.new("ShaderNodeVectorTransform")
    to_camera.vector_type, to_camera.convert_from, to_camera.convert_to = "NORMAL", "WORLD", "CAMERA"
    tree.links.new(normal, to_camera.inputs["Vector"])
    towards_light = tree.nodes.new("ShaderNodeVectorMath")
    towards_light.operation = "DOT_PRODUCT"
    towards_light.inputs[1].default_value = tuple(np.array(LIGHT_DIRECTION) / np.linalg.norm(LIGHT_DIRECTION))
    tree.links.new(to_camera.outputs["Vector"], towards_light.inputs[0])
    light = tree.nodes.new("ShaderNodeMapRange")
    light.inputs["From Min"].default_value = 0.0
    light.inputs["To Min"].default_value = 1.0 - SHADING
    tree.links.new(towards_light.outputs["Value"], light.inputs["Value"])
    scaled = tree.nodes.new("ShaderNodeVectorMath")
    scaled.operation = "SCALE"
    tree.links.new(colour, scaled.inputs[0])
    tree.links.new(light.outputs["Result"], scaled.inputs["Scale"])
    return scaled.outputs["Vector"]


def _face_orientation_colour(tree):
    backfacing = tree.nodes.new("ShaderNodeNewGeometry").outputs["Backfacing"]
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    tree.links.new(backfacing, capture.socket(mix.inputs, "Factor_Float"))
    tree.links.new(capture.constant_colour(tree, FRONT_FACE), capture.socket(mix.inputs, "A_Color"))
    tree.links.new(capture.constant_colour(tree, BACK_FACE), capture.socket(mix.inputs, "B_Color"))
    return capture.socket(mix.outputs, "Result_Color")


def _use_active_uv_for_rendering(parts):
    """Image textures read the UV layer that is active for rendering; make it the layer that is active."""
    for part in parts:
        layer = part.mesh.uv_layers.active
        if layer is None:
            raise ValueError(f"Mesh object '{part.object.name}' has no UV layer")
        layer.active_render = True


def _uv_checker_colour(tree):
    image = bpy.data.images.new("UvChecker", CHECKER_SIZE, CHECKER_SIZE, alpha=True)
    image.pixels.foreach_set(_checker_pixels().ravel())
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Linear"
    return _shaded(tree, texture.outputs["Color"])


def _checker_pixels():
    """Cells with a colour of their own, alternating brightness, a border and an F that shows mirroring."""
    cell = CHECKER_SIZE // CHECKER_CELLS
    pixel = np.arange(CHECKER_SIZE)
    column, row = np.meshgrid(pixel // cell, pixel // cell)
    x, y = np.meshgrid(pixel % cell, pixel % cell)
    x, y = x / cell, y / cell  # Position inside the cell; y grows upwards like V.

    hue = (((row * CHECKER_CELLS + column) * GOLDEN_RATIO) % 1.0)
    value = np.where((column + row) % 2 == 0, *CHECKER_ALTERNATE_VALUE)
    rgb = _hsv_to_rgb(hue, CHECKER_SATURATION, value)
    glyph = (
        ((x >= 0.18) & (x < 0.32) & (y >= 0.15) & (y < 0.85))
        | ((x >= 0.18) & (x < 0.70) & (y >= 0.71) & (y < 0.85))
        | ((x >= 0.18) & (x < 0.58) & (y >= 0.46) & (y < 0.58))
    )
    rgb = np.where(glyph[..., None], rgb * CHECKER_GLYPH_DARKNESS, rgb)
    border = ((pixel % cell) < CHECKER_BORDER)
    rgb = np.where((border[None, :] | border[:, None])[..., None], rgb * CHECKER_GLYPH_DARKNESS, rgb)
    return np.concatenate([rgb, np.ones((CHECKER_SIZE, CHECKER_SIZE, 1))], axis=2).astype(np.float32)


def _hsv_to_rgb(hue, saturation, value):
    sector = hue * 6.0
    weights = [np.clip(np.abs((sector + offset) % 6.0 - 3.0) - 1.0, 0.0, 1.0) for offset in (0.0, 4.0, 2.0)]
    return np.stack([value * (1.0 - saturation * (1.0 - weight)) for weight in weights], axis=-1)


def _show_texel_density(stage, target, texture_size):
    """Colour every face by its texel density relative to the target; return the legend."""
    unit = bpy.context.scene.unit_settings
    unit_scale = unit.scale_length if unit.system != "NONE" else 1.0
    for part in stage.parts:
        face_colour = _ratio_colour(_face_density(part, unit_scale) * texture_size / target)
        face_size = capture.read_array(part.mesh.polygons, "loop_total", np.int32)
        attribute = part.mesh.attributes.new("texel_density", "FLOAT_COLOR", "CORNER")
        attribute.data.foreach_set("color", np.repeat(face_colour, face_size, axis=0).ravel())
    stage.show(capture.emission_material("TexelDensity", _attribute_colour))
    return {
        "target_px_per_m": target,
        "texture_size": texture_size,
        "stops": [{"ratio": ratio, "label": label, "rgb": list(rgb)} for ratio, label, rgb in TEXEL_STOPS],
    }


def _ratio_colour(ratio):
    """Linear RGBA for every ratio to the target density: the TEXEL_STOPS colours, interpolated on a log scale."""
    stops = np.log2([stop[0] for stop in TEXEL_STOPS])
    colours = np.array([stop[2] for stop in TEXEL_STOPS], np.float64)
    with np.errstate(divide="ignore"):  # A ratio of 0 is -infinity and takes the colour of the lowest stop.
        position = np.log2(ratio)
    srgb = np.stack([np.interp(position, stops, colours[:, channel]) for channel in range(3)], axis=1)
    return np.concatenate([capture.srgb_to_linear(srgb), np.ones((len(ratio), 1))], axis=1)


def _attribute_colour(tree):
    node = tree.nodes.new("ShaderNodeAttribute")
    node.attribute_type = "GEOMETRY"
    node.attribute_name = "texel_density"
    return node.outputs["Color"]


def _topology(part):
    """Face sizes, the vertex of every corner and the corners and face of every triangle of a part's mesh."""
    mesh = part.mesh
    mesh.calc_loop_triangles()
    return (
        capture.read_array(mesh.polygons, "loop_total", np.int32),
        capture.read_array(mesh.loops, "vertex_index", np.int32),
        capture.read_array(mesh.loop_triangles, "loops", np.int32, 3),
        capture.read_array(mesh.loop_triangles, "polygon_index", np.int32),
    )


def _active_uv(part):
    layer = part.mesh.uv_layers.active
    if layer is None:
        raise ValueError(f"Mesh object '{part.object.name}' has no UV layer")
    return capture.read_array(layer.uv, "vector", np.float64, 2)


def _face_density(part, unit_scale):
    """UV units per metre of every face: the square root of its UV area over its world area."""
    face_size, corner_vertex, triangles, triangle_face = _topology(part)
    uv = _active_uv(part)[triangles]
    uv_area = 0.5 * np.abs(_cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]))
    world = part.points[corner_vertex[triangles]] * unit_scale
    world_area = 0.5 * np.linalg.norm(np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0]), axis=1)
    uv_area = np.bincount(triangle_face, uv_area, minlength=len(face_size))
    world_area = np.bincount(triangle_face, world_area, minlength=len(face_size))
    return np.sqrt(np.divide(uv_area, world_area, out=np.zeros_like(uv_area), where=world_area > 0))


def _cross(a, b):
    return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]


def _uv_layout(parts, size):
    """Draw the active UV layers of the parts into one image; return (RGBA image, legend)."""
    layouts = [_part_layout(part) for part in parts]
    corners = np.concatenate([layout[0] for layout in layouts])
    low = min(0.0, corners.min()) - UV_MARGIN
    high = max(1.0, corners.max()) + UV_MARGIN
    scale = size / (high - low)

    face_offset = 0
    triangles, triangle_face, outside_face, segments = [], [], [], []
    for uv, face_size, tri, tri_face, outside, loop_next in layouts:
        triangles.append(uv[tri])
        triangle_face.append(tri_face + face_offset)
        outside_face.append(outside)
        segments.append(np.stack([uv, uv[loop_next]], axis=1))
        face_offset += len(face_size)
    triangles = (np.concatenate(triangles) - low) * scale
    segments = (np.concatenate(segments) - low) * scale
    owner, overlap = _cover(triangles, np.concatenate(triangle_face), size)
    outside_face = np.concatenate(outside_face)

    centre = (np.arange(size) + 0.5) / scale + low
    in_square = ((centre >= 0.0) & (centre <= 1.0))
    image = np.empty((size, size, 3), np.uint8)
    image[:] = UV_CANVAS
    image[in_square[:, None] & in_square[None, :]] = UV_SQUARE
    covered = owner >= 0
    image[covered] = UV_ISLAND
    image[covered & outside_face[np.maximum(owner, 0)]] = UV_OUTSIDE
    image[overlap] = UV_OVERLAP
    _draw_segments(image, segments[:, 0], segments[:, 1], UV_FACE_EDGE, 1)
    border = (np.array([[0, 0], [1, 0], [1, 1], [0, 1]]) - low) * scale
    _draw_segments(image, border, np.roll(border, -1, axis=0), UV_BORDER, UV_BORDER_WIDTH)
    legend = {
        "island": list(UV_ISLAND), "overlap": list(UV_OVERLAP), "outside_unit_square": list(UV_OUTSIDE),
        "unit_square_border": list(UV_BORDER), "face_edge": list(UV_FACE_EDGE), "uv_range": [low, high],
    }
    return np.concatenate([image, np.full((size, size, 1), 255, np.uint8)], axis=2), legend


def _part_layout(part):
    """UV corners, face sizes, UV triangles, their faces, faces outside 0..1 and the next corner of every corner."""
    face_size, _, triangles, triangle_face = _topology(part)
    uv = _active_uv(part)
    face_of_corner = np.repeat(np.arange(len(face_size)), face_size)
    outside_corner = ((uv < -UV_BOUNDS_TOLERANCE) | (uv > 1.0 + UV_BOUNDS_TOLERANCE)).any(axis=1)
    outside = np.bincount(face_of_corner[outside_corner], minlength=len(face_size)) > 0
    first_corner = np.cumsum(face_size) - face_size
    loop_next = np.arange(len(uv)) + 1
    loop_next[first_corner + face_size - 1] = first_corner
    return uv, face_size, triangles, triangle_face, outside, loop_next


def _cover(triangles, triangle_face, size):
    """Return (face that covers every pixel or -1, pixels covered by more than one face) of UV triangles in pixels."""
    owner = np.full((size, size), -1, np.int32)
    overlap = np.zeros((size, size), bool)
    offset_x, offset_y = UV_SAMPLE_OFFSET
    for (a, b, c), face in zip(triangles, triangle_face):
        area = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(area) < UV_MIN_AREA:
            continue
        first_x = max(math.ceil(min(a[0], b[0], c[0]) - offset_x), 0)
        last_x = min(math.floor(max(a[0], b[0], c[0]) - offset_x), size - 1)
        first_y = max(math.ceil(min(a[1], b[1], c[1]) - offset_y), 0)
        last_y = min(math.floor(max(a[1], b[1], c[1]) - offset_y), size - 1)
        if first_x > last_x or first_y > last_y:
            continue
        x = np.arange(first_x, last_x + 1) + offset_x
        y = (np.arange(first_y, last_y + 1) + offset_y)[:, None]
        sides = [(p[0] - q[0]) * (y - q[1]) - (p[1] - q[1]) * (x - q[0]) for p, q in ((b, a), (c, b), (a, c))]
        inside = np.logical_and.reduce([side * area >= 0 for side in sides])
        window = (slice(first_y, last_y + 1), slice(first_x, last_x + 1))
        previous = owner[window][inside]
        overlap[window][inside] |= (previous >= 0) & (previous != face)
        owner[window][inside] = face
    return owner, overlap


def _draw_segments(image, start, end, rgb, width):
    """Draw lines between pixel positions with a square brush of width pixels."""
    steps = np.maximum(np.abs(end - start).max(axis=1), 1.0).astype(np.int64) + 1
    segment = np.repeat(np.arange(len(start)), steps)
    along = (np.arange(steps.sum()) - np.repeat(np.cumsum(steps) - steps, steps)) / np.repeat(steps - 1, steps)
    points = np.floor(start[segment] + (end - start)[segment] * along[:, None]).astype(np.int64)
    size = image.shape[0]
    for dx, dy in np.ndindex(width, width):
        x, y = points[:, 0] + dx, points[:, 1] + dy
        inside = (x >= 0) & (x < size) & (y >= 0) & (y < size)
        image[y[inside], x[inside]] = rgb


def add_command(commands):
    """Register `diagnose`: diagnostic pictures of objects; the result is a JSON document per object.

    One --object gives one JSON object; several --object or --all-meshes give a JSON array.
    """
    parser = commands.add_parser("diagnose", help="Render diagnostic pictures that show modelling defects")
    cli.add_object_arguments(parser)
    cli.add_profile_arguments(parser)
    parser.add_argument("--mode", action="append", required=True,
                        help=f"Comma list of {','.join(MODES)}; may be given several times")
    parser.add_argument("--views", action="append", help=f"Comma list of {','.join(VIEWS)}; default: all")
    parser.add_argument("--output-dir", required=True, type=cli.path_argument, help="Directory for the PNG files")
    parser.add_argument("--size", type=int, default=DEFAULT_SIZE, help="Edge length of a picture in pixels")
    parser.add_argument("--sheet", action="store_true", help="Also tile the views of each mode into one picture")
    parser.add_argument("--texel-density", type=float,
                        help="Target pixels per metre; default: profile setting uv.texel_density")
    parser.add_argument("--texture-size", type=float,
                        help="Texture side in pixels; default: profile setting uv.texture_size")
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _names(arguments):
    return [name for argument in arguments for name in argument.split(",") if name]


def _target(args, asset, value, *setting):
    """The value given as an argument, or the profile setting; neither is an error."""
    if value is not None:
        return value
    return profiles.require_setting(cli.load_settings(args, asset), *setting)


def _run_command(args):
    modes = _names(args.mode)
    views = _names(args.views) if args.views else VIEWS
    results = []
    for obj in cli.select_objects(args):
        texel_density = texture_size = None
        if "texel_density" in modes:
            texel_density = _target(args, obj.name, args.texel_density, "uv", "texel_density")
            texture_size = _target(args, obj.name, args.texture_size, "uv", "texture_size")
        results.append(render_diagnostics(obj, modes, views, args.output_dir, args.size, texel_density, texture_size, args.sheet))
    cli.write_result(results[0] if cli.single_object(args) else results, args.output)
    return 0
