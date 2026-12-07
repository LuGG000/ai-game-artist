"""Headless entry point: measure objects of a .blend file and optionally judge them against an art profile.

    blender --background --factory-startup asset.blend --python gameart/blender/run.py -- measure \\
        --object SM_Crate_01 [--object ...] [--all-meshes] [--output measurements.json] \\
        [--profile art-profile.json] [--class prop] [--target handheld] [--texture-size 1024]

Without --profile the output is the measurement document of each object, with --profile it is the full report of
gameart.profile.build_report. One --object gives one JSON object; several --object or --all-meshes give a JSON
array with one entry per object. --all-meshes selects every mesh object of the scene that has no parent.

The result goes to --output. Without it, it is printed to stdout as a single line that starts with "gameart " and
holds the JSON, because Blender writes its own log lines to stdout too.

Exit code: 0 passed or not judged, 1 at least one object failed its profile, 2 usage or profile error.
Pass --python-exit-code 1 to Blender so that an unexpected Python exception does not exit with 0.

In a live Blender, call gameart.blender.measure.measure_object directly, see measure.py.
"""
import argparse
import json
import sys
from pathlib import Path

import bpy

# Blender does not know the repository; make `import gameart` work for a script started from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart import profile as profiles  # noqa: E402
from gameart.blender import measure  # noqa: E402

SOURCE = "blender"
STDOUT_PREFIX = "gameart "
EXIT_FAILED = 1
EXIT_USAGE = 2


def select_objects(args):
    names = args.object or []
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


def run_measure(args):
    objects = select_objects(args)
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in objects:
        measurements = measure.measure_object(obj, args.texture_size)
        if profile is None:
            documents.append({"asset": obj.name, "source": SOURCE, "measurements": measurements})
        else:
            documents.append(
                profiles.build_report(obj.name, SOURCE, measurements, profile, args.asset_class, args.target)
            )

    result = documents[0] if len(args.object or []) == 1 and not args.all_meshes else documents
    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    else:
        print(STDOUT_PREFIX + json.dumps(result))
    return EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0


def main(argv):
    parser = argparse.ArgumentParser(prog="run.py", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    measure_parser = commands.add_parser("measure", help="Measure objects, optionally judge them against a profile")
    measure_parser.add_argument("--object", action="append", help="Name of an object; may be given several times")
    measure_parser.add_argument(
        "--all-meshes", action="store_true", help="Also measure every mesh object without parent"
    )
    measure_parser.add_argument("--output", help="JSON file to write; default: one line on stdout")
    measure_parser.add_argument("--profile", help="Art profile of the game; without it nothing is judged")
    measure_parser.add_argument("--class", dest="asset_class", help="Asset class; default: the class whose match fits")
    measure_parser.add_argument("--target", help="Target defined in the profile, e.g. a platform")
    measure_parser.add_argument("--texture-size", type=float, help="Texture side in pixels for the texel density")
    measure_parser.set_defaults(run=run_measure)

    args = parser.parse_args(argv)
    if not args.object and not args.all_meshes:
        parser.error("name an object with --object or use --all-meshes")
    try:
        return args.run(args)
    except ValueError as error:  # a profile error, a missing object or an object without geometry
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
