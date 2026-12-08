"""Tests of the building blocks for hard-surface models and of the example built from them."""
import json
import os
from pathlib import Path

import pytest

from blender_run import run_blender, run_tool

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
BUILD_SHAPES = ROOT / "tests" / "blender" / "build_shapes.py"
POWER_CELL = ROOT / "examples" / "power_cell"

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

CLEAN = {"ngons": 0, "non_manifold_edges": 0, "inconsistent_normals": 0, "zero_area_faces": 0, "loose_vertices": 0}
# A ring of the box has 4 corners of 5 vertices; the pill and the circle lose the vertices that would coincide.
EXPECTED = {
    "Box_Fan": {"faces": 60, "quads": 20, "triangle_faces": 40, "vertex_valence_max": 20, "poles_over_5": 2},
    "Box_Grid": {"faces": 70, "quads": 70, "triangle_faces": 0, "vertex_valence_max": 4, "poles_over_5": 0},
    "Pill_Grid": {"faces": 58, "quads": 58, "vertex_valence_max": 4},
    "Circle_Grid": {"faces": 48, "quads": 48, "vertex_valence_max": 4},
    "Tube_Grid": {"faces": 96, "quads": 96, "vertex_valence_max": 4},
    "Box_TwoMaterials": {"materials": 2, "material_names": ["M_base", "M_body"]},
}


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("shapes")
    run_blender(BUILD_SHAPES, "--output", folder / "shapes.blend", "--errors", folder / "errors.json")
    return folder


@pytest.fixture(scope="session")
def measured(built):
    documents, _ = run_tool(built / "shapes.blend", "measure", "--all-meshes")
    return {document["asset"]: document["measurements"] for document in documents}


@pytest.mark.parametrize("name", EXPECTED)
def test_every_shell_is_closed_and_has_the_faces_its_cap_asks_for(measured, name):
    for key, expected in {**CLEAN, **EXPECTED[name]}.items():
        assert measured[name][key] == expected, key


def test_a_shell_has_the_size_of_its_outline_and_profile(measured):
    box = measured["Box_Grid"]

    assert (box["bounds_x"], box["bounds_y"], box["bounds_z"]) == pytest.approx((0.6, 0.4, 0.1))
    assert measured["Tube_Grid"]["bounds_x"] == pytest.approx(0.44)  # span of the arch plus the tube's radius twice


def test_cap_rims_and_one_column_are_seams_unless_a_cap_keeps_its_wall(measured):
    assert measured["Box_Grid"]["uv_seams"] == 20 + 20 + 1
    assert measured["Box_TwoMaterials"]["uv_seams"] == 12 + 2  # first cap only, a column of two bands


def test_wrong_arguments_are_refused_with_a_reason(built):
    errors = json.loads((built / "errors.json").read_text(encoding="utf-8"))

    assert all(errors.values()), errors
    assert "even" in errors["odd_segments"]
    assert "wall" in errors["missing_material"]
    assert "fan" in errors["unknown_cap"]


def test_the_power_cell_example_builds_a_clean_mesh_that_unwraps_without_overlap(tmp_path):
    model = tmp_path / "model.blend"
    run_blender(POWER_CELL / "model_power_cell.py", "--output", model)

    result, _ = run_tool(
        model, "uv", "--object", "SM_PowerCell_01", "--steps", "seams,unwrap,density,pack",
        "--profile", POWER_CELL / "art-profile.json",
    )

    measurements = result["measurements"]
    assert result["steps"]["pack"]["fits_unit_square"] is True
    for key, expected in {**CLEAN, "triangle_faces": 0, "vertex_valence_max": 4, "uv_overlapping_faces": 0}.items():
        assert measurements[key] == expected, key
    assert measurements["pivot_to_lowest_point"] == pytest.approx(0.0, abs=1e-6)
