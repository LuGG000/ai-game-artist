"""List the sockets of an asset: named empties that mark where things attach (a hand, a muzzle, a seat).

A socket is an empty that is a direct child of the asset root and whose name matches the pattern of
`sockets.pattern`, for example `SOCKET_*`. The empties are exported as nodes with the asset, so the engine finds
them by name. Nothing here decides which sockets an asset needs; a profile rule on `sockets` or `socket_names`
does (docs/lod-collision.md).

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import sockets
    sockets.list_sockets(bpy.data.objects["SM_Crate_01"], "SOCKET_*")

Headless: `run.py -- sockets`, see run.py and add_command below.
"""
import fnmatch
import math

import bpy

from gameart import profile as profiles
from gameart.blender import cli, lod
from gameart.blender.measure import DECIMALS

ROTATION_DECIMALS = 4  # Degrees; the matrices are float32, so the angle is only that precise.


def list_sockets(obj, pattern):
    """The sockets of the asset that obj belongs to, sorted by name.

    Each entry has the name, the `location` in scene units and the `rotation_degrees` (Euler XYZ) relative to the
    asset root.
    """
    bpy.context.view_layer.update()
    root = lod.asset_root(obj)
    to_root = root.matrix_world.inverted()
    found = []
    for child in root.children:
        if child.type == "EMPTY" and fnmatch.fnmatchcase(child.name, pattern):
            location, rotation, _ = (to_root @ child.matrix_world).decompose()
            degrees = [math.degrees(angle) for angle in rotation.to_euler()]
            found.append(
                {
                    "name": child.name,
                    "location": [round(value, DECIMALS) + 0.0 for value in location],
                    "rotation_degrees": [round(angle, ROTATION_DECIMALS) + 0.0 for angle in degrees],
                }
            )
    return sorted(found, key=lambda socket: socket["name"])


def add_command(commands):
    """Register `sockets`: list the sockets of each asset as measurements.

    One --object gives one JSON object; several --object or --all-meshes give a JSON array.
    """
    parser = commands.add_parser("sockets", help="List the sockets of an asset")
    cli.add_object_arguments(parser)
    parser.add_argument("--pattern", help="Glob on the socket names; default: sockets.pattern")
    cli.add_profile_arguments(parser)
    cli.add_setting_arguments(parser)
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
        found = list_sockets(obj, cli.option(args.pattern, settings, "sockets", "pattern"))
        measurements = {"sockets": len(found), "socket_names": [socket["name"] for socket in found]}
        if profile is None:
            document = {"asset": root.name, "source": cli.SOURCE, "measurements": measurements}
        else:
            document = profiles.build_report(root.name, cli.SOURCE, measurements, profile, class_name, args.target)
        documents.append({**document, "sockets": found})
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
