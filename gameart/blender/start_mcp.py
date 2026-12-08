"""Enable the MCP for Blender add-on in a Blender with a window and start its socket server.

    blender --python gameart/blender/start_mcp.py -- --port 9876 [--snapshots]

`python -m gameart blender-start` runs this. --snapshots switches on the add-on's "Snapshot Before Each Script"
for this session, when the installed add-on has it.
"""
import argparse
import sys

import addon_utils
import bpy

ADDON_MODULE = "blender_mcp"
START_DELAY = 2.0  # Seconds; operators need the window, which is not there yet while the script runs.


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--snapshots", action="store_true")
    args = parser.parse_args(argv)

    def start():
        addon_utils.enable(ADDON_MODULE, default_set=True)
        preferences = bpy.context.preferences.addons[ADDON_MODULE].preferences
        if args.snapshots and hasattr(preferences, "snapshot_before_execute"):
            preferences.snapshot_before_execute = True
        bpy.context.scene.blendermcp_port = args.port
        print(f"MCP for Blender server start: {bpy.ops.blendermcp.start_server()}")

    bpy.app.timers.register(start, first_interval=START_DELAY)


main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
