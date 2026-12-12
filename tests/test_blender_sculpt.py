"""Tests of the sculpt brushes: every brush on a sphere of radius 1, in one headless Blender launch."""
import json
import os
from pathlib import Path

import pytest

from blender_run import run_blender, run_tool

BLENDER = os.environ.get("GAMEART_BLENDER")
BUILD = Path(__file__).resolve().parent / "blender" / "build_sculpt_cases.py"

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sculpt")
    run_blender(BUILD, "--output", folder / "facts.json")
    return json.loads((folder / "facts.json").read_text(encoding="utf-8"))


def test_draw_pushes_out_by_strength_times_radius_under_the_centre_only(facts):
    assert facts["draw_centre"] == pytest.approx(0.1 * 0.3, abs=1e-4)
    assert facts["draw_far_moved"] is False
    assert facts["draw_result"]["max_move"] == pytest.approx(0.03, abs=1e-4)
    assert facts["draw_result"]["vertices_moved"] > 0


def test_invert_pushes_in(facts):
    assert facts["draw_inverted_centre"] == pytest.approx(-0.03, abs=1e-4)


def test_a_constant_falloff_moves_everything_inside_the_radius_alike(facts):
    low, high = facts["constant_inside"]
    assert high - low < 2e-3 and low > 0.025  # the sphere curves away, so the normal is not the radial direction


def test_the_radius_and_the_move_are_in_world_units_whatever_the_object_scale(facts):
    assert facts["scaled_centre_world"] == pytest.approx(0.03, abs=1e-3)


def test_symmetry_stamps_the_mirrored_place_too(facts):
    left, right = facts["mirror_both_sides"]
    assert left > 0.02 and right == pytest.approx(left, abs=1e-4)


def test_inflate_moves_along_the_vertex_normals(facts):
    assert facts["inflate_centre"] == pytest.approx(0.03, abs=1e-4)


def test_smooth_lowers_a_bump(facts):
    bumped, smoothed = facts["smooth_lowers_bump"]
    assert smoothed > bumped  # the front bump sits at negative y: less negative is lower


def test_grab_pulls_the_vertices_under_its_first_point_to_its_last(facts):
    assert facts["grab_centre_y"] == pytest.approx(-0.5, abs=1e-3)


def test_flatten_puts_the_patch_into_one_plane(facts):
    before, after = facts["flatten_y_spread"]
    assert before > 0.05 and after < 1e-5


def test_pinch_pulls_the_ring_towards_the_centre(facts):
    assert facts["pinch_ring_closer"] > 0.02


def test_a_line_is_stamped_every_spacing_times_the_radius(facts):
    assert facts["line_stamps"] == 9  # 0.6 long, a stamp every 0.075 (0.25 x 0.3), including both ends


def test_a_mask_group_keeps_the_rest_of_the_mesh_still(facts):
    assert facts["mask_right_moved"] is True and facts["mask_left_moved"] is False


def test_snap_moves_a_point_off_the_surface_onto_it(facts):
    assert facts["snap_moved"] is True


@pytest.mark.parametrize(
    "case, text",
    [
        ("missing_key", "missing ['strength', 'falloff']"),
        ("unknown_brush", "unknown brush 'carve'"),
        ("unknown_falloff", "unknown falloff 'bell'"),
        ("no_spacing", "needs a spacing"),
        ("grab_one_point", "at least two points"),
        ("unknown_key", "unknown ['colour']"),
    ],
)
def test_a_wrong_strokes_file_is_an_error_that_names_the_stroke_and_the_key(facts, case, text):
    assert "Stroke 1" in facts["errors"][case] and text in facts["errors"][case]


def test_the_command_shapes_the_object_and_saves_the_file(tmp_path):
    blend = tmp_path / "sphere.blend"
    strokes = tmp_path / "strokes.json"
    strokes.write_text(
        json.dumps([{"brush": "draw", "points": [[0, -1, 0]], "radius": 0.3, "strength": 0.1, "falloff": "smooth"}]),
        encoding="utf-8",
    )
    make = tmp_path / "make.py"
    make.write_text(
        "import bpy\nbpy.ops.wm.read_factory_settings(use_empty=True)\n"
        "bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, segments=64, ring_count=32)\n"
        f"bpy.context.object.name = 'Ball'\nbpy.ops.wm.save_as_mainfile(filepath={str(blend)!r})\n",
        encoding="utf-8",
    )
    run_blender(make)

    result, _ = run_tool(blend, "sculpt", "--object", "Ball", "--strokes", strokes, "--save", tmp_path / "out.blend")
    missing, completed = run_tool(blend, "sculpt", "--object", "Nothing", "--strokes", strokes, expected_exit=2)

    assert result["strokes"][0]["vertices_moved"] > 0
    assert (tmp_path / "out.blend").is_file()
    assert "No object named 'Nothing'" in completed.stderr
