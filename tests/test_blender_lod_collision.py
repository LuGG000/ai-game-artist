"""Tests of LOD levels, collision meshes, pivots and sockets on small meshes with hand-computed numbers."""
import json
import math
import subprocess

import pytest

from blender_run import (
    BLENDER, MODEL_CRATE, SCRIPTS, SMOKE_TEST_PROFILE, UNITY_EXPORT_PROFILE, VALIDATOR, run_blender, run_tool,
)
from gameart import gltf

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

RATIO_TOLERANCE = 0.02  # The Decimate modifier collapses edges; it ends within a few triangles of the request.
COLLISION_NAME = ("--set", "collision.name={name}_COL")
LOD_NAME = ("--set", "lod.name={name}_LOD{index}")
PLANAR_LEVEL = ("--method", "planar", "--set", 'lod.levels=[{"angle": 5}]', *LOD_NAME)


@pytest.fixture(scope="session")
def cases(tmp_path_factory):
    blend = tmp_path_factory.mktemp("lod_cases") / "lod_cases.blend"
    run_blender(SCRIPTS / "build_lod_cases.py", "--output", blend)
    return blend


@pytest.fixture(scope="session")
def crate(tmp_path_factory):
    blend = tmp_path_factory.mktemp("crate") / "crate.blend"
    run_blender(MODEL_CRATE, "--output", blend)
    return blend


def state_from(completed, prefix):
    line = next(line for line in completed.stdout.splitlines() if line.startswith(prefix + " "))
    return json.loads(line.split(" ", 1)[1])


def test_lod_levels_reach_the_requested_ratios(cases):
    result, _ = run_tool(
        cases, "lod", "--object", "Ico", "--ratios", "0.5,0.25", "--set", "lod.method=collapse", *LOD_NAME
    )

    assert [level["name"] for level in result["levels"]] == ["Ico_LOD0", "Ico_LOD1", "Ico_LOD2"]
    assert result["measurements"]["lod_levels"] == 3
    assert result["measurements"]["lod_triangles"][0] == 1280
    for level, requested in zip(result["levels"][1:], (0.5, 0.25)):
        assert level["requested"] == {"ratio": requested}
        assert level["ratio"] == pytest.approx(requested, abs=RATIO_TOLERANCE)
        assert level["triangles"] == level["measurements"]["triangles"]
    assert result["measurements"]["lod_ratios"] == [level["ratio"] for level in result["levels"]]


def test_a_level_can_ask_for_triangles_and_levels_can_come_from_the_profile(cases, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({
        "name": "lod-test",
        "classes": {"any": {
            "match": "*",
            "settings": {"lod": {
                "name": "{name}_LOD{index}", "method": "collapse", "levels": [{"triangles": 400}, {"ratio": 0.1}],
            }},
            "rules": {"lod_levels": {"equals": 3}, "lod_triangles": {"max": 1280}},
        }},
    }), encoding="utf-8")

    result, _ = run_tool(cases, "lod", "--object", "Ico", "--profile", profile)

    assert result["passed"] is True
    assert result["levels"][1]["triangles"] == pytest.approx(400, abs=RATIO_TOLERANCE * 400)
    assert result["levels"][2]["ratio"] == pytest.approx(0.1, abs=RATIO_TOLERANCE)


def test_building_levels_again_replaces_them_and_leaves_lod0_untouched(cases):
    completed = run_blender(SCRIPTS / "lod_idempotence.py", blend=cases)
    first, second, fewer = state_from(completed, "shots")

    assert first["objects"] == ["Ico", "Ico_LOD0", "Ico_LOD1", "Ico_LOD2"]
    assert first["parents"] == {"Ico": None, "Ico_LOD0": "Ico", "Ico_LOD1": "Ico", "Ico_LOD2": "Ico"}
    assert second == first
    assert fewer["objects"] == ["Ico", "Ico_LOD0", "Ico_LOD1"]
    assert fewer["meshes"] == ["Ico", "Ico_LOD1"]
    assert fewer["lod0_vertices"] == first["lod0_vertices"]


def test_planar_levels_keep_the_seams_that_are_asked_for(cases):
    kept, _ = run_tool(
        cases, "lod", "--object", "Grid_Seam", *PLANAR_LEVEL,
        "--preserve-uv-seams", "--preserve-sharp", "--preserve-boundaries",
    )
    merged, _ = run_tool(
        cases, "lod", "--object", "Grid_Seam", *PLANAR_LEVEL,
        "--no-preserve-uv-seams", "--no-preserve-sharp", "--preserve-boundaries",
    )

    assert kept["levels"][0]["measurements"]["uv_seams"] == 8
    assert kept["levels"][1]["measurements"]["uv_seams"] == 1  # the eight collinear seam edges are one edge now
    assert kept["levels"][1]["triangles"] == 4  # two quads, one on each side of the seam
    assert merged["levels"][1]["measurements"]["uv_seams"] == 0
    assert merged["levels"][1]["triangles"] == 2


def test_a_saved_file_carries_the_levels_into_the_next_command(cases, tmp_path):
    saved = tmp_path / "saved.blend"
    run_tool(
        cases, "lod", "--object", "Ico", "--ratios", "0.5", "--set", "lod.method=collapse", *LOD_NAME, "--save", saved
    )

    measured, _ = run_tool(saved, "measure", "--object", "Ico")
    whole, _ = run_tool(saved, "measure", "--object", "Ico", "--all-levels")

    assert measured["measurements"]["triangles"] == 1280
    assert whole["measurements"]["triangles"] == 1280 + 640


def test_levels_with_another_name_pattern_are_found_again_by_collision_and_export(crate, tmp_path):
    first, second, collided = (tmp_path / name for name in ("first.blend", "second.blend", "collided.blend"))
    build = ("--object", "SM_Crate_01", "--ratios", "0.5,0.25", "--set", "lod.method=collapse")
    pattern = ("--set", "lod.name={name}.lod{index}")

    built, _ = run_tool(crate, "lod", *build, *pattern, "--save", first)
    rebuilt, _ = run_tool(first, "lod", *build, *pattern, "--save", second)
    hull, _ = run_tool(
        second, "collision", "--object", "SM_Crate_01.lod1", "--kind", "convex_hull", *COLLISION_NAME,
        "--save", collided,
    )
    exported, _ = run_tool(
        collided, "export", "--object", "SM_Crate_01", "--profile", UNITY_EXPORT_PROFILE,
        "--output-dir", tmp_path / "out",
    )

    names = ["SM_Crate_01.lod0", "SM_Crate_01.lod1", "SM_Crate_01.lod2"]
    assert [level["name"] for level in built["levels"]] == names
    assert [level["name"] for level in rebuilt["levels"]] == names
    assert hull["collision"] == "SM_Crate_01_COL"  # a level, found without knowing the pattern, leads to its root
    nodes = gltf.read_gltf(exported["path"])["nodes"]
    (root,) = (node for node in nodes if node["name"] == "SM_Crate_01")
    assert sorted(nodes[child]["name"] for child in root["children"]) == sorted([*names, "SM_Crate_01_COL"])


def test_a_level_name_pattern_without_index_or_a_missing_one_is_a_usage_error(cases):
    build = ("--object", "Ico", "--ratios", "0.5", "--set", "lod.method=collapse")

    _, completed = run_tool(cases, "lod", *build, "--set", "lod.name={name}_LOD", expected_exit=2)
    assert "lod.name" in completed.stderr
    assert "{index}" in completed.stderr

    _, completed = run_tool(cases, "lod", *build, expected_exit=2)
    assert "lod.name" in completed.stderr


def test_unsubdivide_levels_reduce_a_grid(cases):
    result, _ = run_tool(
        cases, "lod", "--object", "Grid_Seam", "--method", "unsubdivide", "--set", 'lod.levels=[{"iterations": 1}]',
        *LOD_NAME,
    )

    assert 0 < result["levels"][1]["triangles"] < result["levels"][0]["triangles"]
    assert result["levels"][1]["requested"] == {"iterations": 1}


def test_an_option_the_method_cannot_honour_is_a_usage_error(cases):
    _, completed = run_tool(
        cases, "lod", "--object", "Ico", "--method", "collapse", "--ratios", "0.5", "--preserve-uv-seams", *LOD_NAME,
        expected_exit=2,
    )
    assert "lod.preserve_uv_seams" in completed.stderr

    _, completed = run_tool(cases, "lod", "--object", "Ico", *PLANAR_LEVEL, expected_exit=2)
    assert "lod.preserve_uv_seams" in completed.stderr

    _, completed = run_tool(
        cases, "lod", "--object", "Ico", "--method", "planar", "--ratios", "0.5", expected_exit=2, *LOD_NAME,
        *("--preserve-uv-seams", "--preserve-sharp", "--preserve-boundaries"),
    )
    assert "'angle'" in completed.stderr


def test_the_convex_hull_of_a_cube_is_the_cube(cases):
    result, _ = run_tool(cases, "collision", "--object", "Cube_Hull", "--kind", "convex_hull", *COLLISION_NAME)

    assert result["collision"] == "Cube_Hull_COL"
    measurements = result["measurements"]
    assert measurements["collision_triangles"] == 12
    assert measurements["collision_max_distance"] == pytest.approx(0.0, abs=1e-5)
    assert measurements["collision_volume_ratio"] == pytest.approx(1.0, abs=1e-5)
    assert [measurements[f"collision_bounds_{axis}"] for axis in "xyz"] == pytest.approx([1.0, 1.0, 1.0])


def test_the_hull_of_an_l_shape_is_measured_against_hand_computed_values(cases):
    hull, _ = run_tool(cases, "collision", "--object", "L_Shape", "--kind", "convex_hull", *COLLISION_NAME)
    box, _ = run_tool(cases, "collision", "--object", "L_Shape", "--kind", "box", *COLLISION_NAME)

    # The hull cuts the notch of the L with a slanted face: the footprint of 3 m2 becomes 3.5 m2, in a box of 4 m2.
    assert hull["measurements"]["collision_volume_ratio"] == pytest.approx(3.5 / 4.0, abs=1e-5)
    # The edge of the notch, at mid height 1 m, is 1 m from the top and bottom and 1/sqrt(2) m from the slanted face.
    assert hull["measurements"]["collision_max_distance"] == pytest.approx(1 / math.sqrt(2), abs=1e-4)
    assert box["measurements"]["collision_volume_ratio"] == pytest.approx(1.0, abs=1e-5)
    assert box["measurements"]["collision_triangles"] == 12
    # The notch edge is 1 m from the box faces x = 2 and y = 2, and 1 m from the top and the bottom.
    assert box["measurements"]["collision_max_distance"] == pytest.approx(1.0, abs=1e-4)


def test_a_decimated_hull_respects_the_triangle_limit(cases):
    result, _ = run_tool(
        cases, "collision", "--object", "Ico", "--kind", "decimated_hull", "--max-triangles", 100, *COLLISION_NAME
    )
    full, _ = run_tool(cases, "collision", "--object", "Ico", "--kind", "convex_hull", *COLLISION_NAME)

    assert 4 <= result["measurements"]["collision_triangles"] <= 100
    assert full["measurements"]["collision_triangles"] == 1280
    assert 0.0 < result["measurements"]["collision_volume_ratio"] <= full["measurements"]["collision_volume_ratio"]


def test_missing_collision_settings_are_usage_errors_that_name_the_key(cases):
    _, completed = run_tool(cases, "collision", "--object", "Cube_Hull", "--kind", "box", expected_exit=2)
    assert "collision.name" in completed.stderr

    _, completed = run_tool(
        cases, "collision", "--object", "Cube_Hull", "--kind", "decimated_hull", *COLLISION_NAME, expected_exit=2
    )
    assert "collision.max_triangles" in completed.stderr

    _, completed = run_tool(cases, "collision", "--object", "Cube_Hull", *COLLISION_NAME, expected_exit=2)
    assert "collision.kind" in completed.stderr


def test_the_pivot_moves_to_the_base_without_moving_the_geometry(cases):
    before, _ = run_tool(cases, "measure", "--object", "Cube_Shifted")
    result, _ = run_tool(cases, "pivot", "--object", "Cube_Shifted", "--origin", "base_center")

    assert before["measurements"]["pivot_to_lowest_point"] == pytest.approx(3.0)
    assert before["measurements"]["pivot_to_center_xy"] == pytest.approx(math.hypot(2.0, 1.0))
    assert result["measurements"]["pivot_to_lowest_point"] == pytest.approx(0.0, abs=1e-5)
    assert result["measurements"]["pivot_to_center_xy"] == pytest.approx(0.0, abs=1e-5)
    assert result["origin"] == pytest.approx([12.0, 1.0, 3.0])
    assert result["world_bounds_shift"] == pytest.approx(0.0, abs=1e-5)
    for axis in ("bounds_x", "bounds_y", "bounds_z"):
        assert result["measurements"][axis] == pytest.approx(before["measurements"][axis])


def test_children_stay_in_place_when_the_pivot_moves_and_transforms_are_applied(cases):
    completed = run_blender(SCRIPTS / "pivot_state.py", blend=cases)
    shots = state_from(completed, "shots")

    assert shots["moved"]["origin"] == pytest.approx([12.0, 1.0, 3.0])
    assert shots["moved"]["marker"] == pytest.approx(shots["start"]["marker"], abs=1e-4)
    assert shots["moved"]["bounds"] == pytest.approx(shots["start"]["bounds"], abs=1e-4)

    assert shots["transformed"]["scale_applied"] is False and shots["transformed"]["rotation_applied"] is False
    applied = shots["applied"]
    assert applied["scale_applied"] is True and applied["rotation_applied"] is True
    assert applied["scale"] == [1.0, 1.0, 1.0]
    assert applied["location"] == shots["transformed"]["location"]
    assert applied["marker"] == pytest.approx(shots["transformed"]["marker"], abs=1e-4)
    assert applied["bounds"] == pytest.approx(shots["transformed"]["bounds"], abs=1e-4)
    assert applied["lowest"] == pytest.approx(shots["transformed"]["lowest"], abs=1e-4)


def test_apply_transforms_needs_a_part_to_apply_and_pivot_needs_an_origin(cases):
    _, completed = run_tool(cases, "apply-transforms", "--object", "Cube_Shifted", expected_exit=2)
    assert "--location" in completed.stderr

    _, completed = run_tool(cases, "pivot", "--object", "Cube_Shifted", expected_exit=2)
    assert "pivot.origin" in completed.stderr


def test_sockets_are_the_matching_empties_below_the_root_with_their_local_transform(cases):
    result, _ = run_tool(cases, "sockets", "--object", "Asset_Sockets", "--set", "sockets.pattern=SOCKET_*")

    assert result["measurements"] == {"sockets": 2, "socket_names": ["SOCKET_Hand", "SOCKET_Head"]}
    hand, head = result["sockets"]
    assert hand["location"] == pytest.approx([0.5, 0.0, 1.0])
    assert head["location"] == pytest.approx([0.0, 0.0, 2.0])
    assert head["rotation_degrees"] == pytest.approx([0.0, 0.0, 90.0], abs=1e-3)

    _, completed = run_tool(cases, "sockets", "--object", "Asset_Sockets", expected_exit=2)
    assert "sockets.pattern" in completed.stderr


def test_a_profile_rule_can_require_the_sockets_of_an_asset(cases, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({
        "name": "socket-test",
        "classes": {"any": {
            "match": "*",
            "settings": {"sockets": {"pattern": "SOCKET_*"}},
            "rules": {"sockets": {"min": 3}, "socket_names": {"allowed": ["SOCKET_Hand", "SOCKET_Head"]}},
        }},
    }), encoding="utf-8")

    result, _ = run_tool(cases, "sockets", "--object", "Asset_Sockets", "--profile", profile, expected_exit=1)

    assert [rule["status"] for rule in result["rules"]] == ["fail", "pass"]


def test_lods_collision_and_sockets_are_exported_under_one_root(crate, tmp_path):
    asset = tmp_path / "crate_asset.blend"
    completed = run_blender(SCRIPTS / "prepare_crate_asset.py", "--output", asset, blend=crate)
    prepared = state_from(completed, "prepared")
    assert prepared["lod_levels"] == 3

    result, _ = run_tool(
        asset, "export", "--object", "SM_Crate_01", "--profile", UNITY_EXPORT_PROFILE, "--output-dir", tmp_path / "out"
    )

    document = gltf.read_gltf(result["path"])
    nodes = document["nodes"]
    names = {node["name"] for node in nodes}
    assert {
        "SM_Crate_01", "SM_Crate_01_LOD0", "SM_Crate_01_LOD1", "SM_Crate_01_LOD2", "SM_Crate_01_COL", "SOCKET_Top",
    } <= names
    (root_index,) = document["scenes"][0]["nodes"]
    root = nodes[root_index]
    assert root["name"] == "SM_Crate_01"
    assert {nodes[child]["name"] for child in root["children"]} == {
        "SM_Crate_01_LOD0", "SM_Crate_01_LOD1", "SM_Crate_01_LOD2", "SM_Crate_01_COL", "SOCKET_Top",
    }
    assert result["verified"] is True
    expected_triangles = sum(prepared["lod_triangles"]) + prepared["collision_triangles"]
    assert gltf.measure(result["path"])["measurements"]["triangles"] == expected_triangles
    if VALIDATOR:
        report = json.loads(subprocess.run([VALIDATOR, "-o", result["path"]], capture_output=True, text=True).stdout)
        assert report["issues"]["numErrors"] == 0


@pytest.fixture(scope="session")
def crate_asset(crate, tmp_path_factory):
    """The crate with two LOD levels, a hull and a socket; the numbers of what `prepare_crate_asset.py` built."""
    blend = tmp_path_factory.mktemp("crate_asset") / "crate_asset.blend"
    completed = run_blender(SCRIPTS / "prepare_crate_asset.py", "--output", blend, blend=crate)
    return blend, state_from(completed, "prepared")


def test_measuring_an_asset_with_levels_gives_level_0_under_the_name_of_the_root(crate_asset):
    blend, prepared = crate_asset

    result, _ = run_tool(blend, "measure", "--object", "SM_Crate_01")

    assert result["measurements"]["name"] == "SM_Crate_01"
    assert result["measurements"]["triangles"] == prepared["lod_triangles"][0] == 780
    assert "lod_level" not in result["measurements"]


def test_all_levels_measures_the_sum_of_the_levels_and_the_collision_mesh(crate_asset):
    blend, prepared = crate_asset

    result, _ = run_tool(blend, "measure", "--object", "SM_Crate_01", "--all-levels")

    assert result["measurements"]["name"] == "SM_Crate_01"
    assert result["measurements"]["triangles"] == sum(prepared["lod_triangles"]) + prepared["collision_triangles"]
    assert "shells" not in result["measurements"]  # the levels lie in each other; shells are counted for level 0


def test_a_level_measured_directly_has_the_name_of_its_root_and_passes_the_name_rule(crate_asset):
    blend, prepared = crate_asset

    level_0, _ = run_tool(blend, "measure", "--object", "SM_Crate_01_LOD0", "--profile", SMOKE_TEST_PROFILE)
    level_1, _ = run_tool(blend, "measure", "--object", "SM_Crate_01_LOD1")

    assert level_0["passed"] is True
    assert level_0["asset"] == "SM_Crate_01"
    assert (level_0["measurements"]["name"], level_0["measurements"]["lod_level"]) == ("SM_Crate_01", 0)
    assert (level_1["measurements"]["name"], level_1["measurements"]["lod_level"]) == ("SM_Crate_01", 1)
    assert level_1["measurements"]["triangles"] == prepared["lod_triangles"][1]
