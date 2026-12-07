"""Tests of the modular kit checks on small walls whose numbers can be computed by hand.

The grid is 0.5 x 0.25 x 1 m; every wall of build_kit_cases.py is 1 x 0.25 x 3 m, which is 2 x 1 x 3 cells.
"""
import json
import math

import pytest

from blender_run import BLENDER, SCRIPTS, run_blender, run_tool

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

GRID = "0.5,0.25,1"
TOLERANCE = 0.005  # metres
BAND = 0.005  # metres
PIECE_ARGS = ("--grid", GRID, "--tolerance", TOLERANCE, "--pivot", "base_center", "--border-band", BAND)
PRECISION = 1e-5


@pytest.fixture(scope="session")
def cases(tmp_path_factory):
    blend = tmp_path_factory.mktemp("kit_cases") / "kit_cases.blend"
    run_blender(SCRIPTS / "build_kit_cases.py", "--output", blend)
    return blend


def measure(cases, name, *overrides):
    """The kit measurements of one piece; options in overrides replace those of PIECE_ARGS."""
    options = dict(zip(PIECE_ARGS[::2], PIECE_ARGS[1::2])) | dict(zip(overrides[::2], overrides[1::2]))
    result, _ = run_tool(cases, "kit-check", "--object", name, *(part for item in options.items() for part in item))
    return result["measurements"]


def seam(cases, a, side, b, *extra):
    result, _ = run_tool(cases, "kit-check", "--object", a, "--neighbour", f"{a}:{side}:{b}", *PIECE_ARGS, *extra)
    document = result[1]
    assert document["asset"] == f"{a}|{side}|{b}"
    return document["measurements"]


def test_a_wall_on_the_grid_has_no_deviation(cases):
    measurements = measure(cases, "Wall_Ok")

    assert [measurements[f"kit_size_cells_{axis}"] for axis in "xyz"] == [2.0, 1.0, 3.0]
    assert measurements["kit_size_off_grid_max"] == 0.0
    assert measurements["kit_pivot_offset"] == 0.0
    assert measurements["kit_border_vertices_off_grid"] == 0
    assert measurements["kit_border_vertices_off_plane"] == 0
    assert measurements["kit_open_borders"] == 0 and measurements["kit_open_border_sides"] == []


def test_a_wall_that_is_3_mm_too_wide_is_off_the_grid_by_3_mm(cases):
    measurements = measure(cases, "Wall_Wide", "--tolerance", 0.001)

    assert measurements["kit_size_cells_x"] == pytest.approx(2.006)
    assert measurements["kit_size_off_grid_max"] == pytest.approx(0.003, abs=PRECISION)
    # The four vertices on the +x plane are 3 mm off the grid lines of the planes they also lie on.
    assert measurements["kit_border_vertices_off_grid"] == 4
    assert measure(cases, "Wall_Wide")["kit_border_vertices_off_grid"] == 0  # 3 mm is within the tolerance of 5 mm


def test_a_border_vertex_1_cm_off_a_grid_line_is_counted_until_the_tolerance_covers_it(cases):
    assert measure(cases, "Wall_Off_Grid")["kit_border_vertices_off_grid"] == 1
    assert measure(cases, "Wall_Off_Grid", "--tolerance", 0.02)["kit_border_vertices_off_grid"] == 0


def test_a_vertex_2_mm_inside_a_border_plane_is_a_lip_within_the_band(cases):
    assert measure(cases, "Wall_Lip")["kit_border_vertices_off_plane"] == 1
    assert measure(cases, "Wall_Lip", "--border-band", 0.001)["kit_border_vertices_off_plane"] == 0
    assert measure(cases, "Wall_Lip")["kit_border_vertices_off_grid"] == 0  # the lip vertex is no border vertex


def test_the_open_sides_of_a_wall_without_end_faces_are_listed(cases):
    measurements = measure(cases, "Wall_Open")

    assert measurements["kit_open_borders"] == 2
    assert measurements["kit_open_border_sides"] == ["-x", "+x"]


@pytest.mark.parametrize("pivot, offset", [
    ("base_center", 0.0), ("center", 1.5), ("bounds_min", math.hypot(0.5, 0.125)),
])
def test_the_pivot_offset_follows_the_convention_of_the_profile(cases, pivot, offset):
    assert measure(cases, "Wall_Ok", "--pivot", pivot)["kit_pivot_offset"] == pytest.approx(offset, abs=PRECISION)


@pytest.mark.parametrize("name, pivot", [("Wall_Center", "center"), ("Wall_Min", "bounds_min")])
def test_a_piece_with_the_requested_pivot_has_no_offset(cases, name, pivot):
    assert measure(cases, name, "--pivot", pivot)["kit_pivot_offset"] == pytest.approx(0.0, abs=PRECISION)
    assert measure(cases, name)["kit_border_vertices_off_grid"] == 0  # the grid does not depend on the pivot


def test_two_matching_walls_meet_without_unmatched_vertices_or_gap(cases):
    for side in ("+x", "-x", "+y", "-y", "+z", "-z"):
        measurements = seam(cases, "Wall_Ok", side, "Wall_Match")

        assert measurements["kit_seam_unmatched_vertices"] == 0, side
        assert measurements["kit_seam_gap_max"] == 0.0, side
        assert measurements["kit_seam_normal_angle_max_degrees"] == pytest.approx(0.0, abs=1e-3), side


def test_an_extra_vertex_on_a_straight_border_is_unmatched_but_leaves_no_gap(cases):
    measurements = seam(cases, "Wall_Off_Grid", "+x", "Wall_Ok")

    assert measurements["kit_seam_unmatched_vertices"] == 1
    assert measurements["kit_seam_gap_max"] == pytest.approx(0.0, abs=PRECISION)
    assert seam(cases, "Wall_Ok", "-x", "Wall_Off_Grid")["kit_seam_unmatched_vertices"] == 1  # seen from the other side


def test_a_border_vertex_pushed_1_cm_into_the_face_is_the_gap(cases):
    measurements = seam(cases, "Wall_Bump", "+x", "Wall_Ok")

    assert measurements["kit_seam_unmatched_vertices"] == 1
    assert measurements["kit_seam_gap_max"] == pytest.approx(0.01, abs=PRECISION)
    assert seam(cases, "Wall_Ok", "-x", "Wall_Bump")["kit_seam_gap_max"] == pytest.approx(0.01, abs=PRECISION)


def test_a_flat_shaded_wall_next_to_a_smooth_one_has_a_shading_seam(cases):
    measurements = seam(cases, "Wall_Ok", "-x", "Wall_Smooth")

    # At a corner the smooth normal is (+-1, -1, 1) / sqrt(3); the flat wall has the corner normals (0, 0, 1) and
    # (0, -1, 0) of the two faces that continue across the plane, and each is at cos = 1 / sqrt(3) to it.
    assert measurements["kit_seam_normal_angle_max_degrees"] == pytest.approx(math.degrees(math.acos(1 / math.sqrt(3))),
                                                                              abs=1e-3)
    assert measurements["kit_seam_unmatched_vertices"] == 0


def test_flat_walls_have_no_shading_seam_whatever_their_triangulation(cases):
    for side in ("-x", "+x"):
        measurements = seam(cases, "Wall_Ok", side, "Wall_Tri")

        assert measurements["kit_seam_unmatched_vertices"] == 0, side
        assert measurements["kit_seam_normal_angle_max_degrees"] == pytest.approx(0.0, abs=1e-3), side
    assert seam(cases, "Wall_Tri", "+x", "Wall_Tri")["kit_seam_normal_angle_max_degrees"] == pytest.approx(0.0, abs=1e-3)


def test_a_neighbour_can_be_turned_about_the_vertical_axis_in_steps_of_90_degrees(cases):
    turned = seam(cases, "Wall_Side", "+x", "Wall_Ok@90")

    assert turned["kit_seam_unmatched_vertices"] == 0
    assert turned["kit_seam_gap_max"] == pytest.approx(0.0, abs=PRECISION)
    assert turned["kit_seam_normal_angle_max_degrees"] == pytest.approx(0.0, abs=1e-3)
    assert seam(cases, "Wall_Side", "+x", "Wall_Ok@-90") == turned
    assert seam(cases, "Wall_Side", "+x", "Wall_Ok@270") == turned
    assert seam(cases, "Wall_Side", "+x", "Wall_Ok")["kit_seam_unmatched_vertices"] > 0  # not turned: 0.25 m against 1 m
    assert seam(cases, "Wall_Side", "+x", "Wall_Ok@180")["kit_seam_unmatched_vertices"] > 0


def test_a_neighbour_turn_that_is_not_a_multiple_of_90_degrees_is_a_usage_error(cases):
    _, completed = run_tool(
        cases, "kit-check", "--object", "Wall_Ok", "--neighbour", "Wall_Side:+x:Wall_Ok@45", *PIECE_ARGS, expected_exit=2
    )

    assert "90" in completed.stderr


def test_the_texel_density_ratio_compares_the_faces_along_the_border(cases):
    measurements = seam(cases, "Wall_UV_Coarse", "+x", "Wall_UV_Fine", "--texture-size", 1024)

    assert measurements["kit_seam_texel_density_ratio"] == pytest.approx(2.0, abs=1e-4)
    assert "kit_seam_texel_density_ratio" not in seam(cases, "Wall_UV_Coarse", "+x", "Wall_UV_Fine")
    assert "kit_seam_texel_density_ratio" not in seam(cases, "Wall_Ok", "+x", "Wall_UV_Fine", "--texture-size", 1024)


def test_the_texture_size_can_come_from_the_profile(cases, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"name": "kit-test", "classes": {"any": {"match": "*", "settings": {
        "kit": {"grid": [0.5, 0.25, 1.0], "tolerance": TOLERANCE, "pivot": "base_center", "border_band": BAND},
        "uv": {"texture_size": 512},
    }}}}), encoding="utf-8")

    result, _ = run_tool(
        cases, "kit-check", "--object", "Wall_UV_Coarse", "--neighbour", "Wall_UV_Coarse:+x:Wall_UV_Fine",
        "--profile", profile,
    )

    assert result[1]["measurements"]["kit_seam_texel_density_ratio"] == pytest.approx(2.0, abs=1e-4)


def test_snapping_moves_the_off_grid_vertex_and_the_location_onto_the_grid(cases, tmp_path):
    saved = tmp_path / "snapped.blend"

    result, _ = run_tool(
        cases, "kit-snap", "--object", "Wall_Loose_Vertex", "--vertices", "--grid", GRID, "--tolerance", 0.02,
        "--save", saved,
    )

    assert result["vertices_moved"] == 1
    assert result["vertex_move_max"] == pytest.approx(0.01, abs=PRECISION)
    assert result["location_move"] == pytest.approx(math.sqrt(0.2**2 + 0.05**2 + 0.4**2), abs=PRECISION)  # to 1, .25, 2
    assert measure(cases, "Wall_Loose_Vertex")["kit_border_vertices_off_grid"] == 1
    assert measure(saved, "Wall_Loose_Vertex")["kit_border_vertices_off_grid"] == 0

    again, _ = run_tool(saved, "kit-snap", "--object", "Wall_Loose_Vertex", "--vertices", "--grid", GRID,
                        "--tolerance", 0.02)
    assert (again["vertices_moved"], again["location_move"]) == (0, 0.0)


def test_snapping_leaves_vertices_alone_that_are_further_off_than_the_tolerance_or_not_asked_for(cases):
    result, _ = run_tool(cases, "kit-snap", "--object", "Wall_Loose_Vertex", "--vertices", "--grid", GRID,
                         "--tolerance", 0.005)
    assert result["vertices_moved"] == 0

    result, _ = run_tool(cases, "kit-snap", "--object", "Wall_Loose_Vertex", "--grid", GRID)
    assert result["vertices_moved"] == 0 and result["location_move"] > 0


def test_a_missing_kit_setting_is_a_usage_error_that_names_the_key(cases):
    for missing in ("--grid", "--tolerance", "--pivot", "--border-band"):
        arguments = list(PIECE_ARGS)
        index = arguments.index(missing)
        del arguments[index:index + 2]
        _, completed = run_tool(cases, "kit-check", "--object", "Wall_Ok", *arguments, expected_exit=2)
        assert "kit." + missing[2:].replace("-", "_") in completed.stderr

    _, completed = run_tool(cases, "kit-snap", "--object", "Wall_Ok", "--vertices", "--grid", GRID, expected_exit=2)
    assert "kit.tolerance" in completed.stderr
    _, completed = run_tool(cases, "kit-snap", "--object", "Wall_Ok", expected_exit=2)
    assert "kit.grid" in completed.stderr


def test_a_malformed_neighbour_or_side_is_a_usage_error(cases):
    _, completed = run_tool(
        cases, "kit-check", "--object", "Wall_Ok", "--neighbour", "Wall_Ok:+w:Wall_Match", *PIECE_ARGS, expected_exit=2
    )
    assert "A:SIDE:B" in completed.stderr
    _, completed = run_tool(
        cases, "kit-check", "--object", "Wall_Ok", "--neighbour", "Wall_Ok:+x:Nothing", *PIECE_ARGS, expected_exit=2
    )
    assert "Nothing" in completed.stderr


def test_a_profile_rule_on_the_seam_gap_passes_and_fails(cases, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"name": "kit-test", "classes": {
        "piece": {
            "match": "Wall_*",
            "settings": {"kit": {"grid": [0.5, 0.25, 1.0], "tolerance": TOLERANCE, "pivot": "base_center",
                                 "border_band": BAND}},
            "rules": {"kit_size_cells_x": {"equals": 2}},
        },
        "seam": {"match": "none", "rules": {
            "kit_seam_gap_max": {"max": 0.005}, "kit_seam_unmatched_vertices": {"max": 1},
        }},
    }}), encoding="utf-8")
    arguments = ("--profile", profile, "--seam-class", "seam", "--object", "Wall_Ok")

    result, _ = run_tool(cases, "kit-check", *arguments, "--neighbour", "Wall_Ok:+x:Wall_Match")
    assert [document["passed"] for document in result] == [True, True]
    assert result[1]["class"] == "seam"

    result, _ = run_tool(cases, "kit-check", *arguments, "--neighbour", "Wall_Bump:+x:Wall_Ok", expected_exit=1)
    assert [document["passed"] for document in result] == [True, False]
    failed = [rule for rule in result[1]["rules"] if rule["status"] == "fail"]
    assert [(rule["id"], rule["value"]) for rule in failed] == [("kit_seam_gap_max", 0.01)]


def test_the_checks_leave_the_scene_as_it_was(cases):
    completed = run_blender(SCRIPTS / "check_kit_unchanged.py", blend=cases)

    line = next(line for line in completed.stdout.splitlines() if line.startswith("state "))
    shots = json.loads(line.removeprefix("state "))
    assert shots["after"] == shots["before"]
    assert shots["before"]["selected"] == ["Wall_Match"] and shots["before"]["active"] == "Wall_Open"
