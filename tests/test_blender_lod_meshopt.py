"""Tests of the LOD method that keeps the texture in place (gltfpack) and of the comparison of a level with level 0."""
import json
import math
import os

import pytest

from blender_run import BLENDER, SCRIPTS, run_blender, run_tool

GLTFPACK = os.environ.get("GAMEART_GLTFPACK")
pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")
needs_gltfpack = pytest.mark.skipif(not GLTFPACK, reason="GAMEART_GLTFPACK is not set")

LOD_NAME = ("--name-pattern", "{name}_LOD{index}")
KEEP = ("--preserve-uv-seams", "--preserve-sharp", "--no-preserve-boundaries")
RATIO_TOLERANCE = 0.02
RED_TO_BLUE = math.sqrt(255 ** 2 + 255 ** 2)  # distance of the two colours in sRGB


def meshopt(*extra):
    return ("--method", "meshopt", "--gltfpack", GLTFPACK, *KEEP, *LOD_NAME, *extra)


@pytest.fixture(scope="session")
def cases(tmp_path_factory):
    folder = tmp_path_factory.mktemp("simplify_cases")
    blend = folder / "cases.blend"
    run_blender(SCRIPTS / "build_simplify_cases.py", "--output", blend, "--textures", folder)
    return blend


def test_the_difference_of_two_surfaces_is_their_distance_and_the_distance_of_their_colours():
    completed = run_blender(SCRIPTS / "lod_difference.py")
    line = next(line for line in completed.stdout.splitlines() if line.startswith("difference "))
    found = json.loads(line.split(" ", 1)[1])

    assert found["same"] == [
        {"surface_distance_max": 0.0, "base_color_error_mean": 0.0, "base_color_error_p95": 0.0}, None
    ]
    moved, reason = found["moved"]
    assert reason is None
    assert moved["surface_distance_max"] == pytest.approx(0.25, abs=1e-6)
    assert moved["base_color_error_mean"] == pytest.approx(RED_TO_BLUE, abs=1e-3)
    assert moved["base_color_error_p95"] == pytest.approx(RED_TO_BLUE, abs=1e-3)
    bare, reason = found["bare"]
    assert bare == {"surface_distance_max": 0.0}
    assert "without a material" in reason


def test_every_method_reports_how_far_the_levels_are_from_level_0_and_a_rule_can_judge_it(cases, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({
        "name": "lod-difference-test",
        "classes": {"any": {
            "match": "*",
            "settings": {"lod": {"name": "{name}_LOD{index}", "method": "collapse", "levels": [{"ratio": 0.5}]}},
            "rules": {"lod_base_color_error_mean": {"max": 1}, "lod_surface_distance_max": {"max": 1}},
        }},
    }), encoding="utf-8")

    result, _ = run_tool(cases, "lod", "--object", "Bumpy", "--profile", profile, expected_exit=1)

    measured = result["measurements"]
    assert measured["lod_surface_distance_max"][0] == 0
    assert 0 < measured["lod_surface_distance_max"][1] < 0.1
    assert measured["lod_base_color_error_mean"][0] == 0
    assert measured["lod_base_color_error_mean"][1] > 1
    assert result["levels"][1]["difference"]["base_color_error_mean"] == measured["lod_base_color_error_mean"][1]
    failed = {rule["id"] for rule in result["rules"] if rule["status"] == "fail"}
    assert failed == {"lod_base_color_error_mean"}


def test_levels_of_a_mesh_without_material_say_why_no_colour_was_compared(cases):
    result, _ = run_tool(cases, "lod", "--object", "Box_Groups", "--ratios", "0.5", "--method", "collapse", *LOD_NAME)

    assert "lod_base_color_error_mean" not in result["measurements"]
    assert result["measurements"]["lod_surface_distance_max"][0] == 0
    assert "without a material" in result["base_color_not_compared"]


@needs_gltfpack
def test_meshopt_levels_reach_the_ratios_and_stay_closed_with_their_uvs_and_seams(cases):
    result, _ = run_tool(cases, "lod", "--object", "Bumpy", "--ratios", "0.5,0.25", *meshopt("--error-limit", "1"))

    assert result["method"] == "meshopt"
    for level, requested in zip(result["levels"][1:], (0.5, 0.25)):
        assert level["ratio"] == pytest.approx(requested, abs=RATIO_TOLERANCE)
        measured = level["measurements"]
        assert measured["boundary_edges"] == 0  # the vertices glTF splits at the seam are welded again
        assert measured["non_manifold_edges"] == 0
        assert measured["uv_layers"] == 1
        assert measured["uv_seams"] > 0
        assert measured["material_names"] == ["M_Checker"]


@needs_gltfpack
def test_meshopt_keeps_a_patterned_texture_closer_to_level_0_than_collapse(cases):
    levels = ("--object", "Bumpy", "--ratios", "0.5,0.25")

    kept, _ = run_tool(cases, "lod", *levels, *meshopt("--error-limit", "1"))
    moved, _ = run_tool(cases, "lod", *levels, "--method", "collapse", *LOD_NAME)

    for index in (1, 2):
        kept_error = kept["measurements"]["lod_base_color_error_mean"][index]
        assert kept_error < 0.6 * moved["measurements"]["lod_base_color_error_mean"][index]


@needs_gltfpack
def test_the_round_trip_carries_hard_edges_materials_and_the_uv_layer(cases, tmp_path):
    saved = tmp_path / "box.blend"
    result, _ = run_tool(
        cases, "lod", "--object", "Box_Two", "--ratios", "1", *meshopt("--error-limit", "0.01"), "--save", saved
    )
    state = run_blender(SCRIPTS / "simplify_state.py", "Box_Two_LOD1", blend=saved)
    level = json.loads(next(line for line in state.stdout.splitlines() if line.startswith("state ")).split(" ", 1)[1])

    measured = result["levels"][1]["measurements"]
    assert (measured["vertices"], measured["triangles"]) == (8, 12)
    assert measured["sharp_edges"] == 12  # the twelve edges of the cube; the diagonals of its faces are smooth
    assert measured["material_names"] == ["M_White", "M_Red"]
    assert result["measurements"]["lod_base_color_error_mean"] == [0, 0]  # every face kept its material
    assert result["measurements"]["lod_surface_distance_max"] == [0, 0]
    assert level["uv_layers"] == ["Layout"]
    assert level["corner_normals_are_face_normals"] is True
    assert level["leftovers"] == []


@needs_gltfpack
def test_meshopt_stops_at_the_error_limit_instead_of_reaching_the_ratio(cases):
    result, _ = run_tool(cases, "lod", "--object", "Bumpy", "--ratios", "0.1", *meshopt("--error-limit", "0.001"))

    assert result["levels"][1]["requested"] == {"ratio": 0.1}
    assert result["levels"][1]["ratio"] > 0.5


@needs_gltfpack
def test_meshopt_needs_its_settings_and_refuses_what_it_cannot_carry(cases):
    build = ("--object", "Bumpy", "--ratios", "0.5", "--method", "meshopt", "--gltfpack", GLTFPACK, *LOD_NAME)

    _, completed = run_tool(cases, "lod", *build, *KEEP, expected_exit=2)
    assert "lod.error_limit" in completed.stderr

    _, completed = run_tool(cases, "lod", *build, "--error-limit", "1", expected_exit=2)
    assert "lod.preserve_uv_seams" in completed.stderr

    _, completed = run_tool(
        cases, "lod", *build, "--error-limit", "1", "--preserve-uv-seams", "--no-preserve-sharp",
        "--no-preserve-boundaries", expected_exit=2,
    )
    assert "one switch" in completed.stderr

    _, completed = run_tool(cases, "lod", *build, *KEEP, "--error-limit", "2", expected_exit=2)
    assert "lod.error_limit" in completed.stderr

    _, completed = run_tool(
        cases, "lod", "--object", "Box_Groups", "--ratios", "0.5", *meshopt("--error-limit", "1"), expected_exit=2
    )
    assert "vertex groups" in completed.stderr


def test_meshopt_without_gltfpack_is_a_usage_error_that_says_where_to_name_it(cases, tmp_path):
    _, completed = run_tool(
        cases, "lod", "--object", "Bumpy", "--ratios", "0.5", "--method", "meshopt", *KEEP, *LOD_NAME,
        "--error-limit", "1", "--gltfpack", tmp_path / "missing.exe", expected_exit=2,
    )

    assert "--gltfpack" in completed.stderr
