"""Tests of the reference images: placing them in a scene and comparing silhouettes with them."""
import json
import math

import pytest

from blender_runner import BLENDER, HELPERS, RUN, run_blender, tagged_json
from png_reader import read_png

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

OVERLAY_BOTH, OVERLAY_OBJECT_ONLY, OVERLAY_REFERENCE_ONLY = (200, 200, 200), (255, 140, 20), (40, 160, 255)

# Right, up and normal of an image that faces the camera of each view, in the axes of the scene.
VIEW_AXES = {
    "front": ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
    "back": ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    "left": ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),
    "right": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    "top": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
}


@pytest.fixture(scope="session")
def scene(tmp_path_factory):
    blend = tmp_path_factory.mktemp("scene") / "scene.blend"
    run_blender(HELPERS / "build_diagnostic_meshes.py", "--output", blend)
    return blend


@pytest.fixture(scope="session")
def images(scene, tmp_path_factory):
    directory = tmp_path_factory.mktemp("images")
    run_blender(HELPERS / "make_reference_images.py", "--output-dir", directory, blend=scene)
    return directory


@pytest.fixture(scope="session")
def sphere(scene, images, tmp_path_factory):
    """The sphere compared with a filled square on a transparent and on a flat background."""
    overlays = tmp_path_factory.mktemp("overlays")
    completed = compare(scene, "Sphere_Smooth", images, front="square_alpha", top="square_flat", output_dir=overlays)
    return tagged_json(completed), overlays


@pytest.fixture(scope="session")
def reference_state(scene, images):
    completed = run_blender(HELPERS / "check_references.py", "--image-dir", images, blend=scene)
    return tagged_json(completed, "state ")


def compare(scene, name, images, *arguments, output_dir=None, expected_exit=0, **views):
    """Run reference-compare with one image per view, given as view=file name without extension."""
    image_arguments = []
    for view, image in views.items():
        image_arguments += ["--image", f"{view}={images / (image + '.png')}"]
    if output_dir is not None:
        arguments += ("--output-dir", output_dir)
    return run_blender(
        RUN, "reference-compare", "--object", name, *image_arguments, *arguments, blend=scene,
        expected_exit=expected_exit,
    )


def profile_with(tmp_path, rules):
    profile = tmp_path / "profile.json"
    profile.write_text(
        json.dumps({"name": "game", "classes": {"any": {"match": "*", "rules": rules}}}), encoding="utf-8"
    )
    return profile


def test_a_cube_matches_its_own_render_on_a_flat_and_on_a_transparent_background(scene, images, tmp_path):
    rules = {"silhouette_iou_front": {"min": 0.98}, "silhouette_iou_left": {"min": 0.98}}
    completed = compare(
        scene, "Cube_Clean", images, "--profile", profile_with(tmp_path, rules), front="cube_flat", left="cube_alpha"
    )
    report = tagged_json(completed)

    assert report["passed"] is True and report["not_measured"] == 0
    assert report["measurements"]["silhouette_iou_front"] >= 0.98
    assert report["measurements"]["silhouette_iou_left"] >= 0.98


def test_the_aspect_ratios_are_measured_apart_from_the_overlap(scene, images):
    measurements = tagged_json(compare(scene, "Cube_Clean", images, top="wide_alpha"))["measurements"]

    assert measurements["silhouette_iou_top"] == pytest.approx(1.0, abs=0.01)
    assert measurements["silhouette_aspect_object_top"] == pytest.approx(1.0, abs=0.01)
    assert measurements["silhouette_aspect_reference_top"] == pytest.approx(2.0, abs=0.01)


def test_a_sphere_against_a_filled_square_overlaps_by_pi_over_four(sphere):
    document, _ = sphere

    assert set(document) == {"asset", "source", "measurements"}
    assert document["asset"] == "Sphere_Smooth" and document["source"] == "blender"
    measurements = document["measurements"]
    for view in ("front", "top"):
        assert measurements[f"silhouette_iou_{view}"] == pytest.approx(math.pi / 4, abs=0.03)
        assert measurements[f"silhouette_coverage_reference_only_{view}"] == pytest.approx(1 - math.pi / 4, abs=0.03)
        assert measurements[f"silhouette_coverage_object_only_{view}"] == pytest.approx(0.0, abs=0.02)
        assert measurements[f"silhouette_aspect_object_{view}"] == pytest.approx(1.0, abs=0.01)
        assert measurements[f"silhouette_aspect_reference_{view}"] == pytest.approx(1.0, abs=0.01)


def test_the_overlay_shows_the_overlap_and_what_only_the_reference_has(sphere):
    _, overlays = sphere
    overlay = read_png(overlays / "Sphere_Smooth_silhouette_front.png")
    pixels = overlay.width * overlay.height

    assert overlay.count(OVERLAY_BOTH) > 0.7 * pixels
    assert overlay.count(OVERLAY_REFERENCE_ONLY) > 0.15 * pixels
    assert overlay.count(OVERLAY_OBJECT_ONLY) < 0.02 * pixels
    assert (overlays / "Sphere_Smooth_silhouette_top.png").is_file()


def test_a_silhouette_that_misses_the_profile_fails_the_report(scene, images, tmp_path):
    rules = {"silhouette_iou_front": {"min": 0.9}}
    completed = compare(
        scene, "Sphere_Smooth", images, "--profile", profile_with(tmp_path, rules), front="square_flat",
        expected_exit=1,
    )
    report = tagged_json(completed)

    assert report["passed"] is False
    assert report["rules"][0]["status"] == "fail"


@pytest.mark.parametrize("name, image, message", [
    pytest.param("Sphere_Smooth", "missing", "does not exist", id="missing_image"),
    pytest.param("Sphere_Smooth", "blank", "all background", id="image_without_silhouette"),
    pytest.param("Missing", "square_flat", "No object named", id="missing_object"),
])
def test_unusable_input_is_a_usage_error(scene, images, name, image, message):
    completed = compare(scene, name, images, front=image, expected_exit=2)

    assert message in completed.stderr


def test_references_are_placed_behind_the_work_area_and_replaced_by_the_next_call(reference_state):
    state = reference_state

    for view, (right, up, normal) in VIEW_AXES.items():
        empty = state["placed"][f"Reference_{view}"]
        assert empty["type"] == "IMAGE"
        for name, expected in zip(("right", "up", "normal"), (right, up, normal)):
            assert empty[name] == pytest.approx(expected, abs=1e-5), (view, name)
        assert empty["display_size"] == pytest.approx(1.0)  # The cube is one metre high and the image square.
    placed = {view: state["placed"][f"Reference_{view}"]["location"] for view in VIEW_AXES}
    # The cube spans -0.5..0.5 in X and Y and 0..1 in Z; each image lies beyond it, as seen from its camera.
    assert placed["front"][1] > 0.5 and placed["back"][1] < -0.5
    assert placed["left"][0] > 0.5 and placed["right"][0] < -0.5
    assert placed["top"][2] < 0.0
    assert placed["front"][2] == pytest.approx(0.5) and placed["front"][0] == pytest.approx(0.0)

    assert list(state["after_second"]) == ["Reference_front"]
    assert state["after_second"]["Reference_front"]["display_size"] == pytest.approx(2.0)
    assert state["reference_images"] == ["Reference_front"]
    assert state["collections"] == ["Reference"]


def test_the_reference_collection_is_hidden_in_renders_and_the_selection_is_kept(reference_state):
    assert reference_state["hide_render"] is True and reference_state["linked_to_scene"] is True
    assert reference_state["after"] == reference_state["before"]


def test_setting_up_references_without_a_size_or_with_unusable_input_is_an_error(reference_state):
    errors = reference_state["errors"]

    assert "height" in errors["no_height"]
    assert "three_quarter" in errors["bad_view"]
    assert "not found" in errors["missing_file"]


def test_the_setup_command_saves_the_file_with_the_references(scene, images, tmp_path):
    saved = tmp_path / "with_references.blend"
    completed = run_blender(
        RUN, "reference-setup", "--object", "Cube_Clean", "--image", f"front={images / 'cube_flat.png'}",
        "--image", f"top={images / 'cube_flat.png'}", "--save-as", saved, blend=scene,
    )

    assert tagged_json(completed)["objects"] == {"front": "Reference_front", "top": "Reference_top"}
    assert saved.stat().st_size > 0


def test_setting_up_references_without_a_size_is_a_usage_error(scene, images):
    run_blender(RUN, "reference-setup", "--image", f"front={images / 'cube_flat.png'}", blend=scene, expected_exit=2)
