"""Tests of building, binding, checking and pose-testing rigs on cylinders with hand-computed numbers."""
import json
import subprocess
from pathlib import Path

import pytest

from blender_run import BLENDER, SCRIPTS, UNITY_EXPORT_PROFILE, VALIDATOR, run_blender, run_tool
from gameart import gltf

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

ARMATURE_NAME = ("--set", "rig.armature_name={name}_Armature")
SKIN_EXPORT = (
    "--set", "export.skinning=true", "--set", "export.deform_bones_only=true",
    "--set", "export.animations=false", "--set", "export.rest_position=true",
)
ARM_VERTICES = 74  # 8 sides, 9 rings of 8 vertices (cut every 0.25 m) and 2 cap centres
REST_VOLUME = 0.056569  # Regular octagon of circumradius 0.1 m has the area 2 * sqrt(2) * 0.01; times the 2 m length.
FBX_ARGUMENTS = (
    "--set", "export.format=FBX", "--set", "export.file_name={name}.fbx",
    "--set", "export.fbx.axis_forward=-Z", "--set", "export.fbx.axis_up=Y", "--set", "export.fbx.global_scale=1",
    "--set", "export.fbx.apply_unit_scale=true", "--set", "export.fbx.mesh_smooth_type=FACE",
)
WEIGHT_TOLERANCE = 1e-5  # Weights are stored as float32.


def bone(name, head, tail, parent=None, connected=False, deform=True):
    return {"name": name, "head": head, "tail": tail, "parent": parent, "connected": connected, "deform": deform}


ARM_BONES = [
    bone("upper", [0, 0, 0], [0, 0, 1]),
    bone("lower", [0, 0, 1], [0, 0, 2], "upper", True),
]
ARMS_BONES = [
    bone("root", [0, 0, -0.3], [0, 0, 0], deform=False),
    bone("upper.L", [0.5, 0, 0], [0.5, 0, 1], "root"),
    bone("lower.L", [0.5, 0, 1], [0.5, 0, 2], "upper.L", True),
    bone("upper.R", [-0.5, 0, 0], [-0.5, 0, 1], "root"),
    bone("lower.R", [-0.5, 0, 1], [-0.5, 0, 2], "upper.R", True),
]
ARM_BONES_SETTING = ("--set", f"rig.bones={json.dumps(ARM_BONES)}")
POSES = [
    {"name": "bend90", "bones": {"lower": {"rotation_euler_degrees": [90, 0, 0]}}},
    {"name": "bend170", "bones": {"lower": {"rotation_euler_degrees": [170, 0, 0]}}},
]


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def write_profile(path, settings, rules):
    any_asset = {"match": "*", "settings": settings, "rules": rules}
    return write_json(path, {"name": "rig-test", "classes": {"any": any_asset}})


def state_from(completed, prefix):
    line = next(line for line in completed.stdout.splitlines() if line.startswith(prefix + " "))
    return json.loads(line.split(" ", 1)[1])


def assert_valid_gltf(path):
    if VALIDATOR:
        report = json.loads(subprocess.run([VALIDATOR, "-o", str(path)], capture_output=True, text=True).stdout)
        assert report["issues"]["numErrors"] == 0


@pytest.fixture(scope="session")
def rigs(tmp_path_factory):
    """The meshes, then Arm and Arms with armatures built from bones files, then both bound with bone heat."""
    folder = tmp_path_factory.mktemp("rigs")
    cases = folder / "cases.blend"
    run_blender(SCRIPTS / "build_rig_cases.py", "--output", cases)
    arm_built = folder / "arm_built.blend"
    arm, _ = run_tool(
        cases, "rig-build", "--object", "Arm", "--bones", write_json(folder / "arm.json", ARM_BONES),
        "--set", "rig.roll=GLOBAL_POS_Z", *ARMATURE_NAME, "--save", arm_built,
    )
    both_built = folder / "both_built.blend"
    arms, _ = run_tool(
        arm_built, "rig-build", "--object", "Arms", "--bones", write_json(folder / "arms.json", ARMS_BONES),
        "--set", "rig.roll=none", *ARMATURE_NAME, "--save", both_built,
    )
    bound_blend = folder / "bound.blend"
    bound, _ = run_tool(
        both_built, "rig-bind", "--object", "Arm", "--object", "Arms", "--method", "automatic_weights",
        *ARMATURE_NAME, "--save", bound_blend,
    )
    return {
        "blend": bound_blend, "unbound": both_built, "arm": arm, "arms": arms,
        "bound": dict(zip(("Arm", "Arms"), bound)),
    }


def test_a_bones_list_builds_an_armature_without_a_transform_of_its_own(rigs):
    arm = rigs["arm"]

    assert arm["asset"] == "Arm_Armature" and arm["mesh"] == "Arm"
    assert arm["measurements"] == {
        "bones": 2, "deform_bones": 2, "bone_names": ["lower", "upper"], "deform_bone_names": ["lower", "upper"],
        "bone_chain_depth_max": 2, "root_bones": 1, "bones_invalid_transform": 0,
        "armature_scale_applied": True, "armature_rotation_applied": True,
    }
    arms = rigs["arms"]["measurements"]
    assert (arms["bones"], arms["deform_bones"], arms["root_bones"], arms["bone_chain_depth_max"]) == (5, 4, 1, 3)
    assert arms["bone_names"] == ["lower.L", "lower.R", "root", "upper.L", "upper.R"]


def test_automatic_weights_weight_every_vertex_of_the_arm_with_at_most_two_bones(rigs):
    arm = rigs["bound"]["Arm"]

    assert arm["bound"] is True and arm["method"] == "automatic_weights" and arm["armature"] == "Arm_Armature"
    measurements = arm["measurements"]
    assert measurements["vertices_unweighted"] == 0
    assert measurements["vertex_influences_max"] == 2
    assert measurements["mesh_armature_modifiers"] == 1 and measurements["mesh_parented_to_armature"] is True
    assert measurements["deform_bones_without_weights"] == 0 and measurements["vertex_groups_without_bone"] == 0
    assert measurements["shape_keys"] == 0
    assert measurements["weights_not_normalized"] > 0  # bone heat leaves the vertices next to the joint below 1


def test_cleaning_limits_the_influences_and_normalizes_the_weights(rigs, tmp_path):
    result, _ = run_tool(
        rigs["unbound"], "rig-bind", "--object", "Arm", "--method", "automatic_weights", *ARMATURE_NAME,
        "--limit-influences", 1, "--normalize", "--clean-threshold", 0.05,
    )

    measurements = result["measurements"]
    assert measurements["vertex_influences_max"] == 1
    assert measurements["vertices_over_influence_limit"] == 0
    assert measurements["weights_not_normalized"] == 0
    assert measurements["vertices_unweighted"] == 0
    assert result["bound"] is True


def test_the_check_is_judged_by_the_profile_and_knows_the_influence_limit(rigs, tmp_path):
    profile = write_profile(
        tmp_path / "profile.json",
        {"rig": {"bind": {"limit_influences": 1}}},
        {
            "vertices_unweighted": {"max": 0},
            "root_bones": {"equals": 1},
            "bone_names": {"pattern": "[a-z]+"},
            "deform_bone_names": {"allowed": ["upper", "lower"]},
            "vertices_over_influence_limit": {"max": 0},
        },
    )

    result, _ = run_tool(rigs["blend"], "rig-check", "--object", "Arm", "--profile", profile, expected_exit=1)

    statuses = {rule["id"]: rule["status"] for rule in result["rules"]}
    assert statuses == {
        "vertices_unweighted": "pass", "root_bones": "pass", "bone_names": "pass", "deform_bone_names": "pass",
        "vertices_over_influence_limit": "fail",
    }
    # The rings at z = 0.75 and z = 1.25 are the only ones that two bones share; each has 8 vertices.
    assert 0 < result["measurements"]["vertices_over_influence_limit"] <= 4 * 8
    armature, _ = run_tool(rigs["blend"], "rig-check", "--object", "Arm_Armature")
    assert armature["measurements"]["vertices_unweighted"] == 0
    assert armature["measurements"]["bone_names"] == ["lower", "upper"]


def test_without_an_influence_limit_the_id_is_not_measured(rigs):
    result, _ = run_tool(rigs["blend"], "rig-check", "--object", "Arm")

    assert "vertices_over_influence_limit" not in result["measurements"]
    assert "symmetry_weight_error_max" not in result["measurements"]


def test_a_mesh_that_bone_weights_miss_is_a_failed_result_with_the_number_of_unweighted_vertices(rigs):
    result, _ = run_tool(
        rigs["blend"], "rig-bind", "--object", "Arm_Plain", "--armature", "Arms_Armature", "--method", "envelope",
        expected_exit=1,
    )

    assert result["bound"] is False
    assert result["measurements"]["vertices_unweighted"] == ARM_VERTICES  # the envelopes of Arms reach 0.25 m only


def test_empty_groups_are_not_a_failed_binding(rigs):
    result, _ = run_tool(
        rigs["blend"], "rig-bind", "--object", "Arm_Plain", "--armature", "Arms_Armature", "--method", "empty_groups"
    )

    assert result["bound"] is True
    assert result["measurements"]["vertices_unweighted"] == ARM_VERTICES
    assert result["measurements"]["deform_bones_without_weights_names"] == ["lower.L", "lower.R", "upper.L", "upper.R"]


def test_poses_bend_the_arm_and_are_judged_per_pose(rigs, tmp_path):
    profile = write_profile(tmp_path / "profile.json", {}, {"pose_volume_ratio": {"min": 0.9}})
    pictures = tmp_path / "pictures"

    results, _ = run_tool(
        rigs["blend"], "rig-pose-test", "--object", "Arm", "--poses", write_json(tmp_path / "poses.json", POSES),
        "--pictures", pictures, "--views", "front,left", "--size", 256, "--profile", profile, expected_exit=1,
    )

    bend90, bend170 = results
    assert [result["asset"] for result in results] == ["Arm|bend90", "Arm|bend170"]
    assert bend90["rest"] == {"self_intersections": 0, "volume": REST_VOLUME}
    # Observed on the weights of bone heat: the elbow loses 6 percent of the volume at 90 degrees and 12 at 170.
    assert bend90["measurements"]["pose_volume_ratio"] == pytest.approx(0.9375, abs=0.005)
    assert bend90["measurements"]["pose_self_intersections"] == 0
    assert bend90["measurements"]["pose_face_flips"] == 0
    assert bend90["measurements"]["pose_stretch_max"] == pytest.approx(1.2166, abs=0.01)
    assert bend90["measurements"]["pose_compress_max"] == pytest.approx(1.3208, abs=0.01)
    assert bend170["measurements"]["pose_volume_ratio"] == pytest.approx(0.876, abs=0.005)
    assert bend170["measurements"]["pose_self_intersections"] > 0
    assert [rule["status"] for rule in bend90["rules"]] == ["pass"]
    assert [rule["status"] for rule in bend170["rules"]] == ["fail"]
    for result, pose in zip(results, ("bend90", "bend170")):
        names = sorted(Path(path).name for path in result["pictures"])
        assert names == ["Arm_face_orientation_front.png", "Arm_face_orientation_left.png"]
        for path in result["pictures"]:
            assert Path(path).parent == pictures / pose
            assert Path(path).read_bytes().startswith(b"\x89PNG")


@pytest.fixture(scope="session")
def state(rigs, tmp_path_factory):
    """What rig_state.py found out in one session: poses, actions, an export of a bent armature and weight changes."""
    completed = run_blender(
        SCRIPTS / "rig_state.py", "--profile", UNITY_EXPORT_PROFILE, "--output-dir", tmp_path_factory.mktemp("state"),
        blend=rigs["blend"],
    )
    return state_from(completed, "shots")


def test_the_pose_is_restored_after_testing_poses(state):
    restoration = state["pose_restoration"]

    assert restoration["after"] == restoration["before"]
    assert restoration["before"]["position"] == "REST" and restoration["before"]["mode"]["lower"] == "QUATERNION"
    assert restoration["bend"]["pose_volume_ratio"] == pytest.approx(0.9375, abs=0.005)


def test_the_pose_markers_of_an_action_are_poses_and_the_animation_is_restored(state):
    actions = state["action_poses"]

    assert actions["poses"] == [["straight", 1], ["bent", 10]]
    assert actions["bent"] == state["pose_restoration"]["bend"]
    assert actions["straight"] == {
        "pose_volume_ratio": 1.0, "pose_self_intersections": 0, "pose_stretch_max": 1.0, "pose_compress_max": 1.0,
        "pose_face_flips": 0,
    }
    assert actions["unchanged"] is True and actions["frame"] == 1


def test_an_armature_that_is_bent_while_it_is_exported_is_exported_in_rest_pose(state):
    exported = state["posed_export"]

    assert exported["verified"] is True and exported["failed"] == []
    assert exported["bounds_y"] == pytest.approx(2.0, abs=1e-4)  # the bent arm is 2 m tall in the file, not 1.x
    assert exported["joints"] == 2
    assert exported["still_posed"] == pytest.approx(1.5708, abs=1e-4)


def test_weights_that_do_not_sum_to_one_and_groups_and_bones_that_do_not_match_are_named(state):
    weights = state["weights"]

    assert weights["normalized"] == 0
    assert weights["modifiers_after_rebinding"] == 1  # binding again replaces the first binding
    assert weights["half_weights"] == 1  # one vertex with 0.2 + 0.3
    assert weights["without_weights"] == [1, ["lower"]]  # its group was removed, so no vertex is weighted to that bone
    assert weights["without_bone"] == [1, ["Stray"]]


def test_the_symmetry_error_of_a_symmetric_mesh_is_zero_and_is_the_known_perturbation_afterwards(state):
    symmetry = state["symmetry"]

    assert symmetry["before"]["symmetry_vertices_unmatched"] == 0
    assert symmetry["before"]["symmetry_weight_error_max"] == pytest.approx(0.0, abs=WEIGHT_TOLERANCE)
    assert symmetry["after"]["symmetry_weight_error_max"] == pytest.approx(0.25, abs=WEIGHT_TOLERANCE)


def test_bones_follow_the_transform_of_their_mesh_and_an_invalid_roll_is_counted(state):
    placement = state["placement"]

    assert placement["placed"] == [[[1.0, 2.0, 3.0], [1.0, 2.0, 4.0]], [[1.0, 2.0, 4.0], [1.0, 2.0, 5.0]]]
    identity = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    assert placement["matrix"] == identity
    assert placement["built"]["deform_bones"] == 1 and placement["built"]["bones_invalid_transform"] == 0
    assert placement["invalid"] == 2  # the bone itself and its child, whose rest matrix is built on the parent's


def test_an_armature_is_exported_with_its_mesh_as_one_skin(rigs, tmp_path):
    result, _ = run_tool(
        rigs["blend"], "export", "--object", "Arm_Armature", "--profile", UNITY_EXPORT_PROFILE, "--class", "prop",
        "--output-dir", tmp_path, *SKIN_EXPORT,
    )

    assert result["verified"] is True and result["passed"] is True
    skin_checks = {
        check["id"]: check["exported"] for check in result["export_checks"] if check["id"] in ("skins", "joints")
    }
    assert skin_checks == {"skins": 1, "joints": 2}
    document = gltf.read_gltf(result["path"])
    (root_index,) = document["scenes"][0]["nodes"]
    assert document["nodes"][root_index]["name"] == "Arm_Armature"
    assert len(document["skins"]) == 1 and len(document["skins"][0]["joints"]) == 2
    assert gltf.measure(result["path"])["measurements"]["triangles"] == 144
    assert_valid_gltf(result["path"])


def test_only_the_deform_bones_are_joints_when_the_settings_ask_for_it(rigs, tmp_path):
    only_deform, _ = run_tool(
        rigs["blend"], "export", "--object", "Arms_Armature", "--profile", UNITY_EXPORT_PROFILE, "--class", "prop",
        "--output-dir", tmp_path / "deform", *SKIN_EXPORT,
    )
    every_bone, _ = run_tool(
        rigs["blend"], "export", "--object", "Arms_Armature", "--profile", UNITY_EXPORT_PROFILE, "--class", "prop",
        "--output-dir", tmp_path / "all", *SKIN_EXPORT, "--set", "export.deform_bones_only=false",
    )

    joints = {
        name: len(gltf.read_gltf(result["path"])["skins"][0]["joints"])
        for name, result in (("deform", only_deform), ("all", every_bone))
    }
    assert joints == {"deform": 4, "all": 5}  # the root bone does not deform
    assert only_deform["verified"] is True and every_bone["verified"] is True


def test_a_skinned_asset_needs_its_skin_settings(rigs, tmp_path):
    _, completed = run_tool(
        rigs["blend"], "export", "--object", "Arm_Armature", "--profile", UNITY_EXPORT_PROFILE, "--class", "prop",
        "--output-dir", tmp_path, "--set", "export.skinning=true", "--set", "export.deform_bones_only=true",
        "--set", "export.animations=false", expected_exit=2,
    )

    assert "export.rest_position" in completed.stderr
    assert not list(tmp_path.iterdir())

    _, completed = run_tool(
        rigs["blend"], "export", "--object", "Arm_Armature", "--profile", UNITY_EXPORT_PROFILE, "--class", "prop",
        "--output-dir", tmp_path, *SKIN_EXPORT, *FBX_ARGUMENTS, expected_exit=2,
    )
    assert "glTF" in completed.stderr


def test_the_settings_of_a_profile_build_the_rig_and_the_profile_judges_it(rigs, tmp_path):
    profile = write_profile(
        tmp_path / "profile.json",
        {"rig": {"bones": ARM_BONES, "roll": "none", "armature_name": "{name}_Rig"}},
        {"bones": {"equals": 3}, "root_bones": {"equals": 1}},
    )

    result, _ = run_tool(rigs["unbound"], "rig-build", "--object", "Arm_Plain", "--profile", profile, expected_exit=1)

    assert result["asset"] == "Arm_Plain_Rig"
    assert [rule["status"] for rule in result["rules"]] == ["fail", "pass"]
    assert result["measurements"]["bones"] == 2


@pytest.mark.parametrize(
    ("command", "arguments", "message"),
    [
        ("rig-build", ("--object", "Arm_Plain", "--set", "rig.bones=[]", *ARMATURE_NAME), "rig.roll"),
        ("rig-build", ("--object", "Arm_Plain", "--set", "rig.roll=none", *ARM_BONES_SETTING), "rig.armature_name"),
        ("rig-build", ("--object", "Arm_Plain", "--set", "rig.roll=none", *ARMATURE_NAME), "rig.bones"),
        ("rig-build", ("--object", "Arm_Plain", "--set", "rig.roll=VIEW", *ARM_BONES_SETTING, *ARMATURE_NAME),
         "rig.roll"),
        ("rig-bind", ("--object", "Arm_Plain", "--armature", "Arms_Armature"), "rig.bind.method"),
        ("rig-bind", ("--object", "Arm_Plain", "--method", "envelope"), "rig.armature_name"),
        ("rig-pose-test", ("--object", "Arm"), "rig.test_poses"),
    ],
)
def test_a_missing_or_invalid_setting_is_a_usage_error_that_names_the_key(rigs, command, arguments, message):
    _, completed = run_tool(rigs["blend"], command, *arguments, expected_exit=2)

    assert message in completed.stderr


def test_bones_and_poses_that_cannot_be_built_are_usage_errors(rigs, tmp_path):
    detached = [ARM_BONES[0], {**ARM_BONES[1], "head": [0, 0, 1.5]}]
    _, completed = run_tool(
        rigs["unbound"], "rig-build", "--object", "Arm_Plain", "--bones", write_json(tmp_path / "bones.json", detached),
        "--set", "rig.roll=none", *ARMATURE_NAME, expected_exit=2,
    )
    assert "connected" in completed.stderr and "'upper'" in completed.stderr

    unknown = [{"name": "bend", "bones": {"wrist": {"rotation_euler_degrees": [10, 0, 0]}}}]
    _, completed = run_tool(
        rigs["blend"], "rig-pose-test", "--object", "Arm", "--poses", write_json(tmp_path / "poses.json", unknown),
        expected_exit=2,
    )
    assert "wrist" in completed.stderr


def test_rigify_metarigs_are_fitted_to_the_mesh_and_the_add_on_is_left_off(rigs):
    completed = run_blender(SCRIPTS / "rigify_state.py", blend=rigs["unbound"])
    shots = state_from(completed, "shots")

    assert shots["enabled_before"] is False and shots["enabled_after"] is False
    fitted = shots["height"]
    assert fitted["scale_applied"] is True
    assert fitted["extent"]["low"][2] == pytest.approx(0.0, abs=1e-4)
    assert fitted["extent"]["high"][2] == pytest.approx(2.0, abs=1e-4)  # the height of the Arm mesh
    low, high = fitted["extent"]["low"], fitted["extent"]["high"]
    assert (low[0] + high[0]) / 2 == pytest.approx(0.0, abs=1e-4)
    assert shots["none"]["extent"]["high"][2] != pytest.approx(2.0, abs=0.01)
    assert shots["none"]["bones"] == fitted["bones"]
    assert "human" in shots["unknown_type"] and "unicorn" in shots["unknown_type"]


def test_a_generated_rigify_rig_is_exported_with_its_deform_bones_as_joints(rigs, tmp_path):
    built, _ = run_tool(
        rigs["unbound"], "rig-build", "--object", "Arm", "--rigify-metarig", "human", "--rigify-fit", "height",
        "--rigify-generate", "--set", "rig.armature_name={name}_Rig", "--set", "rig.rigify.metarig_name={name}_Meta",
        "--save", tmp_path / "generated.blend",
    )
    measurements = built["measurements"]
    assert built["asset"] == "Arm_Rig" and built["metarig"] == "Arm_Meta"
    assert measurements["deform_bones"] == len(measurements["deform_bone_names"]) > 0
    assert all(name.startswith("DEF-") for name in measurements["deform_bone_names"])
    assert measurements["bones"] > 3 * measurements["deform_bones"]  # controls, mechanics and tweaks come with it

    bound, _ = run_tool(
        tmp_path / "generated.blend", "rig-bind", "--object", "Arm", "--method", "automatic_weights",
        "--set", "rig.armature_name={name}_Rig", "--save", tmp_path / "bound.blend",
    )
    assert bound["bound"] is True and bound["measurements"]["vertices_unweighted"] == 0

    result, _ = run_tool(
        tmp_path / "bound.blend", "export", "--object", "Arm_Rig", "--profile", UNITY_EXPORT_PROFILE, "--class", "prop",
        "--output-dir", tmp_path, *SKIN_EXPORT,
    )
    document = gltf.read_gltf(result["path"])
    assert result["verified"] is True
    assert len(document["skins"]) == 1
    assert len(document["skins"][0]["joints"]) == measurements["deform_bones"]
    assert_valid_gltf(result["path"])
