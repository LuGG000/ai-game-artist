"""Shared pieces of the headless commands in gameart/blender/run.py.

A module that offers a command defines add_command(commands) and is listed in run.COMMAND_MODULES.
"""
import argparse
import json
import os
from contextlib import contextmanager
from pathlib import Path

import bpy

from gameart import profile as profiles
from gameart import workspace

SOURCE = "blender"
STDOUT_PREFIX = "gameart "
EXIT_FAILED = 1
EXIT_USAGE = 2


def path_argument(text):
    """An argparse type for a path option: the absolute path; a relative one starts at the folder the command ran in.

    Blender's own file functions (saving and loading images, render output) resolve a relative path against the
    root of the drive, not against the working directory.
    """
    return os.path.abspath(text)


def output_path(text):
    """An argparse type for a path the command writes to: like path_argument, but not inside the toolkit's folders."""
    path = path_argument(text)
    try:
        return workspace.check_output_path(path)
    except workspace.WorkspaceError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def add_object_arguments(parser):
    parser.add_argument("--object", action="append", help="Name of an object; may be given several times")
    parser.add_argument("--all-meshes", action="store_true", help="Also take every mesh object without parent")


def add_profile_arguments(parser):
    parser.add_argument("--profile", type=path_argument, help="Art profile of the game")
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


def add_setting_arguments(parser):
    parser.add_argument(
        "--set", action="append", default=[], metavar="KEY=VALUE",
        help="Set one setting, e.g. export.format=GLB; the value is JSON or a plain string; wins over the profile",
    )


def apply_setting_arguments(settings, args):
    """The settings with the --set arguments laid over them."""
    for item in args.set:
        key, separator, text = item.partition("=")
        if not key or not separator:
            raise ValueError(f"--set expects KEY=VALUE, got '{item}'")
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            value = text
        for part in reversed(key.split(".")):
            value = {part: value}
        settings = profiles.merge(settings, value)
    return settings


def add_save_argument(parser):
    parser.add_argument(
        "--save", metavar="BLEND", type=output_path, help="Save the file here after the change; otherwise it is lost"
    )


def save_if_asked(args):
    """Save the open file to --save; the commands that change the scene call this once, after the last change."""
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=args.save)


def option(argument, settings, *path):
    """The value of a command-line argument; when it was not given, the setting at path, which must exist."""
    return argument if argument is not None else profiles.require_setting(settings, *path)


@contextmanager
def restored_selection():
    """Run a block in object mode and leave selection, active object and mode of the view layer as found."""
    view_layer = bpy.context.view_layer
    active = view_layer.objects.active
    active_name = active.name if active is not None else None
    selected = {obj.name for obj in view_layer.objects if obj.select_get()}
    mode = active.mode if active is not None else "OBJECT"
    if mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    try:
        yield
    finally:
        for obj in view_layer.objects:
            obj.select_set(obj.name in selected)
        view_layer.objects.active = view_layer.objects.get(active_name) if active_name else None
        if mode != "OBJECT":
            bpy.ops.object.mode_set(mode=mode)


def write_result(result, output=None):
    """Write JSON to a file, or to stdout as one line that starts with STDOUT_PREFIX."""
    if output:
        Path(output).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    else:
        print(STDOUT_PREFIX + json.dumps(result), flush=True)  # Else Blender's exit message can join this line.
