"""Headless entry point of the Blender-side commands.

    blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> [options]

Each command lives in the module that implements it; `run.py -- <command> --help` lists its options.

    apply-transforms   Bake location, rotation or scale into the mesh (pivot.py)
    bake               Bake maps to textures, self or high-to-low (bake.py)
    clip-check         Play animation clips and measure length, loop, ground and skin (clips.py)
    clip-look          Render animation clips shaded: a strip of frames and a video (clips.py)
    collision          Build the collision mesh of an asset and measure how tightly it fits (collision.py)
    diagnose           Render diagnostic pictures that show modelling defects (diagnostics.py)
    edge-flow          Measure the edge flow of meshes: poles, loops, quad quality (retopo.py)
    export             Export assets to glTF or FBX and check the files against the source (export.py)
    kit-check          Measure modular kit pieces and the seams between neighbours (kit.py)
    kit-snap           Snap kit pieces and their border vertices to the grid (kit.py)
    lod                Build LOD levels below the asset root and measure them (lod.py)
    look               Render shaded review pictures of an asset in a fixed photo rig (look.py)
    measure            Measure objects and optionally judge them against an art profile (measure.py)
    palette            Measure the shares of the palette colours on the visible surface of an asset (palette.py)
    pivot              Move the origin of an object without moving its geometry (pivot.py)
    reference-compare  Measure the silhouette of an object against a reference image (reference.py)
    reference-setup    Place reference images in the orthographic views (reference.py)
    retopo             Make a low-poly from a dense mesh with a recipe and measure the result (retopo.py)
    rig-bind           Bind meshes to an armature and clean the weights (rig.py)
    rig-build          Create the armature of a mesh from a bones list or a Rigify metarig (rig.py)
    rig-check          Measure the bones and the weights of a rig (rig.py)
    rig-pose-test      Deform a mesh in test poses and measure the result (rig.py)
    sculpt             Shape a mesh with brush strokes written in a JSON file (sculpt.py)
    sockets            List the sockets of an asset (sockets.py)
    texture-check      Measure texture images for PBR value ranges and judge them by a profile (textures.py)
    tile-bake          Bake a material to a tileable texture set on a plane (tiling.py)
    tile-check         Measure whether textures tile and write a 3 x 3 preview (tiling.py)
    uv                 Mark seams, unwrap, set the texel density, pack and fit UV islands (uv.py)

A result goes to --output. Without it, it is printed to stdout as a single line that starts with "gameart " and
holds the JSON, because Blender writes its own log lines to stdout too.

A relative path in any option starts at the folder the command was started in.

Exit code: 0 success, passed or not judged; 1 at least one object failed its profile; 2 usage or profile error.
Pass --python-exit-code 1 to Blender so that an unexpected Python exception does not exit with 0.
"""
import argparse
import sys
from pathlib import Path

# Blender does not know the repository; make `import gameart` work for a script started from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import bake  # noqa: E402
from gameart.blender import cli  # noqa: E402
from gameart.blender import clips  # noqa: E402
from gameart.blender import collision  # noqa: E402
from gameart.blender import diagnostics  # noqa: E402
from gameart.blender import export  # noqa: E402
from gameart.blender import kit  # noqa: E402
from gameart.blender import lod  # noqa: E402
from gameart.blender import look  # noqa: E402
from gameart.blender import measure  # noqa: E402
from gameart.blender import palette  # noqa: E402
from gameart.blender import pivot  # noqa: E402
from gameart.blender import reference  # noqa: E402
from gameart.blender import retopo  # noqa: E402
from gameart.blender import rig  # noqa: E402
from gameart.blender import sculpt  # noqa: E402
from gameart.blender import sockets  # noqa: E402
from gameart.blender import textures  # noqa: E402
from gameart.blender import tiling  # noqa: E402
from gameart.blender import uv  # noqa: E402

COMMAND_MODULES = (
    bake,
    clips,
    collision,
    diagnostics,
    export,
    kit,
    lod,
    look,
    measure,
    palette,
    pivot,
    reference,
    retopo,
    rig,
    sculpt,
    sockets,
    textures,
    tiling,
    uv,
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
