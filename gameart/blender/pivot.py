"""Move the origin of an object and apply its transforms in Blender, without moving anything in the world.

Both change the object's own transform and compensate in its mesh and in its children, so every vertex and every
child stays where it is in world space. The result is verified with `pivot_to_lowest_point` and
`pivot_to_center_xy` of `measure_object`. Positions are in scene units (metres at unit scale 1).

A mesh that other objects share cannot be changed here: make it single-user first. A modifier that works around
the origin (Mirror, Array with an object offset) moves with the origin; `world_bounds_shift` shows it.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import pivot
    pivot.set_pivot(bpy.data.objects["SM_Crate_01"], "base_center")

Headless: `run.py -- pivot` and `run.py -- apply-transforms`, see run.py and add_command below.
"""
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from gameart import profile as profiles
from gameart.blender import cli
from gameart.blender.measure import DECIMALS, measure_object

ORIGINS = ("base_center", "center", "bounds_min")


def set_pivot(obj, origin):
    """Move the origin of obj, with its mesh and children staying in place; return the new origin and the shift.

    origin: `base_center` (centre of the world bounding box, at its lowest height), `center` (centre of the box),
    `bounds_min` (the minimum corner of the box) or an explicit world position as three numbers. The box is that
    of the evaluated meshes of obj and its children.

    Returns {"origin": [x, y, z], "world_bounds_shift": number}: the new origin in world space and the largest
    change of any side of the world bounding box, which is 0 unless a modifier depends on the origin.
    """
    origin = _read_origin(origin)
    bpy.context.view_layer.update()
    before = _world_bounds(obj)
    if isinstance(origin, str):
        if before is None:
            raise ValueError(f"'{obj.name}' has no mesh geometry to take the {origin} from")
        low, high = before
        target = {"base_center": (*(low + high)[:2] / 2, low[2]), "center": tuple((low + high) / 2),
                  "bounds_min": tuple(low)}[origin]
    else:
        target = origin

    world = obj.matrix_world.copy()
    world.translation = Vector(target)
    parent_frame = obj.matrix_world @ obj.matrix_basis.inverted()
    _rebase(obj, parent_frame.inverted() @ world)

    bpy.context.view_layer.update()
    after = _world_bounds(obj)
    shift = 0.0 if before is None else float(np.abs(np.array(after) - np.array(before)).max())
    return {"origin": [round(float(value), DECIMALS) for value in target], "world_bounds_shift": round(shift, DECIMALS)}


def apply_transforms(obj, location=False, rotation=False, scale=False):
    """Bake the chosen parts of the object's transform into its mesh; the parts left out stay as they are.

    An applied part becomes the identity (location 0, no rotation, scale 1) while the mesh and the children keep
    their world positions. A negative scale flips the faces so that the normals stay outside.
    """
    bpy.context.view_layer.update()
    translation, rotation_part, scale_part = obj.matrix_basis.decompose()
    basis = (
        Matrix.Translation(Vector() if location else translation)
        @ (Quaternion() if rotation else rotation_part).to_matrix().to_4x4()
        @ Matrix.Diagonal((*(Vector((1.0, 1.0, 1.0)) if scale else scale_part), 1.0))
    )
    _rebase(obj, basis)


def _read_origin(origin):
    if isinstance(origin, str) and origin in ORIGINS:
        return origin
    parts = origin.split(",") if isinstance(origin, str) else origin
    try:
        position = tuple(float(part) for part in parts)
    except (TypeError, ValueError):
        position = ()
    if len(position) != 3:
        raise ValueError(f"The origin must be one of {list(ORIGINS)} or three numbers x,y,z, not {origin!r}")
    return position


def _rebase(obj, new_basis):
    """Give obj a new local transform and compensate so that its mesh and its children keep their world place."""
    delta = new_basis.inverted() @ obj.matrix_basis
    if obj.type == "MESH":
        if obj.data.users > 1:
            raise ValueError(f"The mesh of '{obj.name}' is shared by {obj.data.users} objects; make it single-user")
        obj.data.transform(delta, shape_keys=True)
        if delta.determinant() < 0:
            obj.data.flip_normals()
    for child in obj.children:
        child.matrix_parent_inverse = delta @ child.matrix_parent_inverse
    obj.matrix_basis = new_basis


def _world_bounds(obj):
    """(minimum, maximum) of the world-space vertices of the evaluated meshes of obj and its children, or None."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points = []
    for part in (obj, *obj.children_recursive):
        if part.type != "MESH":
            continue
        mesh = bpy.data.meshes.new_from_object(part.evaluated_get(depsgraph))
        try:
            local = np.empty(len(mesh.vertices) * 3)
            mesh.vertices.foreach_get("co", local)
        finally:
            bpy.data.meshes.remove(mesh)
        world = np.array(part.matrix_world)
        points.append(local.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3])
    if not points or not sum(len(chunk) for chunk in points):
        return None
    points = np.concatenate(points)
    return points.min(axis=0), points.max(axis=0)


def add_command(commands):
    """Register `pivot` and `apply-transforms`; both report the measurements of the object afterwards.

    One --object gives one JSON object; several --object or --all-meshes give a JSON array.
    """
    pivot = commands.add_parser("pivot", help="Move the origin without moving the geometry")
    cli.add_object_arguments(pivot)
    pivot.add_argument("--origin", help=f"{', '.join(ORIGINS)} or x,y,z in world space; default: pivot.origin")
    _add_common_arguments(pivot)
    pivot.set_defaults(run=lambda args: _run_command(args, _pivot))

    apply = commands.add_parser("apply-transforms", help="Bake location, rotation or scale into the mesh")
    cli.add_object_arguments(apply)
    for part in ("location", "rotation", "scale"):
        apply.add_argument(f"--{part}", action="store_true", help=f"Apply the {part}")
    _add_common_arguments(apply)
    apply.set_defaults(run=lambda args: _run_command(args, _apply))


def _add_common_arguments(parser):
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
    cli.add_save_argument(parser)
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")


def _pivot(obj, args, settings):
    return set_pivot(obj, cli.option(args.origin, settings, "pivot", "origin"))


def _apply(obj, args, settings):
    if not (args.location or args.rotation or args.scale):
        raise ValueError("Name what to apply: --location, --rotation or --scale")
    apply_transforms(obj, args.location, args.rotation, args.scale)
    return {}


def _run_command(args, action):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        class_name, settings = (
            (args.asset_class, {}) if profile is None
            else profiles.resolve_settings(profile, obj.name, args.asset_class, args.target)
        )
        outcome = action(obj, args, cli.apply_setting_arguments(settings, args))
        measurements = measure_object(obj)
        if profile is None:
            document = {"asset": obj.name, "source": cli.SOURCE, "measurements": measurements}
        else:
            document = profiles.build_report(obj.name, cli.SOURCE, measurements, profile, class_name, args.target)
        documents.append({**document, **outcome})
    cli.save_if_asked(args)
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
