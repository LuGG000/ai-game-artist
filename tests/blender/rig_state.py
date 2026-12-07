"""Run the rig functions that need a live session and print what they left behind.

    blender --background --factory-startup rig_bound.blend --python rig_state.py -- --profile p.json --output-dir out

rig_bound.blend is the output of the rig fixture of tests/test_blender_rig.py: Arm and Arms bound to their
armatures, Arm_Plain unbound. The script bends Arm, tests poses and exports it, then changes the weights of Arm
and Arms by known amounts and measures them. It prints one line, `shots <json>`.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart import gltf  # noqa: E402
from gameart import profile as profiles  # noqa: E402
from gameart.blender import export, rig  # noqa: E402

BEND = {"name": "bend90", "bones": {"lower": {"rotation_euler_degrees": [90, 0, 0]}}}
SYMMETRY = {"axis": "X", "left": ".L", "right": ".R"}
PERTURBATION = 0.25


def pose_state(armature):
    return {
        "mode": {bone.name: bone.rotation_mode for bone in armature.pose.bones},
        "basis": {bone.name: [list(row) for row in bone.matrix_basis] for bone in armature.pose.bones},
        "pose": {bone.name: [list(row) for row in bone.matrix] for bone in armature.pose.bones},
        "position": armature.data.pose_position,
        "animated": armature.animation_data is not None,
    }


def measurements_of(result, name):
    return next(pose["measurements"] for pose in result["poses"] if pose["name"] == name)


def pose_restoration(arm, armature):
    """Test poses in a session whose armature is posed, in quaternion mode and in rest position."""
    lower = armature.pose.bones["lower"]
    lower.rotation_mode = "QUATERNION"
    lower.rotation_quaternion = (0.9, 0.1, 0.2, 0.3)
    armature.pose.bones["upper"].location = (0.01, 0.0, 0.0)
    armature.data.pose_position = "REST"
    bpy.context.view_layer.update()
    before = pose_state(armature)
    tested = rig.pose_test(arm, [BEND])
    return {"before": before, "after": pose_state(armature), "bend": measurements_of(tested, "bend90")}


def action_poses(arm, armature):
    """Poses from the pose markers of an action must measure like the same poses given as data."""
    for bone in armature.pose.bones:
        bone.rotation_mode = "XYZ"
        bone.rotation_euler = (0.0, 0.0, 0.0)
        bone.location = (0.0, 0.0, 0.0)
    armature.data.pose_position = "POSE"
    lower = armature.pose.bones["lower"]
    lower.keyframe_insert("rotation_euler", frame=1)
    lower.rotation_euler = (math.radians(90), 0.0, 0.0)
    lower.keyframe_insert("rotation_euler", frame=10)
    action = armature.animation_data.action
    for name, frame in (("straight", 1), ("bent", 10)):
        action.pose_markers.new(name).frame = frame
    lower.rotation_euler = (0.0, 0.0, 0.0)
    bpy.context.scene.frame_set(1)
    before = pose_state(armature)
    poses = rig.action_poses(action.name)
    tested = rig.pose_test(arm, poses)
    return {
        "poses": [(pose["name"], pose["frame"]) for pose in poses],
        "straight": measurements_of(tested, "straight"),
        "bent": measurements_of(tested, "bent"),
        "unchanged": pose_state(armature) == before and armature.animation_data.action == action,
        "frame": bpy.context.scene.frame_current,
    }


def posed_export(armature, settings, output_dir):
    """An armature that is bent while it is exported must be exported in rest pose."""
    armature.animation_data_clear()
    armature.pose.bones["lower"].rotation_euler = (math.radians(90), 0.0, 0.0)
    bpy.context.view_layer.update()
    path = Path(output_dir) / "Arm_posed.glb"
    export.export_asset(armature, path, settings)
    verification = export.verify_export(armature, path, settings)
    document = gltf.read_gltf(path)
    measured = gltf.measure(path)["measurements"]
    return {
        "verified": verification["verified"],
        "failed": [check["id"] for check in verification["export_checks"] if not check["equal"]],
        "bounds_y": measured["bounds_y"],
        "joints": sum(len(skin["joints"]) for skin in document["skins"]),
        "still_posed": list(armature.pose.bones["lower"].rotation_euler)[0],
    }


def weight_changes(arm, armature):
    """Normalisation, deform bones without weights and groups without bones, each by a known change."""
    for bone in armature.pose.bones:
        bone.rotation_euler = (0.0, 0.0, 0.0)
    normalized = rig.bind_mesh(arm, armature, "automatic_weights", normalize=True)["measurements"]
    vertex = arm.data.vertices[5]
    arm.vertex_groups["upper"].add([vertex.index], 0.2, "REPLACE")
    arm.vertex_groups["lower"].add([vertex.index], 0.3, "REPLACE")
    half = rig.measure_rig(arm)["weights_not_normalized"]
    arm.vertex_groups.remove(arm.vertex_groups["lower"])
    arm.vertex_groups.new(name="Stray").add([vertex.index], 0.5, "REPLACE")
    measured = rig.measure_rig(arm)
    return {
        "normalized": normalized["weights_not_normalized"],
        "modifiers_after_rebinding": normalized["mesh_armature_modifiers"],
        "half_weights": half,
        "without_weights": [measured["deform_bones_without_weights"], measured["deform_bones_without_weights_names"]],
        "without_bone": [measured["vertex_groups_without_bone"], measured["vertex_groups_without_bone_names"]],
    }


def symmetry(arms):
    """Weights of a symmetric mesh are symmetric; one weight changed by a known amount is the whole error."""
    before = rig.measure_rig(arms, symmetry=SYMMETRY)
    left_arm = next(vertex for vertex in arms.data.vertices if vertex.co.x > 0.3 and abs(vertex.co.z - 0.5) < 1e-6)
    group = arms.vertex_groups["upper.L"]
    weight = next(entry.weight for entry in left_arm.groups if entry.group == group.index)
    group.add([left_arm.index], weight - PERTURBATION, "REPLACE")
    after = rig.measure_rig(arms, symmetry=SYMMETRY)
    return {"before": before, "after": after}


def invalid_bone_and_placement(plain):
    """A bone with a roll that is not a number is counted, and bones follow the transform of their mesh."""
    plain.location = (1.0, 2.0, 3.0)
    bones = [
        {"name": "a", "head": [0, 0, 0], "tail": [0, 0, 1], "parent": None, "connected": False, "deform": True},
        {"name": "b", "head": [0, 0, 1], "tail": [0, 0, 2], "parent": "a", "connected": True, "deform": False},
    ]
    built = rig.build_rig(plain, bones, "{name}_Armature", "GLOBAL_POS_Z")
    armature = bpy.data.objects[built["armature"]]
    placed = [[list(bone.head_local), list(bone.tail_local)] for bone in armature.data.bones]
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="EDIT")
    armature.data.edit_bones["a"].roll = math.nan
    bpy.ops.object.mode_set(mode="OBJECT")
    return {
        "built": built["measurements"],
        "placed": placed,
        "matrix": [list(row) for row in armature.matrix_world],
        "invalid": rig.measure_rig(armature)["bones_invalid_transform"],
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)

    base = profiles.resolve_settings(profiles.load_profile(args.profile), "SM_Any", "prop")[1]
    settings = profiles.merge(
        base, {"export": {"skinning": True, "deform_bones_only": True, "animations": False, "rest_position": True}}
    )
    arm, arms, plain = (bpy.data.objects[name] for name in ("Arm", "Arms", "Arm_Plain"))
    armature = bpy.data.objects["Arm_Armature"]

    shots = {"pose_restoration": pose_restoration(arm, armature)}
    shots["action_poses"] = action_poses(arm, armature)
    shots["posed_export"] = posed_export(armature, settings, args.output_dir)
    shots["weights"] = weight_changes(arm, armature)
    shots["symmetry"] = symmetry(arms)
    shots["placement"] = invalid_bone_and_placement(plain)
    print("shots " + json.dumps(shots))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
