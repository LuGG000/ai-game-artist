"""Tests of animated assets: the test arm with two actions."""
import json
import math
from pathlib import Path

import pytest

from blender_run import BLENDER, SCRIPTS, UNITY_EXPORT_PROFILE, run_blender, run_tool
from gameart import gltf
from png_reader import read_png
from test_blender_rig import SKIN_EXPORT, rigs  # noqa: F401  (the fixture that builds and binds the arm)

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

ANIMATED_EXPORT = (*SKIN_EXPORT, "--set", "export.animations=true")


@pytest.fixture(scope="session")
def animated(rigs, tmp_path_factory):  # noqa: F811
    blend = tmp_path_factory.mktemp("animated") / "animated.blend"
    run_blender(SCRIPTS / "add_arm_clips.py", "--output", blend, blend=rigs["blend"])
    return blend


def test_an_asset_exported_with_its_animations_is_compared_in_rest_pose(animated, tmp_path):
    result, _ = run_tool(
        animated, "export", "--object", "Arm_Armature", "--profile", UNITY_EXPORT_PROFILE, "--class", "prop",
        "--output-dir", tmp_path, *ANIMATED_EXPORT,
    )

    assert [check for check in result["export_checks"] if not check["equal"]] == []
    assert result["verified"] is True and result["passed"] is True
    measured = gltf.measure(result["path"])["measurements"]
    clips = dict(zip(measured["animation_names"], measured["animation_seconds"]))
    assert clips == {"Bend": pytest.approx(1.0, abs=1e-4), "Raise": pytest.approx(0.5, abs=1e-4)}
    # The exporter writes a key at frame / frames per second: an action that starts on frame 1 starts late.
    assert measured["animation_start_seconds"] == [pytest.approx(1 / 24, abs=1e-4)] * 2


def clip_check(blend, *args, expected_exit=0):
    documents, completed = run_tool(
        blend, "clip-check", "--object", "Arm_Armature", *args, expected_exit=expected_exit
    )
    return ({document["action"]: document for document in documents} if documents else None), completed


def test_a_clip_is_measured_by_its_length_its_loop_and_the_ground(animated):
    clips, _ = clip_check(animated, "--all-actions")

    bend, raised = clips["Bend"]["measurements"], clips["Raise"]["measurements"]
    assert clips["Bend"]["asset"] == "Arm_Armature|Bend"
    assert (bend["clip_frames"], bend["clip_frames_per_second"], bend["clip_seconds"]) == (24, 24.0, 1.0)
    assert bend["clip_first_frame"] == 1
    assert (raised["clip_frames"], raised["clip_seconds"]) == (12, 0.5)
    assert bend["clip_loop_gap"] == 0  # 45 degrees on the first and on the last frame
    # Raise ends 90 degrees from where it starts: the rim of the tip, 1 m from the joint, moves by sqrt(2) times
    # its distance from the axis of the joint, which is between 1 and sqrt(1.01) m.
    assert math.sqrt(2) - 1e-4 <= raised["clip_loop_gap"] <= math.sqrt(2 * 1.01) + 1e-4
    assert (bend["clip_lowest_point_min"], bend["clip_lowest_point_max"]) == (0, 0)  # the base stays on the ground
    assert "clip_contact_speed_mean" not in bend


def test_the_worst_frame_of_a_clip_deforms_like_the_same_pose_in_the_pose_test(animated):
    clips, _ = clip_check(animated, "--action", "Bend")

    bend = clips["Bend"]["measurements"]  # its frame 13 is the pose bend90 of the pose test
    assert bend["clip_volume_ratio_min"] == pytest.approx(0.9375, abs=0.005)
    assert bend["clip_volume_ratio_max"] < 1.0
    assert bend["clip_stretch_max"] == pytest.approx(1.2166, abs=0.01)
    assert bend["clip_compress_max"] == pytest.approx(1.3208, abs=0.01)
    assert (bend["clip_self_intersections_max"], bend["clip_face_flips_max"]) == (0, 0)


def test_the_parts_on_the_ground_have_a_speed_when_a_contact_height_is_given(animated, tmp_path):
    clips, _ = clip_check(animated, "--action", "Bend", "--contact-height", "0.01")
    state = run_blender(SCRIPTS / "clip_state.py", tmp_path, blend=animated)
    found = json.loads(next(line for line in state.stdout.splitlines() if line.startswith("clip ")).split(" ", 1)[1])

    assert clips["Bend"]["measurements"]["clip_contact_speed_max"] == 0  # the base of the arm does not move
    assert clips["Bend"]["measurements"]["clip_frames_without_contact"] == 0
    # 0.1 per frame at 24 frames per second; the vertex in the air does not count; the last step has no contact.
    assert found["speed"] == {
        "clip_frames_without_contact": 1, "clip_contact_speed_mean": 2.4, "clip_contact_speed_max": 2.4,
    }
    assert found["changed"] == {}  # pose, action, frame and data are as before measuring and rendering


def test_a_rule_judges_every_clip_on_its_own(animated, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({
        "name": "clip-test",
        "classes": {"any": {"match": "*", "rules": {"clip_loop_gap": {"max": 0.001}}}},
    }), encoding="utf-8")

    clips, _ = clip_check(animated, "--all-actions", "--profile", profile, expected_exit=1)

    assert (clips["Bend"]["passed"], clips["Raise"]["passed"]) == (True, False)


def test_a_clip_is_rendered_as_a_strip_of_frames_and_a_video_per_view(animated, tmp_path):
    results, _ = run_tool(
        animated, "clip-look", "--object", "Arm_Armature", "--action", "Bend", "--frames", "3",
        "--views", "front,left", "--environment", "flat", "--size", "64", "--video", "--output-dir", tmp_path,
    )

    (result,) = results
    assert result["frames"] == [1, 13, 25]
    assert [Path(path).name for path in result["strips"]] == [
        "Arm_Armature_Bend_front.png", "Arm_Armature_Bend_left.png",
    ]
    for strip in result["strips"]:
        image = read_png(strip)
        assert (image.width, image.height) == (3 * 64, 64)
    assert [Path(path).name for path in result["videos"]] == [
        "Arm_Armature_Bend_front.mp4", "Arm_Armature_Bend_left.mp4",
    ]
    assert all(Path(path).stat().st_size > 0 for path in result["videos"])


def test_the_arm_moves_in_the_strip(animated, tmp_path):
    results, _ = run_tool(
        animated, "clip-look", "--object", "Arm_Armature", "--action", "Raise", "--frames", "2",
        "--views", "left", "--environment", "flat", "--size", "64", "--output-dir", tmp_path,
    )

    rows = read_png(results[0]["strips"][0]).rows
    first, last = ([row[start:start + 64] for row in rows] for start in (0, 64))
    assert results[0]["videos"] == []
    assert first != last  # bent on the first frame, straight on the last, seen by a camera that does not move


def test_clip_commands_name_what_is_missing(animated):
    _, completed = clip_check(animated, expected_exit=2)
    assert "--action" in completed.stderr

    _, completed = clip_check(animated, "--action", "Jump", expected_exit=2)
    assert "Jump" in completed.stderr and "Bend" in completed.stderr

    _, completed = run_tool(animated, "clip-check", "--object", "Arm_Plain", "--all-actions", expected_exit=2)
    assert "armature" in completed.stderr

    _, completed = run_tool(
        animated, "clip-look", "--object", "Arm_Armature", "--action", "Bend", "--frames", "1", "--views", "front",
        "--environment", "flat", "--output-dir", "unused", expected_exit=2,
    )
    assert "at least 2 frames" in completed.stderr
