"""Print the contact speed of hand-made frames, and whether measuring and rendering a clip leave the scene alone.

    blender --background --factory-startup animated.blend --python clip_state.py -- <directory for pictures>
"""
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import clips  # noqa: E402

ARMATURE = "Arm_Armature"


def scene_state(armature):
    return {
        "frame": bpy.context.scene.frame_current,
        "action": armature.animation_data.action.name,
        "pose": [round(value, 6) for bone in armature.pose.bones for value in bone.rotation_euler],
        "scenes": sorted(bpy.data.scenes.keys()),
        "objects": sorted(bpy.data.objects.keys()),
        "images": sorted(bpy.data.images.keys()),
    }


def main(directory):
    # Two vertices on the ground move 0.1 along x per frame, a third is in the air and moves faster.
    first = np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.004], [0.0, 0.0, 1.0]])
    step = np.array([[0.1, 0.0, 0.0], [0.1, 0.0, 0.0], [5.0, 0.0, 0.0]])
    lifted = first + 3 * step + np.array([0.0, 0.0, 0.5])
    speed = clips._contact_speed([first, first + step, first + 2 * step, lifted], 0.0, 0.005, 24.0)

    armature = bpy.data.objects[ARMATURE]
    before = scene_state(armature)
    clips.measure_clip(armature, "Raise")
    clips.render_clip(armature, "Raise", 2, ["front"], directory, "flat", 32, video=True)
    after = scene_state(armature)
    changed = {key: [before[key], after[key]] for key in before if before[key] != after[key]}
    print("clip " + json.dumps({"speed": speed, "changed": changed}))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
