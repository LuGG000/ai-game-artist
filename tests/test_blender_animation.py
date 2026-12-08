"""Tests of animated assets: the test arm with two actions."""
import pytest

from blender_run import BLENDER, SCRIPTS, UNITY_EXPORT_PROFILE, run_blender, run_tool
from gameart import gltf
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
    assert sorted(entry["name"] for entry in gltf.read_gltf(result["path"])["animations"]) == ["Bend", "Raise"]
