"""Tests of the diagnostic pictures: pixels of renders of meshes with deliberate defects, the scene they leave."""
import json
from pathlib import Path

import pytest

from blender_runner import BLENDER, HELPERS, RUN, run_blender, tagged_json
from png_reader import read_png

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

SIZE = 160  # Small pictures keep the pure Python PNG reader fast.
OBJECTS = (
    "Cube_Clean", "Cube_Flipped", "Quads_UV_Overlap", "Quads_UV_Adjacent", "Quads_UV_Outside", "Plane_Half",
    "Plane_1m", "Cube_Edges",
)
MODES = "face_orientation,uv_checker,texel_density,wireframe,seams_sharp,uv_layout"
TARGET_DENSITY, TEXTURE_SIZE = 512, 1024  # Plane_Half has 512 pixels per metre at this texture size, Plane_1m 1024.


@pytest.fixture(scope="session")
def scene(tmp_path_factory):
    blend = tmp_path_factory.mktemp("scene") / "scene.blend"
    run_blender(HELPERS / "build_diagnostic_meshes.py", "--output", blend)
    return blend


@pytest.fixture(scope="session")
def pictures(scene, tmp_path_factory):
    """Every mode of every test object from the top and the front, and the legend of each object."""
    directory = tmp_path_factory.mktemp("pictures")
    objects = [argument for name in OBJECTS for argument in ("--object", name)]
    completed = run_blender(
        RUN, "diagnose", *objects, "--mode", MODES, "--views", "top,front", "--size", SIZE,
        "--texel-density", TARGET_DENSITY, "--texture-size", TEXTURE_SIZE, "--output-dir", directory, blend=scene,
    )
    return directory, {result["object"]: result for result in tagged_json(completed)}


def picture(pictures, name, mode, view=None):
    directory, _ = pictures
    return read_png(directory / (f"{name}_{mode}_{view}.png" if view else f"{name}_{mode}.png"))


def legend(pictures, mode):
    return pictures[1]["Cube_Clean"]["legend"][mode]


def test_the_result_lists_the_files_of_every_mode_and_view(pictures):
    directory, results = pictures
    files = results["Cube_Clean"]["files"]

    assert list(files) == MODES.split(",")
    assert files["wireframe"] == [
        str(directory / "Cube_Clean_wireframe_top.png"), str(directory / "Cube_Clean_wireframe_front.png"),
    ]
    assert files["uv_layout"] == [str(directory / "Cube_Clean_uv_layout.png")]
    assert all(Path(path).is_file() for paths in files.values() for path in paths)


def test_a_flipped_face_is_red_from_the_view_that_sees_it(pictures):
    colours = legend(pictures, "face_orientation")
    back, front = colours["back"], colours["front"]

    assert picture(pictures, "Cube_Flipped", "face_orientation", "top").count(back) > 1000
    assert picture(pictures, "Cube_Flipped", "face_orientation", "front").count(back) == 0
    assert picture(pictures, "Cube_Flipped", "face_orientation", "front").count(front) > 1000
    assert picture(pictures, "Cube_Clean", "face_orientation", "top").count(back) == 0


def test_the_uv_layout_marks_overlapping_faces_and_faces_outside_the_unit_square(pictures):
    colours = legend(pictures, "uv_layout")
    overlap, outside, island = colours["overlap"], colours["outside_unit_square"], colours["island"]
    stacked = picture(pictures, "Quads_UV_Overlap", "uv_layout")
    clean = picture(pictures, "Quads_UV_Adjacent", "uv_layout")
    shifted = picture(pictures, "Quads_UV_Outside", "uv_layout")

    assert stacked.count(overlap) > 1000
    assert clean.count(overlap) == 0 and clean.count(outside) == 0 and clean.count(island) > 1000
    assert shifted.count(outside) > 100 and shifted.count(island) > 100 and shifted.count(overlap) == 0


def test_the_texel_density_map_shows_the_target_and_double_the_target(pictures):
    stops = {stop["label"]: stop["rgb"] for stop in legend(pictures, "texel_density")["stops"]}
    centre = SIZE // 2

    on_target = picture(pictures, "Plane_Half", "texel_density", "top").pixel(centre, centre)
    doubled = picture(pictures, "Plane_1m", "texel_density", "top").pixel(centre, centre)

    assert on_target == pytest.approx(stops["target"], abs=2)
    assert doubled == pytest.approx(stops["double"], abs=2)


def test_the_texel_density_legend_names_the_target_and_the_scale(pictures):
    texel = legend(pictures, "texel_density")

    assert texel["target_px_per_m"] == TARGET_DENSITY
    assert texel["texture_size"] == TEXTURE_SIZE
    assert [(stop["label"], stop["ratio"]) for stop in texel["stops"]] == [
        ("quarter", 0.25), ("half", 0.5), ("target", 1.0), ("double", 2.0), ("quadruple", 4.0),
    ]


def test_seams_and_sharp_edges_get_their_own_colours(pictures):
    colours = legend(pictures, "seams_sharp")
    top = picture(pictures, "Cube_Edges", "seams_sharp", "top")
    plain = picture(pictures, "Cube_Clean", "seams_sharp", "top")

    # The lines are only a few pixels wide, so most of their pixels are blended with the surface.
    assert top.count(colours["seam"], tolerance=60) > 20 and top.count(colours["sharp"], tolerance=60) > 20
    assert plain.count(colours["seam"], tolerance=60) == 0 and plain.count(colours["sharp"], tolerance=60) == 0


def test_the_wireframe_draws_lines_over_the_surface(pictures):
    wire = legend(pictures, "wireframe")["wire"]

    assert picture(pictures, "Cube_Clean", "wireframe", "top").count(wire, tolerance=20) > 100


def test_the_uv_checker_shows_many_different_cells(pictures):
    image = picture(pictures, "Cube_Clean", "uv_checker", "top")

    assert len({pixel[:3] for row in image.rows for pixel in row}) > 50


def test_the_wanted_views_decide_the_files(scene, tmp_path):
    completed = run_blender(
        RUN, "diagnose", "--object", "Cube_Clean", "--mode", "face_orientation", "--views", "left,back",
        "--size", 32, "--output-dir", tmp_path, blend=scene,
    )

    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "Cube_Clean_face_orientation_back.png", "Cube_Clean_face_orientation_left.png",
    ]
    assert tagged_json(completed)["files"]["face_orientation"][0].endswith("Cube_Clean_face_orientation_left.png")


def test_the_texel_density_target_comes_from_the_profile_unless_given(scene, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(
        json.dumps({"name": "game", "classes": {"any": {
            "match": "*", "settings": {"uv": {"texel_density": 256, "texture_size": 2048}},
        }}}),
        encoding="utf-8",
    )
    arguments = ("diagnose", "--object", "Plane_Half", "--mode", "texel_density", "--views", "top", "--size", 32,
                 "--output-dir", tmp_path, "--profile", profile)

    from_profile = tagged_json(run_blender(RUN, *arguments, blend=scene))["legend"]["texel_density"]
    given = tagged_json(run_blender(RUN, *arguments, "--texel-density", 100, blend=scene))["legend"]["texel_density"]

    assert (from_profile["target_px_per_m"], from_profile["texture_size"]) == (256, 2048)
    assert (given["target_px_per_m"], given["texture_size"]) == (100, 2048)


@pytest.mark.parametrize("arguments", [
    pytest.param(("--mode", "texel_density"), id="no_texel_density_at_all"),
    pytest.param(("--mode", "texel_density", "--texel-density", 512), id="no_texture_size"),
    pytest.param(("--mode", "texel_density", "--texture-size", 1024), id="no_target_density"),
    pytest.param(("--mode", "shiny"), id="unknown_mode"),
    pytest.param(("--mode", "face_orientation", "--views", "below"), id="unknown_view"),
])
def test_a_missing_value_or_an_unknown_name_is_a_usage_error(scene, tmp_path, arguments):
    completed = run_blender(
        RUN, "diagnose", "--object", "Plane_Half", *arguments, "--output-dir", tmp_path, blend=scene, expected_exit=2
    )

    assert "error:" in completed.stderr


def test_a_missing_setting_names_the_key(scene, tmp_path):
    completed = run_blender(
        RUN, "diagnose", "--object", "Plane_Half", "--mode", "texel_density", "--output-dir", tmp_path,
        blend=scene, expected_exit=2,
    )

    assert "uv.texel_density" in completed.stderr


def test_the_uv_modes_need_a_uv_layer(scene, tmp_path):
    for mode in ("uv_layout", "uv_checker"):
        completed = run_blender(
            RUN, "diagnose", "--object", "Plane_NoUV", "--mode", mode, "--views", "top", "--output-dir", tmp_path,
            blend=scene, expected_exit=2,
        )

        assert "no UV layer" in completed.stderr


def test_the_scene_is_left_as_it_was(scene, tmp_path):
    completed = run_blender(HELPERS / "check_scene_unchanged.py", "--output-dir", tmp_path, blend=scene)
    state = tagged_json(completed, "state ")

    assert state["after"] == state["before"]
    assert state["before"]["selected"] == ["Cube_Clean"] and state["before"]["active"] == "Cube_Marked"
