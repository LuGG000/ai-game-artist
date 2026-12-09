"""Tests of the shaded review pictures: files, framing of the asset and what the environment changes."""
import os
import statistics
from pathlib import Path

import pytest

from blender_run import run_blender, run_tool
from png_pixels import read_png

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "tests" / "blender" / "build_look_scene.py"
SIZE = 96
BACKGROUND = (128, 128, 128)

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")


@pytest.fixture(scope="session")
def scene(tmp_path_factory):
    blend = tmp_path_factory.mktemp("look") / "look.blend"
    run_blender(BUILD, "--output", blend)
    return blend


def look(scene, folder, name, environment, views="front", expected_exit=0):
    result, completed = run_tool(
        scene, "look", "--object", name, "--views", views, "--environment", environment, "--size", SIZE,
        "--output-dir", folder, expected_exit=expected_exit,
    )
    return result if expected_exit == 0 else completed.stderr


def object_pixels(path):
    """The grey values of the pixels that are not background."""
    width, height, _, rows = read_png(path)
    assert (width, height) == (SIZE, SIZE)
    return [
        sum(pixel[:3]) / 3 for row in rows for pixel in row
        if max(abs(channel - grey) for channel, grey in zip(pixel, BACKGROUND)) > 3
    ]


def test_one_picture_per_view_named_after_the_asset(scene, tmp_path):
    result = look(scene, tmp_path, "Ball_Metal", "flat", views="front,top")

    assert result["object"] == "Ball_Metal"
    assert [Path(file).name for file in result["files"]] == ["Ball_Metal_look_front.png", "Ball_Metal_look_top.png"]
    assert all(Path(file).is_file() for file in result["files"])


def test_the_studio_environment_gives_metal_something_to_reflect(scene, tmp_path):
    flat = object_pixels(look(scene, tmp_path / "flat", "Ball_Metal", "flat")["files"][0])
    studio = object_pixels(look(scene, tmp_path / "studio", "Ball_Metal", "studio")["files"][0])

    assert statistics.pstdev(studio) > 2 * statistics.pstdev(flat)
    assert max(studio) - min(studio) > 150  # a bright band and a dark ground on the same ball


def test_lod_levels_above_0_and_collision_objects_are_not_in_the_picture(scene, tmp_path):
    alone = object_pixels(look(scene, tmp_path / "alone", "Ball_Metal", "flat")["files"][0])
    asset = object_pixels(look(scene, tmp_path / "asset", "Ball_Asset", "flat")["files"][0])

    assert len(asset) == pytest.approx(len(alone), rel=0.02)  # framed like the ball alone, not three balls wide


def test_a_lod_level_that_is_named_itself_is_shown_alone(scene, tmp_path):
    result = look(scene, tmp_path, "Ball_Asset_LOD1", "flat")

    assert result["object"] == "Ball_Asset_LOD1"
    assert Path(result["files"][0]).name == "Ball_Asset_LOD1_look_front.png"
    alone = object_pixels(look(scene, tmp_path / "alone", "Ball_Metal", "flat")["files"][0])
    assert len(object_pixels(result["files"][0])) == pytest.approx(len(alone), rel=0.02)


def test_an_unknown_view_is_refused(scene, tmp_path):
    assert "below" in look(scene, tmp_path, "Ball_Metal", "flat", views="below", expected_exit=2)


def test_a_sheet_tiles_the_views_into_one_picture(scene, tmp_path):
    result, _ = run_tool(
        scene, "look", "--object", "Ball_Metal", "--environment", "flat", "--size", SIZE, "--sheet",
        "--output-dir", tmp_path,
    )

    width, height, _, _ = read_png(result["sheet"])
    assert Path(result["sheet"]).name == "Ball_Metal_look_sheet.png"
    assert (width, height) == (3 * SIZE, 2 * SIZE)  # six views, three to a row
