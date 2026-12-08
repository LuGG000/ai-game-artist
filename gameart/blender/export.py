"""Export an asset from Blender to glTF or FBX and check the file against its source.

An asset is an object with its children: LOD levels, collision meshes and sockets travel with their root. Every
value of the export comes from `export.*` settings of the art profile or from a `--set` argument (docs/export.md);
a value that is neither is an error. The only constant here is the measuring tolerance of the comparison.

The check measures the exported file independently of the exporter: a glTF is read with gameart.gltf, and every
file is imported again into a temporary scene and measured like the source. The ids and values are compared as
numbers; nothing here decides whether a vertex count or a triangle budget is acceptable.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import export
    export.export_asset(bpy.data.objects["SM_Crate_01"], r"C:/out/SM_Crate_01.glb", settings)

Headless: `run.py -- export`, see run.py and add_command below.
"""
import argparse
import re
import sys
from contextlib import contextmanager
from pathlib import Path

import bmesh
import bpy

from gameart import gltf
from gameart import profile as profiles
from gameart.blender import cli
from gameart.blender.measure import DECIMALS, measure_object

BOUNDS_TOLERANCE = 1e-4  # Metres; coordinates are stored as float32, so a file differs from Blender by less.
TEMPORARY_SCENE = "gameart_export_check"
FORMATS = {"GLB": ".glb", "GLTF_SEPARATE": ".gltf", "FBX": ".fbx"}
SELECTIONS = ("object_and_children",)
FBX_ENUMS = ("axis_forward", "axis_up", "mesh_smooth_type")
SKIN_OPTIONS = ("skinning", "deform_bones_only", "animations", "rest_position")  # Needed for armatures, glTF only.
BLENDER_SUFFIX = re.compile(r"\.\d{3}$")  # Blender renames an imported datablock whose name exists already.
DELTAS = {  # Check id -> measurement id; a delta is the largest absolute difference of its checks.
    "triangles": "export_triangles_delta",
    "materials": "export_materials_delta",
    "bounds_x": "export_bounds_max_delta",
    "bounds_y": "export_bounds_max_delta",
    "bounds_z": "export_bounds_max_delta",
    "pivot_to_lowest_point": "export_pivot_delta",
    "uv_sets_max": "export_uv_layers_delta",
    "uv_layers": "export_uv_layers_delta",
}


def export_asset(obj_or_objects, path, settings):
    """Export an object with its children, or several objects, to one file; return the file and the objects in it.

    settings: a dict with the `export` group of docs/settings.md. Every key the format needs must be present.
    Only the selection is exported, and only from the active scene. Children in an excluded collection are left
    out. With `triangulate` the exporter gets temporary triangulated copies of the meshes, so the engine sees the
    triangles that the measurement counts. The selection, the active object and the mode are restored.
    """
    roots = [obj_or_objects] if isinstance(obj_or_objects, bpy.types.Object) else list(obj_or_objects)
    options, _, objects = _read_asset_options(roots, settings)
    meshes = [obj for obj in objects if obj.type == "MESH"]
    if not meshes:
        raise ValueError(f"Nothing to export: {[root.name for root in roots]} has no mesh geometry")
    path = Path(path)
    if path.suffix.lower() != FORMATS[options["format"]]:
        raise ValueError(f"Format {options['format']} writes '{FORMATS[options['format']]}' files, not '{path.name}'")
    path.parent.mkdir(parents=True, exist_ok=True)

    view_layer = bpy.context.view_layer
    with cli.restored_selection(), _triangulated_copies(meshes, options):
        for obj in view_layer.objects:
            obj.select_set(False)
        for obj in objects:
            if obj.name not in view_layer.objects:
                raise ValueError(f"Object '{obj.name}' is not in the active scene")
            obj.select_set(True)
        view_layer.objects.active = roots[0]
        _run_exporter(path, options)
    return {"path": str(path), "objects": [obj.name for obj in objects]}


def verify_export(root, path, settings):
    """Compare an exported file with its source object.

    Returns {"verified": bool, "export_checks": [...], "vertices": {...}}. Each check is
    {"id", "reader", "source", "exported", "equal"}; the reader is "gltf" (gameart.gltf reads the file) or
    "blender" (the file is imported into a temporary scene and measured like the source). Triangles, material
    count and names, the size per axis, the height of the lowest point above the origin and the UV layers must
    be equal. Vertex counts are only reported, because seams split vertices. The temporary scene and
    everything it imported are removed again.

    A skinned asset is measured in the rest pose when `export.rest_position` is set, the source and the file
    that is read back alike, also when the file holds animations. A glTF also gets the
    checks `skins` and `joints` (the armatures, and their bones or only their deform bones, against the skins and
    joints of the file) and, without `export.animations`, `animations` equal to 0.

    With a glTF that is not Y-up the pivot is not compared: gameart.gltf measures the height along glTF Y.
    """
    options, excluded, objects = _read_asset_options([root], settings)
    with _rest_pose(objects, options):
        source = measure_object(root, exclude=excluded)
    uv_layers_max = max(len(obj.data.uv_layers) for obj in objects if obj.type == "MESH")
    gltf_format = options["format"] != "FBX"
    y_up = options.get("y_up", True)
    checks = []
    vertices = {"source": source["vertices"]}

    if gltf_format:
        exported = gltf.measure(path)["measurements"]
        file_size = _swap_y_z(_sizes(source)) if y_up else _sizes(source)
        _compare(checks, "gltf", "triangles", source["triangles"], exported["triangles"])
        _compare(checks, "gltf", "materials", source["materials"], exported["materials"])
        _compare(checks, "gltf", "material_names", sorted(source["material_names"]), sorted(exported["material_names"]))
        for axis, size in zip("xyz", file_size):
            _compare(checks, "gltf", f"bounds_{axis}", size, exported.get(f"bounds_{axis}"), BOUNDS_TOLERANCE)
        if y_up:
            _compare(
                checks, "gltf", "pivot_to_lowest_point", source["pivot_to_lowest_point"],
                exported.get("pivot_to_lowest_point"), BOUNDS_TOLERANCE,
            )
        _compare(checks, "gltf", "uv_sets_max", uv_layers_max, exported["uv_sets_max"])
        vertices["gltf"] = exported["vertices"]
        if "skin" in options:
            _compare_skins(checks, objects, options["skin"], gltf.read_gltf(path))

    with _imported(path, options) as (roots, scene):
        if len(roots) != 1:
            _compare(checks, "blender", "top_level_objects", 1, len(roots))
        else:
            # A file with animations comes back posed by one of them; it is measured as the source was.
            with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]),                     _rest_pose(list(scene.objects), options):
                imported = measure_object(roots[0])
            blender_size = _swap_y_z(_sizes(source)) if gltf_format and not y_up else _sizes(source)
            _compare(checks, "blender", "triangles", source["triangles"], imported["triangles"])
            _compare(checks, "blender", "materials", source["materials"], imported["materials"])
            _compare(
                checks, "blender", "material_names", sorted(source["material_names"]),
                sorted(BLENDER_SUFFIX.sub("", name) for name in imported["material_names"]),
            )
            for axis, size in zip("xyz", blender_size):
                _compare(checks, "blender", f"bounds_{axis}", size, imported[f"bounds_{axis}"], BOUNDS_TOLERANCE)
            if y_up:
                _compare(
                    checks, "blender", "pivot_to_lowest_point", source["pivot_to_lowest_point"],
                    imported["pivot_to_lowest_point"], BOUNDS_TOLERANCE,
                )
            _compare(checks, "blender", "uv_layers", source["uv_layers"], imported["uv_layers"])
            vertices["reimported"] = imported["vertices"]
    return {"verified": all(check["equal"] for check in checks), "export_checks": checks, "vertices": vertices}


def export_measurements(checks):
    """Measurement ids of the checks: the deltas between source and file and the number of failed checks."""
    measurements = {"export_checks_failed": sum(not check["equal"] for check in checks)}
    for check in checks:
        measurement = DELTAS.get(check["id"])
        if measurement is not None and check["exported"] is not None:
            delta = round(abs(check["exported"] - check["source"]), DECIMALS)
            measurements[measurement] = max(delta, measurements.get(measurement, 0))
    return measurements


def _setting(settings, *path):
    return profiles.require_setting(settings, "export", *path)


def _flag(settings, *path):
    value = _setting(settings, *path)
    if not isinstance(value, bool):
        raise ValueError(f"Setting 'export.{'.'.join(path)}' must be true or false, not {value!r}")
    return value


def _choice(settings, path, allowed):
    value = _setting(settings, *path)
    if value not in allowed:
        raise ValueError(f"Setting 'export.{'.'.join(path)}' is {value!r}; allowed are {list(allowed)}")
    return value


def _operator_ids(operator, prop):
    return [item.identifier for item in operator.get_rna_type().properties[prop].enum_items]


def _read_asset_options(roots, settings):
    """Return (options, excluded objects, objects of the asset); a skinned asset also needs the `skin` options."""
    options = _read_options(settings)
    excluded = _excluded_objects(options["exclude_collections"])
    objects = list(dict.fromkeys(obj for root in roots for obj in _asset_objects(root, excluded)))
    if any(obj.type == "ARMATURE" or any(modifier.type == "ARMATURE" for modifier in obj.modifiers) for obj in objects):
        if options["format"] == "FBX":
            raise ValueError("A skinned asset is exported to glTF only; the FBX export of armatures is not supported")
        options["skin"] = {key: _flag(settings, key) for key in SKIN_OPTIONS}
    return options, excluded, objects


def _read_options(settings):
    """Validate the `export` settings and return the values the format needs."""
    options = {
        "format": _choice(settings, ("format",), FORMATS),
        "apply_modifiers": _flag(settings, "apply_modifiers"),
        "tangents": _flag(settings, "tangents"),
        "triangulate": _flag(settings, "triangulate"),
        "vertex_colors": _flag(settings, "vertex_colors"),
        "selection": _choice(settings, ("selection",), SELECTIONS),
    }
    names = _setting(settings, "exclude_collections")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError(f"Setting 'export.exclude_collections' must be a list of collection names, not {names!r}")
    options["exclude_collections"] = names

    if options["format"] == "FBX":
        fbx = {key: _choice(settings, ("fbx", key), _operator_ids(bpy.ops.export_scene.fbx, key)) for key in FBX_ENUMS}
        fbx["global_scale"] = _setting(settings, "fbx", "global_scale")
        if isinstance(fbx["global_scale"], bool) or not isinstance(fbx["global_scale"], (int, float)):
            raise ValueError(f"Setting 'export.fbx.global_scale' must be a number, not {fbx['global_scale']!r}")
        fbx["apply_unit_scale"] = _flag(settings, "fbx", "apply_unit_scale")
        fbx["colors_type"] = (
            _choice(settings, ("fbx", "colors_type"), _operator_ids(bpy.ops.export_scene.fbx, "colors_type"))
            if options["vertex_colors"] else "NONE"
        )
        options["fbx"] = fbx
    else:
        options["y_up"] = _flag(settings, "y_up")
        options["image_format"] = _choice(
            settings, ("image_format",), _operator_ids(bpy.ops.export_scene.gltf, "export_image_format")
        )
    return options


def _excluded_objects(collection_names):
    """Objects in a collection of that name, or in a collection inside it; a name the file lacks excludes nothing."""
    return {
        obj for name in collection_names if name in bpy.data.collections
        for obj in bpy.data.collections[name].all_objects
    }


def _asset_objects(root, excluded):
    """The root and its children, recursively, without the excluded objects and what hangs below them."""
    if root in excluded:
        raise ValueError(f"Object '{root.name}' is in an excluded collection")
    objects = [root]
    for child in root.children:
        if child not in excluded:
            objects += _asset_objects(child, excluded)
    return objects


@contextmanager
def _triangulated_copies(meshes, options):
    """While active, every mesh object holds a triangulated copy of its mesh, if the settings ask for it.

    The copy has the modifiers applied when `apply_modifiers` is set, so the exporter must not apply them again;
    Armature modifiers are left out, as the exporter leaves them out. The original meshes are put back and the
    copies are removed afterwards.
    """
    if not options["triangulate"]:
        yield
        return
    # The exporter skins the mesh itself, so a copy must not be deformed by the armature already.
    armature_modifiers = [
        modifier for obj in meshes for modifier in obj.modifiers
        if modifier.type == "ARMATURE" and modifier.show_viewport
    ]
    for modifier in armature_modifiers:
        modifier.show_viewport = False
    depsgraph = bpy.context.evaluated_depsgraph_get()
    originals = {}
    try:
        for obj in meshes:
            if options["apply_modifiers"]:
                copy = bpy.data.meshes.new_from_object(
                    obj.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph
                )
            else:
                copy = obj.data.copy()
            originals[obj] = obj.data
            obj.data = copy
            bm = bmesh.new()
            bm.from_mesh(copy)
            bmesh.ops.triangulate(bm, faces=bm.faces[:])
            bm.to_mesh(copy)
            bm.free()
        yield
    finally:
        for obj, original in originals.items():
            copy = obj.data
            obj.data = original
            bpy.data.meshes.remove(copy)
        for modifier in armature_modifiers:
            modifier.show_viewport = True


def _run_exporter(path, options):
    """Call the exporter on the selection."""
    exporter_applies = options["apply_modifiers"] and not options["triangulate"]
    if options["format"] == "FBX":
        bpy.ops.export_scene.fbx(
            filepath=str(path), use_selection=True, use_mesh_modifiers=exporter_applies,
            use_tspace=options["tangents"], **options["fbx"],
        )
        return
    skin = options.get("skin")
    skin_arguments = {} if skin is None else {
        "export_skins": skin["skinning"], "export_def_bones": skin["deform_bones_only"],
        "export_animations": skin["animations"], "export_rest_position_armature": skin["rest_position"],
    }
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format=options["format"], use_active_scene=True, use_selection=True,
        export_apply=exporter_applies, export_tangents=options["tangents"], export_yup=options["y_up"],
        export_image_format=options["image_format"],
        export_vertex_color="ACTIVE" if options["vertex_colors"] else "NONE", **skin_arguments,
    )


@contextmanager
def _imported(path, options):
    """Import the file into a temporary scene; yield its top-level objects and the scene, remove it all afterwards."""
    before = set(bpy.data.user_map())
    window = bpy.context.window
    window_scene = window.scene if window else None  # the glTF importer switches the window to the scene of an armature
    scene = bpy.data.scenes.new(TEMPORARY_SCENE)
    try:
        with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            if options["format"] == "FBX":
                fbx = options["fbx"]
                bpy.ops.import_scene.fbx(
                    filepath=str(path), axis_forward=fbx["axis_forward"], axis_up=fbx["axis_up"],
                    global_scale=1.0 / fbx["global_scale"],
                )
            else:
                # The importer's bone shape is only for display and needs an active object the temporary scene lacks.
                bpy.ops.import_scene.gltf(filepath=str(path), disable_bone_shape=True)
        yield [obj for obj in scene.objects if obj.parent is None], scene
    finally:
        if window:
            window.scene = window_scene
        bpy.data.batch_remove(set(bpy.data.user_map()) - before)


@contextmanager
def _rest_pose(objects, options):
    """While active, the armatures of the asset are in rest pose if the settings export the rest position."""
    wanted = options.get("skin", {}).get("rest_position")
    armatures = [obj.data for obj in objects if obj.type == "ARMATURE"] if wanted else []
    found = [(armature, armature.pose_position) for armature in armatures]
    for armature in armatures:
        armature.pose_position = "REST"
    try:
        yield
    finally:
        for armature, position in found:
            armature.pose_position = position


def _compare_skins(checks, objects, skin, document):
    """Compare the armatures and bones of the asset with the skins and joints of a glTF document."""
    armatures = [obj for obj in objects if obj.type == "ARMATURE"]
    bones = [
        bone for armature in armatures for bone in armature.data.bones
        if bone.use_deform or not skin["deform_bones_only"]
    ]
    skins = document.get("skins", [])
    joints = sum(len(entry["joints"]) for entry in skins)
    _compare(checks, "gltf", "skins", len(armatures) if skin["skinning"] else 0, len(skins))
    _compare(checks, "gltf", "joints", len(bones) if skin["skinning"] else 0, joints)
    if not skin["animations"]:
        _compare(checks, "gltf", "animations", 0, len(document.get("animations", [])))


def _sizes(measurements):
    return [measurements["bounds_x"], measurements["bounds_y"], measurements["bounds_z"]]


def _swap_y_z(sizes):
    """Sizes along Blender's axes as they are along the axes of a file with Y up: Blender Z becomes file Y."""
    x, y, z = sizes
    return [x, z, y]


def _compare(checks, reader, check_id, source, exported, tolerance=0.0):
    numeric = isinstance(source, (int, float)) and isinstance(exported, (int, float))
    equal = abs(source - exported) <= tolerance if numeric else source == exported
    checks.append(
        {
            "id": check_id,
            "reader": reader,
            "source": round(source, DECIMALS) if isinstance(source, float) else source,
            "exported": round(exported, DECIMALS) if isinstance(exported, float) else exported,
            "equal": bool(equal),
        }
    )


def add_command(commands):
    """Register `export`: one file per asset, checked against the source unless --no-verify.

    An asset is an object named by --object, a mesh object without parent for --all-meshes, or every object
    without parent in the collection of --collection. One --object gives one JSON object, anything else an array.
    """
    parser = commands.add_parser("export", help="Export assets to files and check the files against the source")
    cli.add_object_arguments(parser)
    parser.add_argument("--collection", help="Export every object without parent in this collection as one asset")
    parser.add_argument(
        "--output-dir", required=True, type=cli.path_argument, help="Directory the files are written to"
    )
    parser.add_argument(
        "--verify", action=argparse.BooleanOptionalAction,
        help="Check the file against the source; default: on for glTF, off for FBX",
    )
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _run_command(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    plans = _plan_exports(args, profile)
    documents = []
    for obj, class_name, settings, path in plans:
        result = export_asset(obj, path, settings)
        verify = args.verify if args.verify is not None else settings["export"]["format"] != "FBX"
        verification = verify_export(obj, path, settings) if verify else {"verified": None, "export_checks": []}
        measurements = export_measurements(verification["export_checks"]) if verify else {}
        if profile is None:
            document = {"asset": obj.name, "source": cli.SOURCE, "measurements": measurements}
        else:
            document = profiles.build_report(obj.name, cli.SOURCE, measurements, profile, class_name, args.target)
        documents.append(
            {**document, "path": result["path"], "format": settings["export"]["format"], **verification}
        )
    cli.write_result(documents[0] if cli.single_object(args) and not args.collection else documents, args.output)
    failed = any(document["verified"] is False or document.get("passed") is False for document in documents)
    return cli.EXIT_FAILED if failed else 0


def _plan_exports(args, profile):
    """Resolve settings and the target file of every asset before anything is written."""
    output_dir = Path(args.output_dir)
    plans = []
    for obj in _select_assets(args):
        if profile is None:
            class_name, settings = args.asset_class, {}
        else:
            class_name, settings = profiles.resolve_settings(profile, obj.name, args.asset_class, args.target)
        settings = cli.apply_setting_arguments(settings, args)
        options = _read_options(settings)
        excluded = _excluded_objects(options["exclude_collections"])
        if obj in excluded:
            print(f"skipped '{obj.name}': it is in an excluded collection", file=sys.stderr)
            continue
        _read_asset_options([obj], settings)  # a skinned asset needs its settings before anything is written
        plans.append((obj, class_name, settings, output_dir / _relative_path(settings, obj.name, class_name)))
    if not plans:
        raise ValueError("Every selected object is in an excluded collection")
    paths = [plan[3] for plan in plans]
    duplicates = sorted({str(path) for path in paths if paths.count(path) > 1})
    if duplicates:
        raise ValueError(f"Several assets would be written to the same file: {duplicates}")
    return plans


def _select_assets(args):
    objects = cli.select_objects(args) if args.object or args.all_meshes else []
    if args.collection:
        if args.collection not in bpy.data.collections:
            raise ValueError(f"No collection named '{args.collection}' in the file")
        objects += sorted(
            (obj for obj in bpy.data.collections[args.collection].all_objects if obj.parent is None),
            key=lambda obj: obj.name,
        )
    if not objects:
        raise ValueError("Name an object with --object, use --all-meshes or name a --collection with objects")
    return list(dict.fromkeys(objects))


def _relative_path(settings, name, class_name):
    names = {"name": name, "class": class_name}
    parts = []
    for key in ("directory", "file_name"):
        pattern = _setting(settings, key)
        if "{class}" in pattern and class_name is None:
            raise ValueError(f"Setting 'export.{key}' uses {{class}}; pass --class or --profile")
        parts.append(pattern.format(**names))
    if Path(parts[0]).is_absolute():
        raise ValueError(f"Setting 'export.directory' must be relative to --output-dir, not '{parts[0]}'")
    return Path(*parts)
