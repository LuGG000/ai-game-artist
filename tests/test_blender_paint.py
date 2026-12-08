"""Tests of the building blocks for organic shapes and painted textures, up to the baked texture."""
import json
import os
from pathlib import Path

import pytest

from blender_run import run_blender, run_tool
from png_pixels import pixel

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "tests" / "blender" / "build_paint_scene.py"

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("paint")
    run_blender(BUILD, "--output", folder / "paint.blend", "--facts", folder / "facts.json")
    return folder


@pytest.fixture(scope="session")
def facts(built):
    return json.loads((built / "facts.json").read_text(encoding="utf-8"))


def test_the_dense_copy_is_denser_and_leaves_the_source_alone(facts):
    assert facts["high_vertices"] > 10 * facts["low_vertices"]
    assert facts["low_unchanged"] is True


def test_the_function_moves_the_vertices_and_stores_the_colours(facts):
    assert facts["push"] == pytest.approx(0.01, abs=1e-4)
    assert facts["attribute"] == "gameart_paint"


def test_noise_is_smooth_repeatable_and_between_0_and_1(facts):
    low, high = facts["noise_range"]
    assert 0.0 <= low < 0.2 and 0.8 < high <= 1.0
    assert facts["noise_spread"] > 0.15
    assert facts["noise_smooth"] < 0.01  # a step of a tenth of a millimetre changes almost nothing
    assert facts["noise_repeats"] is True
    assert facts["noise_seeds_differ"] is True
    assert 0.0 <= facts["fractal_range"][0] and facts["fractal_range"][1] <= 1.0


def test_mix_blends_and_clamps_the_amount(facts):
    assert facts["mix"] == [[255.0, 0.0, 0.0], [127.5, 0.0, 127.5], [0.0, 0.0, 255.0]]


def test_wrong_shapes_and_objects_are_refused(facts):
    assert all(facts["errors"].values()), facts["errors"]


def test_the_bake_writes_the_painted_colours_onto_the_low_mesh(built, tmp_path):
    result, _ = run_tool(
        built / "paint.blend", "bake", "--low", "Ball", "--high", "Ball_high", "--maps", "base_color,normal",
        "--size", 64, "--samples", 2, "--margin-pixels", 2, "--image-format", "PNG", "--device", "CPU",
        "--cage-extrusion", 0.05, "--max-ray-distance", 0.2, "--textures-dir", tmp_path,
    )

    base_colour = next(image["path"] for image in result["images"] if "base_color" in image["maps"])
    upper, lower = pixel(base_colour, 0.3, 0.8), pixel(base_colour, 0.3, 0.2)
    assert upper[0] > 240 and upper[2] < 15, upper  # red above the equator
    assert lower[2] > 240 and lower[0] < 15, lower  # blue below
