"""Add Rigify metarigs to the Arm mesh with both fits and print where their bones are.

    blender --background --factory-startup rig_cases.blend --python rigify_state.py

The script never enables Rigify itself: it prints whether the add-on is on before and after, because the builder must
leave the preferences as it found them. It prints one line, `shots <json>`.
"""
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import rig  # noqa: E402


def bone_extent(armature):
    ends = np.array([[*bone.head_local, *bone.tail_local] for bone in armature.data.bones]).reshape(-1, 3)
    matrix = np.array(armature.matrix_world)
    world = ends @ matrix[:3, :3].T + matrix[:3, 3]
    return {"low": world.min(axis=0).tolist(), "high": world.max(axis=0).tolist()}


def main():
    arm = bpy.data.objects["Arm"]
    shots = {"enabled_before": "rigify" in bpy.context.preferences.addons}
    for fit in ("none", "height"):
        built = rig.build_rigify_rig(arm, "human", fit, False, "{name}_" + fit, None)
        armature = bpy.data.objects[built["armature"]]
        shots[fit] = {
            "extent": bone_extent(armature),
            "scale_applied": built["measurements"]["armature_scale_applied"],
            "bones": built["measurements"]["bones"],
        }
    shots["enabled_after"] = "rigify" in bpy.context.preferences.addons
    try:
        rig.build_rigify_rig(arm, "unicorn", "none", False, "{name}_unicorn", None)
    except ValueError as error:
        shots["unknown_type"] = str(error)
    print("shots " + json.dumps(shots))


if __name__ == "__main__":
    main()
