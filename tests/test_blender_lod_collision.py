"""Tests of LOD levels, collision meshes, pivots and sockets on small meshes with hand-computed numbers."""
import json

import pytest

from blender_run import BLENDER, SCRIPTS, run_blender, run_tool

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

RATIO_TOLERANCE = 0.02  # The Decimate modifier collapses edges; it ends within a few triangles of the request.
PLANAR_LEVEL = ("--method", "planar", "--set", 'lod.levels=[{"angle": 5}]')


@pytest.fixture(scope="session")
def cases(tmp_path_factory):
    blend = tmp_path_factory.mktemp("lod_cases") / "lod_cases.blend"
    run_blender(SCRIPTS / "build_lod_cases.py", "--output", blend)
    return blend


def state_from(completed, prefix):
    line = next(line for line in completed.stdout.splitlines() if line.startswith(prefix + " "))
    return json.loads(line.split(" ", 1)[1])


def test_lod_levels_reach_the_requested_ratios(cases):
    result, _ = run_tool(cases, "lod", "--object", "Ico", "--ratios", "0.5,0.25", "--set", "lod.method=collapse")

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
            "settings": {"lod": {"method": "collapse", "levels": [{"triangles": 400}, {"ratio": 0.1}]}},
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
    run_tool(cases, "lod", "--object", "Ico", "--ratios", "0.5", "--set", "lod.method=collapse", "--save", saved)

    measured, _ = run_tool(saved, "measure", "--object", "Ico")

    assert measured["measurements"]["triangles"] == 1280 + 640


def test_unsubdivide_levels_reduce_a_grid(cases):
    result, _ = run_tool(
        cases, "lod", "--object", "Grid_Seam", "--method", "unsubdivide", "--set", 'lod.levels=[{"iterations": 1}]'
    )

    assert 0 < result["levels"][1]["triangles"] < result["levels"][0]["triangles"]
    assert result["levels"][1]["requested"] == {"iterations": 1}


def test_an_option_the_method_cannot_honour_is_a_usage_error(cases):
    _, completed = run_tool(
        cases, "lod", "--object", "Ico", "--method", "collapse", "--ratios", "0.5", "--preserve-uv-seams",
        expected_exit=2,
    )
    assert "lod.preserve_uv_seams" in completed.stderr

    _, completed = run_tool(cases, "lod", "--object", "Ico", *PLANAR_LEVEL, expected_exit=2)
    assert "lod.preserve_uv_seams" in completed.stderr

    _, completed = run_tool(
        cases, "lod", "--object", "Ico", "--method", "planar", "--ratios", "0.5", expected_exit=2,
        *("--preserve-uv-seams", "--preserve-sharp", "--preserve-boundaries"),
    )
    assert "'angle'" in completed.stderr
