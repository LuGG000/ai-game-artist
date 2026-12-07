"""Export and verify in a live-style session and print what the session looked like before and after.

    blender --background --factory-startup export_scene.blend --python export_state.py -- --profile p.json --output-dir out
"""
import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart import profile as profiles  # noqa: E402
from gameart.blender import export  # noqa: E402


def session_state():
    view_layer = bpy.context.view_layer
    active = view_layer.objects.active
    return {
        "selected": sorted(obj.name for obj in view_layer.objects if obj.select_get()),
        "active": active.name if active else None,
        "mode": active.mode if active else None,
        "datablocks": sorted(f"{type(block).__name__}:{block.name}" for block in bpy.data.user_map()),
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)

    settings = profiles.resolve_settings(profiles.load_profile(args.profile), "SM_Box_01")[1]
    view_layer = bpy.context.view_layer
    view_layer.objects["SM_Array_01"].select_set(True)
    view_layer.objects.active = view_layer.objects["SM_Cube_01"]
    bpy.ops.object.mode_set(mode="EDIT")

    before = session_state()
    box = bpy.data.objects["SM_Box_01"]
    path = Path(args.output_dir) / "SM_Box_01.glb"
    export.export_asset(box, path, settings)
    verification = export.verify_export(box, path, settings)
    after = session_state()
    print("state " + json.dumps({"before": before, "after": after, "verified": verification["verified"]}))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
