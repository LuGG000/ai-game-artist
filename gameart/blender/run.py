"""Headless entry point of the Blender-side commands.

    blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> [options]

Each command lives in the module that implements it; `run.py -- <command> --help` lists its options.

    measure   Measure objects and optionally judge them against an art profile (measure.py)
    export    Export assets to glTF or FBX and check the files against the source (export.py)
    lod       Build LOD levels below the asset root and measure them (lod.py)
    collision Build the collision mesh of an asset and measure how tightly it fits (collision.py)
    pivot     Move the origin of an object without moving its geometry (pivot.py)
    apply-transforms  Bake location, rotation or scale into the mesh (pivot.py)
    sockets   List the sockets of an asset (sockets.py)

A result goes to --output. Without it, it is printed to stdout as a single line that starts with "gameart " and
holds the JSON, because Blender writes its own log lines to stdout too.

Exit code: 0 success, passed or not judged; 1 at least one object failed its profile; 2 usage or profile error.
Pass --python-exit-code 1 to Blender so that an unexpected Python exception does not exit with 0.
"""
import argparse
import sys
from pathlib import Path

# Blender does not know the repository; make `import gameart` work for a script started from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import cli  # noqa: E402
from gameart.blender import collision  # noqa: E402
from gameart.blender import export  # noqa: E402
from gameart.blender import lod  # noqa: E402
from gameart.blender import measure  # noqa: E402
from gameart.blender import pivot  # noqa: E402
from gameart.blender import sockets  # noqa: E402

COMMAND_MODULES = (
    measure,
    export,
    lod,
    collision,
    pivot,
    sockets,
)


def main(argv):
    parser = argparse.ArgumentParser(prog="run.py", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for module in COMMAND_MODULES:
        module.add_command(commands)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except ValueError as error:  # a profile error, a missing object or setting, an object without geometry
        print(f"error: {error}", file=sys.stderr)
        return cli.EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
