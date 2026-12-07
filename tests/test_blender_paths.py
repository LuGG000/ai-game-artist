"""Tests that every path option of run.py is taken from the folder the command was started in.

Blender resolves a relative path of its own file functions against the root of the drive, so the commands are
started in a temporary folder and given relative paths only.
"""
import json
import shutil

import pytest

from blender_run import BLENDER, SCRIPTS, run_blender, run_tool

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")


@pytest.fixture(scope="module")
def meshes(tmp_path_factory):
    blend = tmp_path_factory.mktemp("meshes") / "meshes.blend"
    run_blender(SCRIPTS / "build_diagnostic_meshes.py", "--output", blend)
    return blend


def test_diagnose_writes_its_pictures_and_result_below_the_working_directory(meshes, tmp_path):
    (tmp_path / "reports").mkdir()

    run_tool(
        meshes, "diagnose", "--object", "Cube_Clean", "--mode", "wireframe", "--views", "top", "--size", 64,
        "--output-dir", "pics/diag", "--output", "reports/diagnose.json", cwd=tmp_path,
    )

    picture = tmp_path / "pics" / "diag" / "Cube_Clean_wireframe_top.png"
    assert picture.is_file()
    result = json.loads((tmp_path / "reports" / "diagnose.json").read_text(encoding="utf-8"))
    assert result["files"]["wireframe"] == [str(picture)]


def test_tile_check_reads_and_writes_relative_files(tmp_path, tmp_path_factory):
    images = tmp_path_factory.mktemp("tile_images")
    run_blender(SCRIPTS / "make_tile_images.py", "--output-dir", images)
    shutil.copy(images / "noise.png", tmp_path / "noise.png")

    result, _ = run_tool(None, "tile-check", "--image", "noise.png", "--preview", "preview.png", cwd=tmp_path)

    assert result["asset"] == "noise"
    assert (tmp_path / "preview.png").is_file()


def test_save_writes_the_file_below_the_working_directory(meshes, tmp_path):
    (tmp_path / "saved").mkdir()

    run_tool(
        meshes, "pivot", "--object", "Cube_Clean", "--origin", "base_center", "--save", "saved/pivot.blend",
        cwd=tmp_path,
    )

    assert (tmp_path / "saved" / "pivot.blend").is_file()
