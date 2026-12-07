"""Build the LOD levels of an asset in Blender.

An empty named `<name>` holds the levels as children. Level 0 is the original mesh object, renamed; the empty is
created at its place and takes over its transform, so the world position of everything stays and `measure_object` of
the empty gives the numbers the original had. The other levels are decimated copies of level 0. Nothing about the
levels is built in: the method, the targets, the options to keep seams, sharp edges and boundaries and the name
pattern of the levels (`lod.name`, e.g. `{name}_LOD{index}`) come from arguments or `lod.*` settings
(docs/lod-collision.md).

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
from mathutils import Matrix

from gameart import profile as profiles
from gameart.blender import cli
from gameart.blender.measure import DECIMALS, measure_object

LEVEL_PROPERTY = "gameart_lod_level"
PRESERVE_OPTIONS = ("preserve_uv_seams", "preserve_sharp", "preserve_boundaries")
# Method -> (decimate type of the modifier, keys that can set the target of a level, preserve options it honours).
METHODS = {
    "collapse": ("COLLAPSE", ("ratio", "triangles"), ()),
    "planar": ("DISSOLVE", ("angle",), PRESERVE_OPTIONS),
    "unsubdivide": ("UNSUBDIV", ("iterations",), ()),
}


def level_objects(root):
    """{index: object} of the children of root that carry the level property."""
    return {child[LEVEL_PROPERTY]: child for child in root.children if LEVEL_PROPERTY in child}


def asset_root(obj):
    """The root of the asset an object belongs to: the parent of a level, otherwise the object itself."""
    if LEVEL_PROPERTY in obj and obj.parent is not None:
        return obj.parent
    return obj


def build_lods(obj, levels, method, preserve, name_pattern):
    """Create the levels 1, 2, ... below the asset root and return what was built.

    obj: the mesh object to give levels, or the root of an asset that has level 0 already.
    levels: one dict per level to create, `{"ratio": 0.5}` or `{"triangles": 400}` for `collapse` (a share of the
    triangles of LOD0, or an absolute count), `{"angle": 5}` degrees for `planar`, `{"iterations": 1}` for
    `unsubdivide`. Every level is made from LOD0.
    method: `collapse`, `planar` (dissolve flat faces) or `unsubdivide`.
    preserve: {"preserve_uv_seams", "preserve_sharp", "preserve_boundaries"} as booleans. Only `planar` can honour
    them; `planar` needs all three, the other methods refuse a true value because the Decimate modifier has no
    such option for them (Blender 5.3).
    name_pattern: the names of the levels with `{name}` for the name of the asset root and `{index}` for the level
    (0 for the original mesh), e.g. `{name}_LOD{index}`. It names new levels only; level 0 keeps its name.

    Returns {"root", "method", "levels": [...], "measurements": {...}}; the list has LOD0 first and gives for each
    level the requested target, the triangles and the ratio to LOD0 that were reached, and `measure_object`.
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
        mesh = decimated_mesh(lod0, decimate_type, spec, source_triangles, preserve)
        built.append(_add_level(root, lod0, index, mesh, name_pattern))

    reports = []
    for index, level in enumerate(built):
        measured = measure_object(level, exclude=lod0.children if level is lod0 else ())
        reports.append(
            {
                "name": level.name,
                "index": index,
                "requested": None if index == 0 else specs[index - 1],
                "triangles": measured["triangles"],
                "ratio": round(measured["triangles"] / source_triangles, DECIMALS),
                "measurements": measured,
            }
        )
    return {
        "root": root.name,
        "method": method,
        "levels": reports,
        "measurements": {
            "lod_levels": len(reports),
            "lod_triangles": [report["triangles"] for report in reports],
            "lod_ratios": [report["ratio"] for report in reports],
        },
    }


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
                f"'lod.{key}' is not available for method '{method}'; the Decimate modifier offers it for "
                f"{[name for name, entry in METHODS.items() if key in entry[2]]} only"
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
    parser.add_argument("--ratios", help="Comma separated shares of the triangles of LOD0 for method collapse")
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
        built = build_lods(obj, levels, method, preserve, name_pattern)
        measurements = built["measurements"]
        if profile is None:
            document = {"asset": built["root"], "source": cli.SOURCE, "measurements": measurements}
        else:
            document = profiles.build_report(built["root"], cli.SOURCE, measurements, profile, class_name, args.target)
        documents.append({**document, "method": method, "levels": built["levels"]})
    cli.save_if_asked(args)
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0


def _ratio_levels(text):
    try:
        return [{"ratio": float(part)} for part in text.split(",")]
    except ValueError as error:
        raise ValueError(f"--ratios expects numbers separated by commas, got '{text}'") from error
