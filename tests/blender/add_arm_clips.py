"""Give the armature of the test arm two actions and save the file.

    blender --background --factory-startup bound.blend --python add_arm_clips.py -- --output animated.blend

Bend   frames 1 to 25 at 24 frames per second: the lower bone at 45, 90 and 45 degrees; first and last pose equal
Raise  frames 1 to 13: the lower bone from 90 degrees to 0; first and last pose differ by 90 degrees

Both start bent, so a file read back with its animations is not in rest pose.
"""
import argparse
import math
import sys

import bpy

ARMATURE = "Arm_Armature"
BONE = "lower"
FPS = 24
CLIPS = {"Bend": [(1, 45.0), (13, 90.0), (25, 45.0)], "Raise": [(1, 90.0), (13, 0.0)]}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)

    bpy.context.scene.render.fps = FPS
    armature = bpy.data.objects[ARMATURE]
    pose_bone = armature.pose.bones[BONE]
    pose_bone.rotation_mode = "XYZ"
    animation = armature.animation_data_create()
    for name, keys in CLIPS.items():
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        animation.action = action
        for frame, degrees in keys:
            pose_bone.rotation_euler = (math.radians(degrees), 0.0, 0.0)
            pose_bone.keyframe_insert("rotation_euler", frame=frame)
    pose_bone.rotation_euler = (0.0, 0.0, 0.0)
    animation.action = bpy.data.actions["Bend"]
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
