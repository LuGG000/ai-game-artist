"""Tests of the palette measure: colour shares of the surface that the views see."""
import json
import os
from pathlib import Path

import pytest

from blender_run import run_blender, run_tool

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "tests" / "blender" / "build_palette_scenes.py"

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

PALETTE = json.dumps({"white": "#ffffff", "red": [255, 0, 0], "blue": "#0000ff"})
SAMPLING = 0.02  # Shares come from 40000 points.


@pytest.fixture(scope="session")
def scenes(tmp_path_factory):
    folder = tmp_path_factory.mktemp("palette")
    run_blender(BUILD, "--output", folder / "palette.blend", "--textures", folder)
    return folder / "palette.blend"


def palette(scenes, name, views, *args, expected_exit=0):
    result, completed = run_tool(
        scenes, "palette", "--object", name, "--palette", PALETTE, "--tolerance", 4, "--views", views, *args,
        expected_exit=expected_exit,
    )
    return result["measurements"] if expected_exit == 0 else completed.stderr


def test_a_view_counts_only_the_faces_it_sees(scenes):
    top = palette(scenes, "Cube_TwoColor", "top")
    front = palette(scenes, "Cube_TwoColor", "front")

    assert top["palette_share_red"] == pytest.approx(1.0)
    assert front["palette_share_white"] == pytest.approx(1.0)
    assert top["palette_unmatched_share"] == 0.0


def test_views_add_up_by_the_area_they_see(scenes):
    measured = palette(scenes, "Cube_TwoColor", "top,front,left")

    assert measured["palette_share_red"] == pytest.approx(1 / 3, abs=SAMPLING)
    assert measured["palette_share_white"] == pytest.approx(2 / 3, abs=SAMPLING)


def test_a_part_hidden_inside_the_asset_has_no_share(scenes):
    measured = palette(scenes, "Cube_TwoColor", "front,back,left,right,top")

    assert measured["palette_share_blue"] == 0.0
    assert measured["palette_share_white"] + measured["palette_share_red"] == pytest.approx(1.0)


def test_a_colour_outside_the_palette_is_unmatched_and_named(scenes):
    measured = palette(scenes, "Cube_OffColor", "front,top")

    assert measured["palette_unmatched_share"] == pytest.approx(1.0)
    assert measured["palette_unmatched_colors"] == ["#00c800"]
    assert measured["palette_share_white"] == 0.0


def test_a_base_colour_texture_is_read_at_the_uvs(scenes):
    measured = palette(scenes, "Plane_Textured", "top")

    assert measured["palette_share_red"] == pytest.approx(0.5, abs=SAMPLING)
    assert measured["palette_share_blue"] == pytest.approx(0.5, abs=SAMPLING)


def test_the_same_mesh_gives_the_same_numbers(scenes):
    assert palette(scenes, "Cube_TwoColor", "top,front,left") == palette(scenes, "Cube_TwoColor", "top,front,left")


@pytest.mark.parametrize(
    "name, arguments, expected",
    [
        ("Cube_Noise", [], "bake it to a texture first"),
        ("Cube_TwoColor", ["--views", "below"], "style.palette_views"),
        ("Cube_TwoColor", ["--palette", '{"Accent Colour": "#ff0000"}'], "lower snake case"),
        ("Cube_TwoColor", ["--palette", '{"red": "red"}'], "#rrggbb"),
        ("Plane_Textured", ["--views", "front"], "No surface"),
    ],
)
def test_what_cannot_be_measured_is_refused_with_a_reason(scenes, name, arguments, expected):
    assert expected in palette(scenes, name, "top", *arguments, expected_exit=2)


def test_without_settings_the_command_names_the_missing_one(scenes):
    _, completed = run_tool(scenes, "palette", "--object", "Cube_TwoColor", expected_exit=2)

    assert "style.palette" in completed.stderr


def test_a_profile_judges_the_shares(scenes, tmp_path):
    profile = {
        "name": "game",
        "classes": {
            "prop": {
                "match": "Cube_*",
                "rules": {"palette_share_red": {"max": 0.15}, "palette_unmatched_share": {"max": 0.0}},
                "settings": {
                    "style": {
                        "palette": {"white": "#ffffff", "red": "#ff0000"},
                        "palette_tolerance": 4,
                        "palette_views": ["top", "front", "left"],
                    }
                },
            }
        },
    }
    path = tmp_path / "art-profile.json"
    path.write_text(json.dumps(profile), encoding="utf-8")

    report, _ = run_tool(scenes, "palette", "--object", "Cube_TwoColor", "--profile", path, expected_exit=1)

    status = {rule["id"]: rule["status"] for rule in report["rules"]}
    assert status == {"palette_share_red": "fail", "palette_unmatched_share": "pass"}
