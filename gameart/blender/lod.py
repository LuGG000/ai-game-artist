"""Build the LOD levels of an asset in Blender.

An empty named `<name>` holds the levels as children. Level 0 is the original mesh object, renamed; the empty is
created at its place and takes over its transform, so the world position of everything stays and `measure_object` of
the empty gives the numbers the original had. The other levels are decimated copies of level 0. Nothing about the
levels is built in: the method, the targets, the options to keep seams, sharp edges and boundaries and the name
pattern of the levels (`lod.name`, e.g. `{name}_LOD{index}`) come from arguments or `lod.*` settings
(docs/lod-collision.md).

Every level is compared with level 0: how far its surface is from it and how much the base colour differs at the
same place, so a texture that moved on a lower level shows as a number.

The name only names. A level is recognised by the custom property `gameart_lod_level` (its index) that it carries,
so every later command finds the levels without knowing the pattern.

Building again replaces the levels 1 and up and leaves level 0 as it is.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import lod
    lod.build_lods(bpy.data.objects["SM_Crate_01"], [{"ratio": 0.5}], "collapse", {}, "{name}_LOD{index}")

Headless: `run.py -- lod`, see run.py and add_command below.
"""
import argparse
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

from gameart import profile as profiles
from gameart import tools
from gameart.blender import cli, palette, simplify
from gameart.blender.asset import LEVEL_PROPERTY, asset_root, level_objects
from gameart.blender.measure import DECIMALS, measure_object

PRESERVE_OPTIONS = ("preserve_uv_seams", "preserve_sharp", "preserve_boundaries")
MESHOPT = "meshopt"  # The method that runs gltfpack instead of a Decimate modifier.
# Method -> (decimate type of the modifier, keys that can set the target of a level, preserve options it honours).
METHODS = {
    "collapse": ("COLLAPSE", ("ratio", "triangles"), ()),
    "planar": ("DISSOLVE", ("angle",), PRESERVE_OPTIONS),
    "unsubdivide": ("UNSUBDIV", ("iterations",), ()),
    MESHOPT: (None, ("ratio", "triangles"), PRESERVE_OPTIONS),
}
DIFFERENCE_SAMPLES = 20000  # Points on the surface of a level that are compared with level 0, and back.
DIFFERENCE_KEYS = ("surface_distance_max", "base_color_error_mean", "base_color_error_p95")


def build_lods(obj, levels, method, preserve, name_pattern, error_limit=None, gltfpack=None):
    """Create the levels 1, 2, ... below the asset root and return what was built.

    obj: the mesh object to give levels, or the root of an asset that has level 0 already.
    levels: one dict per level to create, `{"ratio": 0.5}` or `{"triangles": 400}` for `collapse` (a share of the
    triangles of LOD0, or an absolute count), `{"angle": 5}` degrees for `planar`, `{"iterations": 1}` for
    `unsubdivide`. Every level is made from LOD0.
    method: `collapse`, `planar` (dissolve flat faces), `unsubdivide`, or `meshopt` (gltfpack; takes the targets
    of `collapse` and keeps the texture in place, see simplify.py).
    preserve: {"preserve_uv_seams", "preserve_sharp", "preserve_boundaries"} as booleans. `planar` and `meshopt`
    honour them and need all three; `collapse` and `unsubdivide` refuse a true value because the Decimate modifier
    has no such option for them (Blender 5.3). `meshopt` has one switch for seams and sharp edges, so the two
    must be equal.
    error_limit, gltfpack: for `meshopt` only, and needed there: the largest error as a share of the size of the
    mesh, and the path of the gltfpack executable.
    name_pattern: the names of the levels with `{name}` for the name of the asset root and `{index}` for the level
    (0 for the original mesh), e.g. `{name}_LOD{index}`. It names new levels only; level 0 keeps its name.

    Returns {"root", "method", "levels": [...], "measurements": {...}}; the list has LOD0 first and gives for each
    level the requested target, the triangles and the ratio to LOD0 that were reached, `measure_object` and
    `difference`, what level_difference found. When the base colour of the asset cannot be read, the result says
    why in `base_color_not_compared` and has no colour numbers.
    """
    decimate_type, target_keys, honoured = _method(method)
    specs = _read_levels(levels, target_keys, method)
    _check_name_pattern(name_pattern)
    _check_preserve(preserve, method, honoured)
    root, lod0 = _find_levels(obj, name_pattern)
    source_triangles = _triangles(lod0)
    if source_triangles == 0:
        raise ValueError(f"'{lod0.name}' has no faces")
    for spec in specs:
        if "triangles" in spec and spec["triangles"] > source_triangles:
            raise ValueError(f"A level asks for {spec['triangles']} triangles, LOD0 has {source_triangles}")

    if root is None:
        root, lod0 = _wrap(obj, name_pattern)
    _remove_generated_levels(root)
    built = [lod0]
    for index, spec in enumerate(specs, start=1):
        if method == MESHOPT:
            mesh = simplify.simplified_mesh(
                lod0, spec.get("ratio", spec.get("triangles", 0) / source_triangles), error_limit,
                preserve["preserve_boundaries"], not preserve["preserve_uv_seams"], gltfpack,
            )
        else:
            mesh = decimated_mesh(lod0, decimate_type, spec, source_triangles, preserve)
        built.append(_add_level(root, lod0, index, mesh, name_pattern))

    reports = []
    not_compared = None
    for index, level in enumerate(built):
        measured = measure_object(level, exclude=lod0.children if level is lod0 else ())
        difference, reason = ({"surface_distance_max": 0.0}, None) if level is lod0 else level_difference(level, lod0)
        not_compared = not_compared or reason
        reports.append(
            {
                "name": level.name,
                "index": index,
                "requested": None if index == 0 else specs[index - 1],
                "triangles": measured["triangles"],
                "ratio": round(measured["triangles"] / source_triangles, DECIMALS),
                "difference": difference,
                "measurements": measured,
            }
        )
    measurements = {
        "lod_levels": len(reports),
        "lod_triangles": [report["triangles"] for report in reports],
        "lod_ratios": [report["ratio"] for report in reports],
    }
    for key in DIFFERENCE_KEYS:
        if all(key in report["difference"] for report in reports[1:]):
            measurements[f"lod_{key}"] = [report["difference"].get(key, 0.0) for report in reports]
    result = {"root": root.name, "method": method, "levels": reports, "measurements": measurements}
    if not_compared:
        result["base_color_not_compared"] = not_compared
    return result


def level_difference(level, lod0):
    """How a level differs from level 0: ({"surface_distance_max", "base_color_error_mean", "_p95"}, reason).

    surface_distance_max: the largest distance in Blender units from a point of one surface to the other surface,
    looked at from both sides, so a part that is gone counts too.
    base_color_error_mean, base_color_error_p95: points spread evenly over the level have a base colour; the
    nearest point of level 0 has one too. Their distance in sRGB (0..255 per channel) is the error: its mean and
    the value 95 % of the surface stays below. Lighting and the normal map play no part.
    The colour numbers are left out, and the reason is returned, when a base colour cannot be read (no material,
    or a colour that is neither a constant nor an image).
    """
    try:
        surface, reference = (palette.surface_triangles([obj]) for obj in (level, lod0))
        reason = None
    except ValueError as error:
        surface, reference = (palette.surface_triangles([obj], colours=False) for obj in (level, lod0))
        reason = str(error)
    positions, _, colours = palette.sample_surface(*surface, DIFFERENCE_SAMPLES)
    tree = palette.surface_tree(reference[0])
    hits = [tree.find_nearest(Vector(position)) for position in positions]
    back_tree = palette.surface_tree(surface[0])
    back = palette.sample_surface(*reference, DIFFERENCE_SAMPLES)[0]
    distance = max(
        max(hit[3] for hit in hits), max(back_tree.find_nearest(Vector(position))[3] for position in back)
    )
    difference = {"surface_distance_max": round(distance, DECIMALS)}
    if reason is None:
        corners, uvs, source_of_triangle, sources = reference
        triangle = np.array([hit[2] for hit in hits])
        weights = _barycentric(corners[triangle], np.array([hit[0] for hit in hits]))
        expected = palette.base_colours(
            sources, source_of_triangle[triangle], np.einsum("ij,ijk->ik", weights, uvs[triangle])
        )
        error = np.linalg.norm(colours - expected, axis=1)
        difference["base_color_error_mean"] = round(float(error.mean()), DECIMALS)
        difference["base_color_error_p95"] = round(float(np.percentile(error, 95)), DECIMALS)
    return difference, reason


def _barycentric(triangles, points):
    """Weights of the three corners of each triangle at a point in its plane; a triangle without area gives 1, 0, 0."""
    origin = triangles[:, 0]
    first, second, offset = triangles[:, 1] - origin, triangles[:, 2] - origin, points - origin
    d00, d01, d11 = (first * first).sum(1), (first * second).sum(1), (second * second).sum(1)
    d20, d21 = (offset * first).sum(1), (offset * second).sum(1)
    denominator = d00 * d11 - d01 * d01
    flat = denominator <= 0
    denominator = np.where(flat, 1.0, denominator)
    v = np.where(flat, 0.0, (d11 * d20 - d01 * d21) / denominator)
    w = np.where(flat, 0.0, (d00 * d21 - d01 * d20) / denominator)
    return np.stack([1.0 - v - w, v, w], axis=1)


def _method(method):
    if method not in METHODS:
        raise ValueError(f"Setting 'lod.method' is {method!r}; allowed are {list(METHODS)}")
    return METHODS[method]


def _read_levels(levels, target_keys, method):
    if not isinstance(levels, list) or not levels:
        raise ValueError(f"The levels must be a list with at least one entry, not {levels!r}")
    for spec in levels:
        if not isinstance(spec, dict) or len(spec) != 1 or next(iter(spec)) not in target_keys:
            raise ValueError(f"A level for method '{method}' is one of {list(target_keys)}, not {spec!r}")
        key, value = next(iter(spec.items()))
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"The level target '{key}' must be a positive number, not {value!r}")
        if key == "ratio" and value > 1:
            raise ValueError(f"The level target 'ratio' must not exceed 1, not {value!r}")
        if key in ("triangles", "iterations") and value != int(value):
            raise ValueError(f"The level target '{key}' must be a whole number, not {value!r}")
    return levels


def _check_preserve(preserve, method, honoured):
    for key in PRESERVE_OPTIONS:
        if key in honoured and not isinstance(preserve.get(key), bool):
            raise ValueError(f"Setting 'lod.{key}' is not set; method '{method}' needs it as true or false")
        if key not in honoured and preserve.get(key):
            raise ValueError(
                f"'lod.{key}' is not available for method '{method}'; it is offered for "
                f"{[name for name, entry in METHODS.items() if key in entry[2]]} only"
            )
    if method == MESHOPT and preserve["preserve_uv_seams"] != preserve["preserve_sharp"]:
        raise ValueError(
            "Method 'meshopt' has one switch for UV seams and sharp edges; set 'lod.preserve_uv_seams' and "
            "'lod.preserve_sharp' to the same value"
        )


def _check_name_pattern(name_pattern):
    """Refuse a pattern that does not give every level its own name."""
    try:
        names = [name_pattern.format(name="asset", index=index) for index in (0, 1)]
    except (AttributeError, KeyError, IndexError, ValueError) as error:
        raise ValueError(
            f"Setting 'lod.name' is {name_pattern!r}; it must be a pattern with {{name}} and {{index}}"
        ) from error
    if names[0] == names[1]:
        raise ValueError(f"Setting 'lod.name' is {name_pattern!r}; it must contain {{index}} to name every level apart")


def _level_name(name_pattern, root_name, index):
    return name_pattern.format(name=root_name, index=index)


def _find_levels(obj, name_pattern):
    """Return (root, LOD0) of an asset that has levels, or (None, obj) for a plain mesh object."""
    root = asset_root(obj)
    lod0 = level_objects(root).get(0)
    if lod0 is not None:
        return root, lod0
    if obj.type != "MESH":
        raise ValueError(f"'{obj.name}' has no level 0 and is not a mesh object")
    name = _level_name(name_pattern, obj.name, 0)
    if name in bpy.data.objects:
        raise ValueError(f"An object named '{name}' exists already and is not a level of '{obj.name}'")
    return None, obj


def _wrap(obj, name_pattern):
    """Rename obj to the name of level 0 and put it below a new empty `<name>` that has obj's transform and parent."""
    name = obj.name
    obj.name = _level_name(name_pattern, name, 0)
    obj[LEVEL_PROPERTY] = 0
    root = bpy.data.objects.new(name, None)
    for collection in obj.users_collection:
        collection.objects.link(root)
    root.parent = obj.parent
    root.matrix_parent_inverse = obj.matrix_parent_inverse.copy()
    root.matrix_basis = obj.matrix_basis.copy()
    obj.parent = root
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = Matrix.Identity(4)
    return root, obj


def _remove_generated_levels(root):
    for index, level in level_objects(root).items():
        if index > 0:
            mesh = level.data
            bpy.data.objects.remove(level)
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)


def _triangles(obj):
    """Triangles of the evaluated mesh of one object."""
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    try:
        return sum(len(polygon.vertices) - 2 for polygon in mesh.polygons)
    finally:
        bpy.data.meshes.remove(mesh)


def decimated_mesh(source, decimate_type, spec, source_triangles, preserve):
    """A new mesh: the evaluated mesh of source with one Decimate modifier added after its own modifiers.

    spec is one level as in build_lods; source_triangles turns a `triangles` target into a ratio.
    """
    temporary = source.copy()  # shares the mesh and does not copy the children
    bpy.context.scene.collection.objects.link(temporary)
    try:
        modifier = temporary.modifiers.new("Decimate", "DECIMATE")
        modifier.decimate_type = decimate_type
        if "ratio" in spec:
            modifier.ratio = spec["ratio"]
        elif "triangles" in spec:
            modifier.ratio = spec["triangles"] / source_triangles
        elif "angle" in spec:
            modifier.angle_limit = math.radians(spec["angle"])
            modifier.use_dissolve_boundaries = not preserve["preserve_boundaries"]
            modifier.delimit = (
                ({"SEAM", "UV"} if preserve["preserve_uv_seams"] else set())
                | ({"SHARP"} if preserve["preserve_sharp"] else set())
            )
        else:
            modifier.iterations = int(spec["iterations"])
        depsgraph = bpy.context.evaluated_depsgraph_get()
        return bpy.data.meshes.new_from_object(
            temporary.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph
        )
    finally:
        bpy.data.objects.remove(temporary)


def _add_level(root, lod0, index, mesh, name_pattern):
    name = _level_name(name_pattern, root.name, index)
    if name in bpy.data.objects:
        raise ValueError(f"An object named '{name}' exists already and is not a level of '{root.name}'")
    mesh.name = name
    level = bpy.data.objects.new(name, mesh)
    level[LEVEL_PROPERTY] = index
    for collection in lod0.users_collection:
        collection.objects.link(level)
    level.parent = root
    level.matrix_parent_inverse = lod0.matrix_parent_inverse.copy()
    level.matrix_basis = lod0.matrix_basis.copy()
    return level


def add_command(commands):
    """Register `lod`: build LOD levels and report what was reached.

    One --object gives one JSON object; several --object or --all-meshes give a JSON array.
    """
    parser = commands.add_parser("lod", help="Build LOD levels below the asset root and measure them")
    cli.add_object_arguments(parser)
    parser.add_argument(
        "--ratios", help="Comma separated shares of the triangles of LOD0 for the methods collapse and meshopt"
    )
    parser.add_argument(
        "--error-limit", type=float,
        help="meshopt: largest error as a share of the size of the mesh, above 0 and at most 1 [lod.error_limit]",
    )
    parser.add_argument(
        "--gltfpack", type=cli.path_argument,
        help="meshopt: gltfpack executable; default: the machine file (python -m gameart tools)",
    )
    parser.add_argument("--method", choices=list(METHODS), help="How the levels are made; default: lod.method")
    parser.add_argument(
        "--name-pattern", help="Names of the levels, with {name} and {index}, e.g. {name}_LOD{index}; default: lod.name"
    )
    for key in PRESERVE_OPTIONS:
        parser.add_argument(
            f"--{key.replace('_', '-')}", dest=key, action=argparse.BooleanOptionalAction,
            help=f"Value of lod.{key}; wins over the profile",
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
        root = asset_root(obj)
        class_name, settings = (
            (args.asset_class, {}) if profile is None
            else profiles.resolve_settings(profile, root.name, args.asset_class, args.target)
        )
        settings = cli.apply_setting_arguments(settings, args)
        method = cli.option(args.method, settings, "lod", "method")
        name_pattern = cli.option(args.name_pattern, settings, "lod", "name")
        levels = _ratio_levels(args.ratios) if args.ratios else profiles.require_setting(settings, "lod", "levels")
        preserve = {
            key: getattr(args, key) if getattr(args, key) is not None else settings.get("lod", {}).get(key)
            for key in PRESERVE_OPTIONS
        }
        error_limit = gltfpack = None
        if method == MESHOPT:
            error_limit = cli.option(args.error_limit, settings, "lod", "error_limit")
            gltfpack = args.gltfpack or tools.load_machine().get("gltfpack")
        built = build_lods(obj, levels, method, preserve, name_pattern, error_limit, gltfpack)
        measurements = built["measurements"]
        if profile is None:
            document = {"asset": built["root"], "source": cli.SOURCE, "measurements": measurements}
        else:
            document = profiles.build_report(built["root"], cli.SOURCE, measurements, profile, class_name, args.target)
        document = {**document, "method": method, "levels": built["levels"]}
        if "base_color_not_compared" in built:
            document["base_color_not_compared"] = built["base_color_not_compared"]
        documents.append(document)
    cli.save_if_asked(args)
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0


def _ratio_levels(text):
    try:
        return [{"ratio": float(part)} for part in text.split(",")]
    except ValueError as error:
        raise ValueError(f"--ratios expects numbers separated by commas, got '{text}'") from error
