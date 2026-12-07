"""Give the crate two LOD levels, a convex hull collision mesh and one socket, and save the result.

    blender --background --factory-startup crate.blend --python prepare_crate_asset.py -- --output crate_asset.blend
"""
import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import collision, lod  # noqa: E402


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)

    crate = bpy.data.objects["SM_Crate_01"]
    levels = lod.build_lods(crate, [{"ratio": 0.5}, {"ratio": 0.25}], "collapse", {}, "{name}_LOD{index}")
    hull = collision.build_collision(crate, "convex_hull", "{name}_COL")

    root = bpy.data.objects["SM_Crate_01"]
    socket = bpy.data.objects.new("SOCKET_Top", None)
    socket.location = (0.0, 0.0, 1.0)
    socket.parent = root
    root.users_collection[0].objects.link(socket)

    bpy.ops.wm.save_as_mainfile(filepath=args.output)
    print("prepared " + json.dumps({**levels["measurements"], **hull["measurements"]}))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
