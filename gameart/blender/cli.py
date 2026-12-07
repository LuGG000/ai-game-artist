"""Shared pieces of the headless commands in gameart/blender/run.py.

A module that offers a command defines add_command(commands) and is listed in run.COMMAND_MODULES.
"""
import json
from pathlib import Path

import bpy

from gameart import profile as profiles

SOURCE = "blender"
STDOUT_PREFIX = "gameart "
EXIT_FAILED = 1
EXIT_USAGE = 2


def add_object_arguments(parser):
    parser.add_argument("--object", action="append", help="Name of an object; may be given several times")
    parser.add_argument("--all-meshes", action="store_true", help="Also take every mesh object without parent")


def add_profile_arguments(parser):
    parser.add_argument("--profile", help="Art profile of the game")
    parser.add_argument("--class", dest="asset_class", help="Asset class; default: the class whose match fits")
    parser.add_argument("--target", help="Target defined in the profile, e.g. a platform")


def select_objects(args):
    """The objects named by --object and --all-meshes; naming none or a missing one is a ValueError."""
    names = args.object or []
    if not names and not args.all_meshes:
        raise ValueError("Name an object with --object or use --all-meshes")
    missing = [name for name in names if name not in bpy.data.objects]
    if missing:
        raise ValueError(f"No object named {missing} in the file")
    objects = [bpy.data.objects[name] for name in names]
    if args.all_meshes:
        objects += sorted(
            (obj for obj in bpy.context.scene.objects if obj.type == "MESH" and obj.parent is None),
            key=lambda obj: obj.name,
        )
    return objects


def single_object(args):
    """True when exactly one object was named, so the result is one JSON object instead of an array."""
    return len(args.object or []) == 1 and not args.all_meshes


def load_settings(args, asset):
    """The settings the profile resolves to for an asset; empty without --profile."""
    if not args.profile:
        return {}
    return profiles.resolve_settings(profiles.load_profile(args.profile), asset, args.asset_class, args.target)[1]


def write_result(result, output=None):
    """Write JSON to a file, or to stdout as one line that starts with STDOUT_PREFIX."""
    if output:
        Path(output).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    else:
        print(STDOUT_PREFIX + json.dumps(result), flush=True)  # Else Blender's exit message can join this line.
