"""Tests of exporting from Blender and checking the exported files against their source."""
import json
import subprocess

import pytest

from blender_run import (
    BLENDER, GODOT_EXPORT_PROFILE, MODEL_CRATE, SCRIPTS, UNITY_EXPORT_PROFILE, UNREAL_EXPORT_PROFILE, VALIDATOR,
    run_blender, run_tool,
)
from gameart import gltf

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

FBX_ARGUMENTS = (
    "--set", "export.format=FBX", "--set", "export.file_name={name}.fbx",
    "--set", "export.fbx.axis_forward=-Z", "--set", "export.fbx.axis_up=Y", "--set", "export.fbx.global_scale=1",
    "--set", "export.fbx.apply_unit_scale=true", "--set", "export.fbx.mesh_smooth_type=FACE",
)


@pytest.fixture(scope="session")
def scene(tmp_path_factory):
    blend = tmp_path_factory.mktemp("export_scene") / "export_scene.blend"
    run_blender(SCRIPTS / "build_export_scene.py", "--output", blend)
    return blend


@pytest.fixture(scope="session")
def crate(tmp_path_factory):
    blend = tmp_path_factory.mktemp("crate") / "crate.blend"
    run_blender(MODEL_CRATE, "--output", blend)
    return blend


def export(blend, tmp_path, *args, expected_exit=0):
    return run_tool(blend, "export", "--profile", UNITY_EXPORT_PROFILE, "--output-dir", tmp_path, *args,
                    expected_exit=expected_exit)


def failed_checks(result):
    return [check["id"] for check in result["export_checks"] if not check["equal"]]


def node_names(path):
    return {node.get("name") for node in gltf.read_gltf(path)["nodes"]}


def assert_valid_gltf(path):
    if VALIDATOR:
        report = json.loads(subprocess.run([VALIDATOR, "-o", str(path)], capture_output=True, text=True).stdout)
        assert report["issues"]["numErrors"] == 0


def test_a_cube_is_exported_and_verified_with_the_unity_example(scene, tmp_path):
    result, _ = export(scene, tmp_path, "--object", "SM_Cube_01")

    assert result["verified"] is True
    assert result["passed"] is True
    assert result["path"] == str(tmp_path / "SM_Cube_01.glb")
    measured = gltf.measure(result["path"])["measurements"]
    assert measured["triangles"] == 12
    assert measured["has_tangents"] is True
    assert {check["reader"] for check in result["export_checks"]} == {"gltf", "blender"}
    assert result["measurements"]["export_triangles_delta"] == 0
    assert result["vertices"]["source"] == 8 and result["vertices"]["gltf"] >= 8
    assert_valid_gltf(result["path"])


def test_the_crate_is_exported_and_verified_with_the_unity_example(crate, tmp_path):
    result, _ = export(crate, tmp_path, "--object", "SM_Crate_01")

    assert result["verified"] is True
    assert result["measurements"] == {
        "export_checks_failed": 0, "export_triangles_delta": 0, "export_materials_delta": 0,
        "export_bounds_max_delta": 0.0, "export_pivot_delta": 0.0, "export_uv_layers_delta": 0,
    }
    assert gltf.measure(result["path"])["measurements"]["triangles"] == 780
    assert_valid_gltf(result["path"])


def test_an_unapplied_modifier_is_exported_as_the_evaluated_mesh(scene, tmp_path):
    result, _ = export(scene, tmp_path, "--object", "SM_Array_01")

    assert result["verified"] is True
    assert gltf.measure(result["path"])["measurements"]["triangles"] == 24
    assert gltf.measure(result["path"])["measurements"]["bounds_x"] == pytest.approx(2.0)


def test_a_file_that_differs_from_the_source_fails_the_verification(scene, tmp_path):
    result, _ = export(
        scene, tmp_path, "--object", "SM_Array_01", "--set", "export.apply_modifiers=false",
        "--set", "export.triangulate=false", expected_exit=1,
    )

    assert result["verified"] is False
    assert {"triangles", "bounds_x"} <= set(failed_checks(result))
    assert result["measurements"]["export_triangles_delta"] == 12
    assert result["measurements"]["export_bounds_max_delta"] == pytest.approx(1.0)
    assert result["passed"] is False


@pytest.mark.parametrize("y_up", ["true", "false"])
def test_the_axis_conversion_is_part_of_the_comparison(scene, tmp_path, y_up):
    result, _ = export(scene, tmp_path, "--object", "SM_Box_01", "--set", f"export.y_up={y_up}")

    assert result["verified"] is True
    exported = gltf.measure(result["path"])["measurements"]
    axes = (1.0, 3.0, 2.0) if y_up == "true" else (1.0, 2.0, 3.0)
    assert (exported["bounds_x"], exported["bounds_y"], exported["bounds_z"]) == pytest.approx(axes)
    assert ("pivot_to_lowest_point" in [check["id"] for check in result["export_checks"]]) == (y_up == "true")


def test_a_collection_is_exported_as_one_file_per_asset(scene, tmp_path):
    results, completed = export(
        scene, tmp_path, "--collection", "Props", "--set", "export.directory={class}",
        "--set", "export.file_name=X_{name}.glb",
    )

    assert [result["asset"] for result in results] == ["SM_Array_01", "SM_Box_01", "SM_Cube_01"]
    assert all(result["verified"] for result in results)
    assert sorted(path.name for path in (tmp_path / "prop").iterdir()) == [
        "X_SM_Array_01.glb", "X_SM_Box_01.glb", "X_SM_Cube_01.glb",
    ]


def test_excluded_collections_are_not_in_the_file(scene, tmp_path):
    result, _ = export(scene, tmp_path, "--object", "SM_Cube_01")
    names = node_names(result["path"])

    assert "SM_Cube_01" in names
    assert not {"REF_Child", "REF_Plane"} & names
    assert gltf.measure(result["path"])["measurements"]["triangles"] == 12

    results, completed = export(scene, tmp_path / "all", "--all-meshes", "--class", "prop")
    assert "REF_Plane" not in [result["asset"] for result in results]
    assert "skipped 'REF_Plane'" in completed.stderr


def test_an_fbx_is_checked_by_importing_it_again(scene, tmp_path):
    result, _ = export(scene, tmp_path, "--object", "SM_Box_01", "--verify", *FBX_ARGUMENTS)

    assert result["format"] == "FBX"
    assert result["verified"] is True
    assert {check["reader"] for check in result["export_checks"]} == {"blender"}
    assert result["path"].endswith("SM_Box_01.fbx")


def test_the_godot_example_exports_a_glb_whose_collision_node_is_named_by_the_profile(crate, tmp_path):
    hulled = tmp_path / "hulled.blend"
    run_tool(crate, "collision", "--object", "SM_Crate_01", "--profile", GODOT_EXPORT_PROFILE, "--save", hulled)

    result, _ = run_tool(
        hulled, "export", "--object", "SM_Crate_01", "--profile", GODOT_EXPORT_PROFILE, "--output-dir", tmp_path / "out"
    )

    assert result["format"] == "GLB"
    assert result["verified"] is True
    assert result["passed"] is True
    assert "SM_Crate_01-convcolonly" in node_names(result["path"])
    assert_valid_gltf(result["path"])


def test_the_unreal_example_writes_an_fbx_that_is_only_round_tripped_in_blender(crate, tmp_path):
    hulled = tmp_path / "hulled.blend"
    run_tool(crate, "collision", "--object", "SM_Crate_01", "--profile", UNREAL_EXPORT_PROFILE, "--save", hulled)

    result, _ = run_tool(
        hulled, "export", "--object", "SM_Crate_01", "--profile", UNREAL_EXPORT_PROFILE, "--verify",
        "--output-dir", tmp_path / "out",
    )

    assert result["format"] == "FBX"
    assert result["verified"] is True
    assert result["passed"] is True
    assert {check["reader"] for check in result["export_checks"]} == {"blender"}
    assert (tmp_path / "out" / "SM_Crate_01.fbx").stat().st_size > 0


def test_a_missing_setting_is_a_usage_error_that_names_the_key(scene, tmp_path):
    profile = json.loads(UNITY_EXPORT_PROFILE.read_text(encoding="utf-8"))
    del profile["classes"]["prop"]["settings"]["export"]["tangents"]
    profile["$schema"] = str(UNITY_EXPORT_PROFILE.parent.parent.parent / "schema" / "art-profile.schema.json")
    incomplete = tmp_path / "incomplete.json"
    incomplete.write_text(json.dumps(profile), encoding="utf-8")

    _, completed = run_tool(
        scene, "export", "--profile", incomplete, "--object", "SM_Cube_01", "--output-dir", tmp_path / "out",
        expected_exit=2,
    )
    assert "export.tangents" in completed.stderr
    assert not (tmp_path / "out").exists()

    _, completed = run_tool(
        scene, "export", "--profile", incomplete, "--object", "SM_Cube_01", "--output-dir", tmp_path / "out",
        "--set", "export.tangents=true",
    )
    assert (tmp_path / "out" / "SM_Cube_01.glb").exists()


def test_selection_active_object_and_mode_are_restored_and_nothing_is_left_behind(scene, tmp_path):
    completed = run_blender(
        SCRIPTS / "export_state.py", "--profile", UNITY_EXPORT_PROFILE, "--output-dir", tmp_path, blend=scene
    )
    line = next(line for line in completed.stdout.splitlines() if line.startswith("state "))
    state = json.loads(line.split(" ", 1)[1])

    assert state["verified"] is True
    assert state["before"] == state["after"]
    assert state["after"]["active"] == "SM_Cube_01"
    assert state["after"]["mode"] == "EDIT"
    assert state["after"]["selected"] == ["SM_Array_01"]
