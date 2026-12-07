"""Check that the pieces of a modular kit snap together on a grid, and snap them onto it.

A kit piece (wall, floor, corner, pipe) is a block of whole grid cells. Everything that makes a piece fit comes from
arguments or from the game's art profile (`kit` settings, see docs/settings.md): the grid, where the origin of a
piece must sit, how far a coordinate may be off a grid line, and how wide the band is in which a vertex next to a
border plane counts as a lip. A value that is neither given nor in the profile is an error.

Pieces are measured in world space and in metres (scene unit scale applied), with modifiers evaluated. The grid
lines of a piece start at the minimum corner of its bounding box, so the same piece fits whichever pivot it uses.
The ids and their meaning are in docs/measurements.md, the method in docs/modular-kits.md.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import kit
    kit.measure_kit_piece(bpy.data.objects["SM_Wall_A"], [0.5, 0.25, 1.0], 0.005, "base_center", 0.005)
    kit.measure_kit_seam(bpy.data.objects["SM_Wall_A"], bpy.data.objects["SM_Wall_B"], "+x", 0.005)

Headless: `run.py -- kit-check` and `run.py -- kit-snap`, see run.py and add_command below.
"""
import re
from typing import NamedTuple

import bpy
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

from gameart import profile as profiles
from gameart.blender import cli
from gameart.blender.capture import read_array
from gameart.blender.measure import DECIMALS, measure_object, scene_unit_scale
from gameart.blender.pivot import ORIGINS

# The constants below are measuring precision, not asset rules.
PLANE_PRECISION = 1e-5  # Metres; a vertex this close to a bounding plane lies on it (float32 storage noise).
SEAM_EDGE_SAMPLES = 32  # Points per border edge at which the distance between two border profiles is taken.
SEAM_CHUNK = 1 << 20  # Upper bound of sample-segment pairs tested at once; keeps the memory use flat.

SIDES = tuple(f"{sign}{axis}" for axis in "xyz" for sign in "-+")
OPPOSITE = {side: ("+" if side[0] == "-" else "-") + side[1] for side in SIDES}
NEIGHBOUR = re.compile(r"(.+):([+-][xyz]):(.+?)(?:@(-?\d+))?")
TURN_STEP_DEGREES = 90  # A neighbour can be turned about the vertical axis in steps of this.


class _Piece(NamedTuple):
    """A mesh object read in world space and metres."""

    points: np.ndarray  # (V, 3)
    edges: np.ndarray  # (E, 2) vertex indices
    face_size: np.ndarray  # (F,)
    corner_vert: np.ndarray  # (L,) vertex of every face corner
    corner_edge: np.ndarray  # (L,) edge of every face corner
    normals: np.ndarray  # (L, 3) shading normal of every face corner
    uv: np.ndarray | None  # (L, 2) of the active UV layer

    @property
    def face_of_corner(self):
        return np.repeat(np.arange(len(self.face_size)), self.face_size)

    @property
    def following_corner(self):
        """The corner after each corner within its face."""
        start = np.cumsum(self.face_size) - self.face_size
        following = np.arange(len(self.corner_vert)) + 1
        following[start + self.face_size - 1] = start
        return following

    def bounds(self):
        return self.points.min(axis=0), self.points.max(axis=0)


class _Border(NamedTuple):
    """What lies on one bounding plane of a piece."""

    vertices: np.ndarray  # indices of the vertices on the plane
    edges: np.ndarray  # (N, 2) vertex indices of the edges that outline the piece on the plane
    faces: np.ndarray  # faces that continue across the plane and touch one of those edges
    corners: np.ndarray  # face corners at the vertices on the plane that belong to faces continuing across it


def _number(value):
    return round(float(value), DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0


def _grid_vector(grid):
    """The grid as three cell sizes in metres from a number, three numbers or text such as `0.5` or `1,1,3`."""
    try:
        if isinstance(grid, str):
            grid = [float(part) for part in grid.strip("[]").split(",")]
        values = [float(grid)] * 3 if isinstance(grid, (int, float)) else [float(value) for value in grid]
    except (TypeError, ValueError):
        values = []
    if len(values) != 3 or min(values) <= 0:
        raise ValueError(f"Setting 'kit.grid' must be a positive number or three positive numbers, not {grid!r}")
    return np.array(values)


def _check_tolerance(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"Setting 'kit.{name}' must be a number of at least 0, not {value!r}")
    return float(value)


def _read_piece(obj):
    if obj.type != "MESH":
        raise ValueError(f"Object '{obj.name}' is not a mesh")
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        if not mesh.vertices:
            raise ValueError(f"Mesh object '{obj.name}' has no vertices")
        matrix = np.array(obj.matrix_world)
        linear = matrix[:3, :3]
        points = (read_array(mesh.vertices, "co", np.float64, 3) @ linear.T + matrix[:3, 3]) * scene_unit_scale()
        normals = read_array(mesh.corner_normals, "vector", np.float64, 3) @ np.linalg.inv(linear)  # inverse transpose
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), np.finfo(np.float64).tiny)
        layer = mesh.uv_layers.active
        return _Piece(
            points=points,
            edges=read_array(mesh.edges, "vertices", np.int32, 2),
            face_size=read_array(mesh.polygons, "loop_total", np.int32),
            corner_vert=read_array(mesh.loops, "vertex_index", np.int32),
            corner_edge=read_array(mesh.loops, "edge_index", np.int32),
            normals=normals,
            uv=None if layer is None else read_array(layer.uv, "vector", np.float32, 2).astype(np.float64),
        )
    finally:
        evaluated.to_mesh_clear()


def _on_planes(points, low, high):
    """(V, 3) booleans: the vertex lies on the lower or the upper bounding plane of the axis."""
    return (points - low <= PLANE_PRECISION) | (high - points <= PLANE_PRECISION)


def _grid_offsets(points, low, grid):
    """(V, 3) signed distances of the coordinates from the nearest grid line; the lines start at `low`."""
    relative = points - low
    return relative - np.round(relative / grid) * grid


def _in_plane_axes(on):
    """(V, 3) booleans: the coordinate is an in-plane coordinate of a bounding plane the vertex lies on."""
    return np.stack([on[:, [(axis + 1) % 3, (axis + 2) % 3]].any(axis=1) for axis in range(3)], axis=1)


def _plane(piece, side):
    """Which vertices lie on the bounding plane of a side, and which faces lie in it."""
    axis, upper = "xyz".index(side[1]), side[0] == "+"
    low, high = piece.bounds()
    on_plane = np.abs(piece.points[:, axis] - (high if upper else low)[axis]) <= PLANE_PRECISION
    in_plane = np.bincount(piece.face_of_corner, on_plane[piece.corner_vert], len(piece.face_size)) == piece.face_size
    return on_plane, in_plane


def _open_sides(piece):
    """The bounding planes the surface is open across, sorted: a boundary edge lies on the plane and its face
    leaves the plane. A boundary edge along a face that lies in the plane does not open it. Flat axes have no sides."""
    low, high = piece.bounds()
    boundary_corner = np.bincount(piece.corner_edge, minlength=len(piece.edges))[piece.corner_edge] == 1
    edge_of_corner = piece.edges[piece.corner_edge]
    sides = []
    for side in SIDES:
        axis = "xyz".index(side[1])
        if high[axis] - low[axis] <= PLANE_PRECISION:
            continue
        on_plane, in_plane = _plane(piece, side)
        if (boundary_corner & ~in_plane[piece.face_of_corner] & on_plane[edge_of_corner].all(axis=1)).any():
            sides.append(side)
    return sides


def measure_kit_piece(obj, grid, tolerance, pivot, border_band):
    """Return the `kit_*` measurements of one piece, see docs/measurements.md.

    grid: cell size in metres as a number or `[x, y, z]`. tolerance: how far a coordinate may be off a grid line and
    still count as on it. pivot: `base_center`, `bounds_min` or `center`, where the origin must sit. border_band: a
    vertex nearer than this to a bounding plane but not on it is a lip.
    """
    grid = _grid_vector(grid)
    tolerance = _check_tolerance("tolerance", tolerance)
    border_band = _check_tolerance("border_band", border_band)
    if pivot not in ORIGINS:
        raise ValueError(f"Setting 'kit.pivot' is {pivot!r}; allowed are {list(ORIGINS)}")
    with cli.restored_selection():
        piece = _read_piece(obj)
        origin = np.array(obj.matrix_world.translation) * scene_unit_scale()

    low, high = piece.bounds()
    size = high - low
    centre = (low + high) / 2
    expected_origin = {"base_center": np.array([centre[0], centre[1], low[2]]), "bounds_min": low, "center": centre}

    on = _on_planes(piece.points, low, high)
    off_grid = np.abs(_grid_offsets(piece.points, low, grid)) > tolerance
    nearest_plane = np.minimum(piece.points - low, high - piece.points)
    lip = (nearest_plane > PLANE_PRECISION) & (nearest_plane <= border_band)
    sides = _open_sides(piece)
    cells = size / grid
    return {
        "kit_size_cells_x": _number(cells[0]),
        "kit_size_cells_y": _number(cells[1]),
        "kit_size_cells_z": _number(cells[2]),
        "kit_size_off_grid_max": _number((np.abs(cells - np.round(cells)) * grid).max()),
        "kit_pivot_offset": _number(np.linalg.norm(origin - expected_origin[pivot])),
        "kit_border_vertices_off_grid": int((_in_plane_axes(on) & off_grid).any(axis=1).sum()),
        "kit_border_vertices_off_plane": int(lip.any(axis=1).sum()),
        "kit_open_borders": len(sides),
        "kit_open_border_sides": sides,
    }


def _border(piece, side):
    """The border of a piece on one of its bounding planes."""
    on_plane, in_plane = _plane(piece, side)
    face_of_corner = piece.face_of_corner
    continuing = ~in_plane[face_of_corner]

    in_plane_faces = np.bincount(piece.corner_edge[~continuing], minlength=len(piece.edges))
    outline = on_plane[piece.edges].all(axis=1) & (in_plane_faces < 2)  # an edge inside a flat face has two

    return _Border(
        vertices=np.flatnonzero(on_plane),
        edges=piece.edges[outline],
        faces=np.unique(face_of_corner[continuing & outline[piece.corner_edge]]),
        corners=np.flatnonzero(continuing & on_plane[piece.corner_vert]),
    )


def _corner_normals(piece, border):
    """{vertex: (N, 3) shading normals} of the corners that border.corners has at each vertex of the border."""
    vertices = piece.corner_vert[border.corners]
    order = np.argsort(vertices, kind="stable")
    found, starts = np.unique(vertices[order], return_index=True)
    return dict(zip(found.tolist(), np.split(piece.normals[border.corners[order]], starts[1:])))


def _shading_angle(normals, others):
    """Largest angle in degrees, over the normals, to the closest of the other normals."""
    cosine = np.clip(normals @ others.T, -1.0, 1.0).max(axis=1)
    return float(np.degrees(np.arccos(cosine)).max())


def _match(points, border, other_points, other_border):
    """Index into other_border.vertices of the nearest border vertex of the other piece, and its distance."""
    tree = KDTree(len(other_border.vertices))
    for index, vertex in enumerate(other_border.vertices):
        tree.insert(Vector(other_points[vertex]), index)
    tree.balance()
    found = [tree.find(Vector(points[vertex])) for vertex in border.vertices]
    return np.array([index for _, index, _ in found]), np.array([distance for _, _, distance in found])


def _directed_gap(points, edges, other_points, other_edges):
    """Largest distance from points sampled along the edges to the nearest edge of the other profile."""
    fractions = np.linspace(0.0, 1.0, SEAM_EDGE_SAMPLES)[None, :, None]
    start, end = points[edges[:, 0]][:, None], points[edges[:, 1]][:, None]
    samples = (start + (end - start) * fractions).reshape(-1, 3)
    first, second = other_points[other_edges[:, 0]], other_points[other_edges[:, 1]]
    direction = second - first
    length_squared = (direction**2).sum(axis=1)
    step = max(SEAM_CHUNK // len(first), 1)
    largest = 0.0
    for begin in range(0, len(samples), step):
        chunk = samples[begin:begin + step, None]
        along = ((chunk - first) * direction).sum(axis=2) / np.where(length_squared > 0, length_squared, 1)
        along = np.clip(along, 0.0, 1.0)
        distance = np.linalg.norm(chunk - (first + direction * along[..., None]), axis=2).min(axis=1)
        largest = max(largest, distance.max())
    return largest


def _face_texel_density(piece, border, texture_size):
    """Pixels per metre of the faces along the border, weighted by world area; None without UVs or area."""
    if piece.uv is None or not len(border.faces):
        return None
    faces = len(piece.face_size)
    following = piece.following_corner
    corner_cross = np.cross(piece.points[piece.corner_vert], piece.points[piece.corner_vert[following]])
    world = 0.5 * np.linalg.norm(
        np.stack([np.bincount(piece.face_of_corner, corner_cross[:, axis], faces) for axis in range(3)], axis=1), axis=1
    )
    uv_cross = piece.uv[:, 0] * piece.uv[following, 1] - piece.uv[following, 0] * piece.uv[:, 1]
    uv = 0.5 * np.abs(np.bincount(piece.face_of_corner, uv_cross, faces))
    world, uv = world[border.faces], uv[border.faces]
    if world.sum() <= 0:
        return None
    return float(np.average(np.sqrt(uv / np.maximum(world, np.finfo(np.float64).tiny)), weights=world)) * texture_size


def measure_kit_seam(piece_a, piece_b, side, tolerance, texture_size=None, rotation_degrees=0):
    """Return the `kit_seam_*` measurements of a copy of piece_b placed against the `side` of piece_a.

    side: `+x`, `-x`, `+y`, `-y`, `+z` or `-z`. B is turned about the vertical (z) axis by rotation_degrees, a
    multiple of 90, then moved so that its facing bounding plane meets that of A and its minimum corner is level with
    the one of A on the other two axes; no object is changed. tolerance: how far two border vertices may be apart and
    still meet. texture_size: pixels, for `kit_seam_texel_density_ratio`. Ids that cannot be measured are left out,
    see docs/measurements.md.
    """
    if side not in SIDES:
        raise ValueError(f"Side must be one of {list(SIDES)}, not {side!r}")
    tolerance = _check_tolerance("tolerance", tolerance)
    turns, remainder = divmod(rotation_degrees, TURN_STEP_DEGREES)
    if remainder:
        raise ValueError(f"A neighbour turns in steps of {TURN_STEP_DEGREES} degrees, not by {rotation_degrees}")
    cosine, sine = ((1, 0), (0, 1), (-1, 0), (0, -1))[turns % 4]
    turn = np.array([[cosine, -sine, 0], [sine, cosine, 0], [0, 0, 1]])
    with cli.restored_selection():
        a, b = _read_piece(piece_a), _read_piece(piece_b)
    b = b._replace(points=b.points @ turn.T, normals=b.normals @ turn.T)

    axis, upper = "xyz".index(side[1]), side[0] == "+"
    a_low, a_high = a.bounds()
    b_low, b_high = b.bounds()
    shift = a_low - b_low
    shift[axis] = a_high[axis] - b_low[axis] if upper else a_low[axis] - b_high[axis]
    b = b._replace(points=b.points + shift)
    border_a, border_b = _border(a, side), _border(b, OPPOSITE[side])

    in_b, distance_to_b = _match(a.points, border_a, b.points, border_b)
    in_a, distance_to_a = _match(b.points, border_b, a.points, border_a)
    unmatched_a, unmatched_b = distance_to_b > tolerance, distance_to_a > tolerance
    measurements = {"kit_seam_unmatched_vertices": int(unmatched_a.sum() + unmatched_b.sum())}

    if len(border_a.edges) and len(border_b.edges):
        measurements["kit_seam_gap_max"] = _number(max(
            _directed_gap(a.points, border_a.edges, b.points, border_b.edges),
            _directed_gap(b.points, border_b.edges, a.points, border_a.edges),
        ))

    angles = []
    for own, own_border, matched, other, other_border, others in (
        (a, border_a, ~unmatched_a, b, border_b, border_b.vertices[in_b]),
        (b, border_b, ~unmatched_b, a, border_a, border_a.vertices[in_a]),
    ):
        normals, other_normals = _corner_normals(own, own_border), _corner_normals(other, other_border)
        angles.extend(
            _shading_angle(normals[vertex], other_normals[match])
            for vertex, match in zip(own_border.vertices[matched].tolist(), others[matched].tolist())
            if vertex in normals and match in other_normals
        )
    if angles:
        measurements["kit_seam_normal_angle_max_degrees"] = _number(max(angles))

    if texture_size is not None:
        density_a = _face_texel_density(a, border_a, texture_size)
        density_b = _face_texel_density(b, border_b, texture_size)
        if density_a is not None and density_b:
            measurements["kit_seam_texel_density_ratio"] = _number(density_a / density_b)
    return measurements


def snap_kit_piece(obj, grid, tolerance=None):
    """Snap the location of obj to the grid and, with a tolerance, its border vertices to the lines of the piece.

    The location is snapped in world space to multiples of the grid. A border vertex is a vertex on a bounding plane;
    each of its in-plane coordinates that is off a grid line by more than the measuring precision and at most
    `tolerance` moves onto the line. Vertices that are not on a bounding plane, and coordinates further off than
    the tolerance, stay. Returns `location_move` and `vertex_move_max` in metres and `vertices_moved`.
    """
    grid = _grid_vector(grid)
    if tolerance is not None:
        tolerance = _check_tolerance("tolerance", tolerance)
    with cli.restored_selection():
        bpy.context.view_layer.update()
        unit = scene_unit_scale()
        moved, largest = (0, 0.0) if tolerance is None else _snap_vertices(obj, grid, tolerance, unit)
        world = obj.matrix_world.copy()
        position = np.array(world.translation) * unit
        snapped = np.round(position / grid) * grid
        world.translation = Vector(snapped / unit)
        obj.matrix_world = world
        bpy.context.view_layer.update()
    return {
        "location_move": _number(np.linalg.norm(snapped - position)),
        "vertices_moved": moved,
        "vertex_move_max": _number(largest),
    }


def _snap_vertices(obj, grid, tolerance, unit):
    if obj.type != "MESH":
        raise ValueError(f"Object '{obj.name}' is not a mesh")
    if obj.modifiers:
        raise ValueError(f"'{obj.name}' has modifiers; apply them before snapping its vertices")
    if obj.data.users > 1:
        raise ValueError(f"The mesh of '{obj.name}' is shared by {obj.data.users} objects; make it single-user")
    matrix = np.array(obj.matrix_world)
    linear, translation = matrix[:3, :3], matrix[:3, 3]
    points = (read_array(obj.data.vertices, "co", np.float64, 3) @ linear.T + translation) * unit
    low, high = points.min(axis=0), points.max(axis=0)
    offsets = _grid_offsets(points, low, grid)
    movable = _in_plane_axes(_on_planes(points, low, high)) & (np.abs(offsets) > PLANE_PRECISION) & (
        np.abs(offsets) <= tolerance
    )
    move = np.where(movable, -offsets, 0.0)
    distance = np.linalg.norm(move, axis=1)
    if not distance.any():
        return 0, 0.0
    local = ((points + move) / unit - translation) @ np.linalg.inv(linear).T
    obj.data.vertices.foreach_set("co", local.ravel())
    obj.data.update()
    return int((distance > 0).sum()), float(distance.max())


def add_command(commands):
    """Register `kit-check` and `kit-snap`.

    One document per piece and per --neighbour; a single document is written as an object, several as an array.
    """
    check = commands.add_parser("kit-check", help="Measure kit pieces and the seams between neighbouring pieces")
    cli.add_object_arguments(check)
    check.add_argument(
        "--neighbour", action="append", default=[], metavar="A:SIDE:B[@DEGREES]",
        help="Measure the seam of B placed on the side (+x, -x, +y, -y, +z, -z) of A, e.g. SM_Wall_A:+x:SM_Wall_B; "
        "B[@90] turns B about the vertical axis by a multiple of 90 degrees first",
    )
    check.add_argument("--seam-class", help="Asset class whose rules judge the seams; default: like the pieces")
    check.add_argument(
        "--texture-size", type=float, help="Texture side in pixels for the seam texel density [uv.texture_size]"
    )
    _add_value_arguments(check)
    check.add_argument(
        "--border-band", type=float, help="Metres; a vertex this near a bounding plane is a lip [kit.border_band]"
    )
    _add_common_arguments(check)
    check.set_defaults(run=_check_command)

    snap = commands.add_parser("kit-snap", help="Snap the location and border vertices of pieces to the grid")
    cli.add_object_arguments(snap)
    snap.add_argument("--vertices", action="store_true", help="Also snap border vertices within kit.tolerance")
    snap.add_argument("--grid", help="Cell size in metres: N or X,Y,Z [kit.grid]")
    snap.add_argument("--tolerance", type=float, help="Metres; only with --vertices [kit.tolerance]")
    _add_common_arguments(snap)
    cli.add_save_argument(snap)
    snap.set_defaults(run=_snap_command)


def _add_value_arguments(parser):
    parser.add_argument("--grid", help="Cell size in metres: N or X,Y,Z [kit.grid]")
    parser.add_argument("--pivot", choices=ORIGINS, help="Where the origin must sit [kit.pivot]")
    parser.add_argument("--tolerance", type=float, help="Metres a coordinate may be off a grid line [kit.tolerance]")


def _add_common_arguments(parser):
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")


def _settings(args, asset):
    return cli.apply_setting_arguments(cli.load_settings(args, asset), args)


def _document(asset, measurements, profile, class_name, args):
    if profile is None:
        return {"asset": asset, "source": cli.SOURCE, "measurements": measurements}
    return profiles.build_report(asset, cli.SOURCE, measurements, profile, class_name, args.target)


def _object(name):
    if name not in bpy.data.objects:
        raise ValueError(f"No object named '{name}' in the file")
    return bpy.data.objects[name]


def _finish(args, documents):
    cli.write_result(documents[0] if len(documents) == 1 else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0


def _check_command(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    neighbours = []
    for text in args.neighbour:
        found = NEIGHBOUR.fullmatch(text)
        if found is None:
            raise ValueError(
                f"--neighbour expects A:SIDE:B or A:SIDE:B@DEGREES with SIDE one of {list(SIDES)}, got '{text}'"
            )
        name_a, side, name_b, rotation = found.groups()
        neighbours.append((name_a, side, name_b, int(rotation or 0)))

    documents = []
    for obj in cli.select_objects(args):
        settings = _settings(args, obj.name)
        measurements = measure_kit_piece(
            obj,
            cli.option(args.grid, settings, "kit", "grid"),
            cli.option(args.tolerance, settings, "kit", "tolerance"),
            cli.option(args.pivot, settings, "kit", "pivot"),
            cli.option(args.border_band, settings, "kit", "border_band"),
        )
        documents.append(_document(obj.name, measurements, profile, args.asset_class, args))
    for name_a, side, name_b, rotation in neighbours:
        settings = _settings(args, name_a)
        texture_size = args.texture_size or settings.get("uv", {}).get("texture_size")
        tolerance = cli.option(args.tolerance, settings, "kit", "tolerance")
        measurements = measure_kit_seam(
            _object(name_a), _object(name_b), side, tolerance, texture_size, rotation
        )
        turned = f"@{rotation}" if rotation else ""
        documents.append(_document(
            f"{name_a}|{side}|{name_b}{turned}", measurements, profile, args.seam_class or args.asset_class, args
        ))
    return _finish(args, documents)


def _snap_command(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        class_name, settings = (
            (args.asset_class, {}) if profile is None
            else profiles.resolve_settings(profile, obj.name, args.asset_class, args.target)
        )
        settings = cli.apply_setting_arguments(settings, args)
        outcome = snap_kit_piece(
            obj,
            cli.option(args.grid, settings, "kit", "grid"),
            cli.option(args.tolerance, settings, "kit", "tolerance") if args.vertices else None,
        )
        documents.append({**_document(obj.name, measure_object(obj), profile, class_name, args), **outcome})
    cli.save_if_asked(args)
    return _finish(args, documents)
