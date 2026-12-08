"""Tests of the Blender-side measuring: meshes with deliberate defects and the crate example."""
import json
import math
import os
import subprocess
from pathlib import Path

import pytest

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "gameart" / "blender" / "run.py"
BUILD_MESHES = ROOT / "tests" / "blender" / "build_meshes.py"
MODEL_CRATE = ROOT / "examples" / "crate" / "model_crate.py"
SMOKE_TEST_PROFILE = ROOT / "profiles" / "examples" / "smoke-test.json"

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

CLEAN_CUBE = {
    "name": "Cube_Clean",
    "triangles": 12, "vertices": 8, "faces": 6, "quads": 6, "ngons": 0, "triangle_faces": 0,
    "non_manifold_edges": 0, "boundary_edges": 0, "loose_vertices": 0, "loose_edges": 0,
    "zero_area_faces": 0, "inconsistent_normals": 0, "poles_over_5": 0, "poles_3": 8, "vertex_valence_max": 3,
    "scale_applied": True, "rotation_applied": True, "scale_x": 1.0, "scale_y": 1.0, "scale_z": 1.0,
    "bounds_x": 1.0, "bounds_y": 1.0, "bounds_z": 1.0, "bounds_max": 1.0,
    "pivot_to_lowest_point": 0.0, "pivot_to_center_xy": 0.0,
    "materials": 1, "material_names": ["M_Clean"], "empty_material_slots": 0, "modifiers": 0,
    "uv_layers": 1, "uv_out_of_bounds_faces": 0, "uv_overlapping_faces": 0, "uv_zero_area_faces": 0,
    "uv_coverage": 0.48, "custom_normals": False, "sharp_edges": 0, "uv_seams": 0,
    "shells": 1, "shell_intersections": 0, "self_intersections": 0,
}

# Expected values of the objects of build_meshes.py; ids that are not listed are not asserted.
EXPECTED = {
    "Cube_Clean": CLEAN_CUBE,
    "Cube_NoFace": {
        "faces": 5, "triangles": 10, "boundary_edges": 4, "non_manifold_edges": 4, "loose_edges": 0,
        "inconsistent_normals": 0, "poles_3": 4,
    },
    "Cube_Flipped": {"inconsistent_normals": 1, "non_manifold_edges": 0},
    "Cube_InsideOut": {"inconsistent_normals": 6, "non_manifold_edges": 0},
    "Mesh_Loose": {
        "faces": 1, "quads": 0, "ngons": 1, "triangles": 4, "vertices": 9, "loose_vertices": 1, "loose_edges": 1,
        "boundary_edges": 6, "non_manifold_edges": 7,
    },
    "Fan_6": {"poles_over_5": 1, "poles_3": 0, "vertex_valence_max": 6, "triangle_face_min_angle_degrees": 60.0},
    "Mesh_ZeroArea": {"triangle_faces": 2, "zero_area_faces": 1, "triangle_face_min_angle_degrees": 0.0},
    "Cube_Scaled": {
        "scale_applied": False, "rotation_applied": True, "scale_x": 2.0, "scale_y": 1.0, "scale_z": 0.5,
        "bounds_x": 2.0, "bounds_y": 1.0, "bounds_z": 0.5, "bounds_max": 2.0,
    },
    "Cube_Rotated": {
        "scale_applied": True, "rotation_applied": False, "bounds_x": math.sqrt(2), "bounds_y": math.sqrt(2),
        "bounds_z": 1.0,
    },
    "Cube_Mirrored": {
        "scale_applied": False, "rotation_applied": True, "scale_x": -1.0, "inconsistent_normals": 0,
        "bounds_x": 1.0,
    },
    "Cube_Offset": {"pivot_to_lowest_point": -0.5, "pivot_to_center_xy": 5.0},
    "Quads_UV_Overlap": {"uv_overlapping_faces": 2, "uv_out_of_bounds_faces": 0, "uv_coverage": 1.0},
    "Quads_UV_Adjacent": {"uv_overlapping_faces": 0, "uv_out_of_bounds_faces": 0, "uv_coverage": 1.0},
    "Quads_UV_Outside": {"uv_overlapping_faces": 0, "uv_out_of_bounds_faces": 1, "uv_coverage": 0.5},
    "Quads_UV_Collapsed": {
        "uv_zero_area_faces": 1, "uv_overlapping_faces": 0, "uv_density_min": 0.0, "uv_density_max": math.sqrt(0.5),
    },
    "Plane_Mixed": {"uv_density_min": 0.25, "uv_density_max": 0.5, "uv_density_mean": 0.3125},
    "Cube_Materials": {"materials": 1, "material_names": ["M_Used"], "empty_material_slots": 1},
    "Cube_Array": {"modifiers": 1, "faces": 12, "triangles": 24, "bounds_x": 2.0, "uv_overlapping_faces": 12},
    "Cube_Marked": {"custom_normals": True, "sharp_edges": 3, "uv_seams": 2},
    "Asset_Root": {
        "triangles": 24, "faces": 12, "poles_3": 16, "bounds_x": 3.0, "bounds_y": 1.0, "bounds_z": 1.0,
        "pivot_to_center_xy": 1.0, "uv_overlapping_faces": 12,
        "shells": 2, "shell_intersections": 0, "self_intersections": 0,
    },
    "Mesh_ThreeCubes": {"shells": 3, "shell_intersections": 1, "self_intersections": 0},
    "Cube_SplitFaces": {"vertices": 24, "shells": 1, "shell_intersections": 0, "self_intersections": 0},
    # The last two triangles cut the first two along x = 1: three of the four pairs overlap on that line.
    "Strip_Folded": {"shells": 1, "shell_intersections": 0, "self_intersections": 3},
    "Asset_Stuck": {"triangles": 24, "shells": 2, "shell_intersections": 1, "self_intersections": 0},
    "Plane_Textured": {"texture_size_used": 256.0, "texel_density_mean": 256.0},
}


def run_blender(script, *script_args, blend=None, expected_exit=0):
    command = [BLENDER, "--background", "--factory-startup"]
    if blend is not None:
        command.append(str(blend))
    command += ["--python-exit-code", "1", "--python", str(script), "--", *map(str, script_args)]
    completed = subprocess.run(command, capture_output=True, text=True)
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
    return completed.stdout


def measure_to_file(blend, output, *args):
    run_blender(RUN, "measure", *args, "--output", output, blend=blend)
    return json.loads(output.read_text(encoding="utf-8"))


def measurements_by_name(documents):
    return {document["asset"]: document["measurements"] for document in documents}


def report_from_stdout(stdout):
    line = next(line for line in stdout.splitlines() if line.startswith("gameart "))
    return json.loads(line.removeprefix("gameart "))


@pytest.fixture(scope="session")
def meshes(tmp_path_factory):
    blend = tmp_path_factory.mktemp("meshes") / "meshes.blend"
    run_blender(BUILD_MESHES, "--output", blend)
    return blend


@pytest.fixture(scope="session")
def measured(meshes, tmp_path_factory):
    output = tmp_path_factory.mktemp("measured") / "measured.json"
    return measurements_by_name(
        measure_to_file(meshes, output, "--all-meshes", "--object", "Asset_Root", "--object", "Asset_Stuck")
    )


@pytest.fixture(scope="session")
def crate(tmp_path_factory):
    blend = tmp_path_factory.mktemp("crate") / "crate.blend"
    run_blender(MODEL_CRATE, "--output", blend)
    return blend


@pytest.mark.parametrize("name", EXPECTED)
def test_known_defects_are_measured_exactly(measured, name):
    for key, expected in EXPECTED[name].items():
        assert measured[name][key] == pytest.approx(expected, abs=1e-3 if key == "uv_coverage" else 1e-5), key


def test_a_mesh_without_uvs_has_no_uv_measurements(measured):
    layout_ids = {
        "uv_out_of_bounds_faces", "uv_overlapping_faces", "uv_coverage", "uv_zero_area_faces", "uv_density_mean",
        "texel_density_mean",
    }

    assert measured["Plane_NoUV"]["uv_layers"] == 0
    assert layout_ids.isdisjoint(measured["Plane_NoUV"])


def test_texel_density_is_left_out_without_a_texture_size(measured):
    assert not [key for key in measured["Cube_Clean"] if key.startswith("texel_") or key == "texture_size_used"]


def test_texel_density_follows_the_given_texture_size(meshes, tmp_path):
    documents = measure_to_file(
        meshes, tmp_path / "sized.json", "--object", "Plane_1m", "--object", "Plane_Mixed", "--texture-size", 1024
    )
    sized = measurements_by_name(documents)

    assert sized["Plane_1m"]["uv_density_mean"] == pytest.approx(1.0)
    assert sized["Plane_1m"]["texel_density_min"] == pytest.approx(1024.0)
    assert sized["Plane_1m"]["texel_density_mean"] == pytest.approx(1024.0)
    assert sized["Plane_1m"]["texture_size_used"] == 1024
    assert sized["Plane_Mixed"]["texel_density_min"] == pytest.approx(256.0)
    assert sized["Plane_Mixed"]["texel_density_max"] == pytest.approx(512.0)
    assert sized["Plane_Mixed"]["texel_density_mean"] == pytest.approx(320.0)


def test_the_crate_passes_the_smoke_test_profile(crate):
    stdout = run_blender(RUN, "measure", "--object", "SM_Crate_01", "--profile", SMOKE_TEST_PROFILE, blend=crate)
    report = report_from_stdout(stdout)

    assert report["passed"] is True
    assert report["errors"] == 0
    assert report["not_measured"] == 0
    assert report["measurements"]["materials"] == 1
    assert report["measurements"]["non_manifold_edges"] == 0


def test_the_crate_fails_a_profile_it_does_not_meet(crate, tmp_path):
    profile = tmp_path / "strict.json"
    profile.write_text(
        json.dumps({"name": "strict", "classes": {"prop": {"match": "SM_*", "rules": {"triangles": {"max": 10}}}}}),
        encoding="utf-8",
    )
    stdout = run_blender(
        RUN, "measure", "--object", "SM_Crate_01", "--profile", profile, blend=crate, expected_exit=1
    )
    report = report_from_stdout(stdout)

    assert report["passed"] is False
    assert report["errors"] == 1


def test_an_unknown_object_is_a_usage_error(crate):
    run_blender(RUN, "measure", "--object", "Missing", blend=crate, expected_exit=2)
