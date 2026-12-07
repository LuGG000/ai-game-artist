"""Tests of tile-check on synthetic images and of tile-bake on small procedural materials, 64 pixel textures."""
import json

import pytest

from blender_run import BLENDER, SCRIPTS, run_blender, run_tool
from png_pixels import pixel, read_png

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

SIZE = 64
BAKE_ARGS = (
    "--tile-size-metres", 2, "--size", SIZE, "--samples", 2, "--maps", "base_color", "--image-format", "PNG",
    "--device", "CPU",
)
IMAGE_SIZE = 128  # of the synthetic images, see make_tile_images.py

# A texture that repeats has a wrap step like any other step of its content, so its seam error is about 1; the two
# measured here, for smooth noise that is periodic by construction, lie between 0.8 and 1.2 (the wrap lies at a
# random slope of the noise). A bound of 1.5 leaves room for that spread. The same texture cut out of a plane,
# where the wrap joins two unrelated values, reads 4.0 and 2.6 for noise and 3.9 and 4.1 for Voronoi cells; 2.0 and a
# factor of two over the periodic value separate them.
PERIODIC_SEAM_ERROR_MAX = 1.5
PLAIN_SEAM_ERROR_MIN = 2.0
PLAIN_OVER_PERIODIC_MIN = 2.0


@pytest.fixture(scope="session")
def scenes(tmp_path_factory):
    blend = tmp_path_factory.mktemp("tile_scenes") / "tiles.blend"
    run_blender(SCRIPTS / "build_tile_scenes.py", "--output", blend)
    return blend


@pytest.fixture(scope="session")
def images(tmp_path_factory):
    directory = tmp_path_factory.mktemp("tile_images")
    run_blender(SCRIPTS / "make_tile_images.py", "--output-dir", directory)
    return directory


def check(scenes, images, name):
    result, _ = run_tool(scenes, "tile-check", "--image", images / f"{name}.png")
    return result["measurements"]


def bake(scenes, tmp_path, material, *args, name=None, expected_exit=0):
    """Run tile-bake; returns the result document, or the stderr when the command has to fail."""
    result, completed = run_tool(
        scenes, "tile-bake", "--material", material, *args, "--textures-dir", tmp_path / (name or material),
        expected_exit=expected_exit,
    )
    return result if expected_exit == 0 else completed.stderr


def seam_errors(result):
    measurements = result["images"][0]["measurements"]
    return measurements["tile_seam_error_x"], measurements["tile_seam_error_y"]


def test_a_sine_with_whole_periods_has_a_wrap_step_like_any_other(scenes, images):
    measurements = check(scenes, images, "sine_periodic")

    assert 0.8 < measurements["tile_seam_error_x"] < 1.5  # (pi / 2) |cos(pi / 4)| = 1.11 for a continuous sine
    assert measurements["tile_seam_max_step_x"] < 0.06  # one step of a sine of amplitude 0.5: 0.5 * 2 pi * 2 / 128
    assert measurements["tile_seam_error_y"] == 1.0 and measurements["tile_seam_max_step_y"] == 0.0  # constant in Y
    assert measurements["tile_low_frequency_ratio"] == pytest.approx(1.0, abs=1e-3)  # two cycles, below the limit
    assert measurements["tile_mean"] == pytest.approx(0.5, abs=1e-3)
    assert measurements["tile_flat"] is False


def test_half_a_period_more_makes_a_seam_in_x_only(scenes, images):
    measurements = check(scenes, images, "sine_half_more")

    assert measurements["tile_seam_error_x"] > 10
    assert measurements["tile_seam_max_step_x"] > 0.5  # the last column is near the opposite value of the first
    assert measurements["tile_seam_error_y"] == 1.0


def test_a_linear_gradient_is_one_big_seam_and_mostly_low_frequency(scenes, images):
    measurements = check(scenes, images, "gradient")

    # The wrap step is the whole range of 1, a normal step is 1 / 127.
    assert measurements["tile_seam_error_x"] == pytest.approx(IMAGE_SIZE - 1, rel=1e-3)
    assert measurements["tile_seam_max_step_x"] == pytest.approx(1.0)
    assert measurements["tile_seam_error_y"] == 1.0
    # A ramp has the variance 1/k^2 at k cycles per image: (1 + 1/4) / (pi^2 / 6) = 0.76 of it is at 1 and 2.
    assert measurements["tile_low_frequency_ratio"] == pytest.approx(0.76, abs=0.01)


def test_white_noise_has_no_seam_and_no_low_frequencies(scenes, images):
    measurements = check(scenes, images, "noise")

    assert 0.8 < measurements["tile_seam_error_x"] < 1.25 and 0.8 < measurements["tile_seam_error_y"] < 1.25
    assert measurements["tile_low_frequency_ratio"] < 0.01  # 12 of 16383 frequencies lie within 2 cycles
    assert measurements["tile_contrast"] == pytest.approx(0.289, abs=0.01)  # standard deviation of uniform noise


def test_a_flat_image_is_flat_and_has_the_neutral_seam_error(scenes, images):
    assert check(scenes, images, "flat") == {
        "tile_seam_error_x": 1.0, "tile_seam_error_y": 1.0, "tile_seam_max_step_x": 0.0, "tile_seam_max_step_y": 0.0,
        "tile_low_frequency_ratio": 0.0, "tile_mean": pytest.approx(128 / 255, abs=1e-6), "tile_contrast": 0.0,
        "tile_flat": True,
    }


def test_the_preview_repeats_the_image_three_times_in_both_directions(scenes, images, tmp_path):
    preview = tmp_path / "preview.png"
    run_tool(scenes, "tile-check", "--image", images / "noise.png", "--preview", preview)

    width, height, _, rows = read_png(preview)
    _, _, _, source = read_png(images / "noise.png")
    assert (width, height) == (3 * IMAGE_SIZE, 3 * IMAGE_SIZE)
    for x, y in ((0, 0), (5, 70), (127, 127)):
        assert {rows[y + row * IMAGE_SIZE][x + column * IMAGE_SIZE] for row in range(3) for column in range(3)} == {
            source[y][x]
        }


def test_several_images_give_an_array_and_a_preview_needs_one(scenes, images, tmp_path):
    result, _ = run_tool(scenes, "tile-check", "--image", images / "noise.png", "--image", images / "flat.png")
    assert [document["asset"] for document in result] == ["noise", "flat"]

    _, completed = run_tool(
        scenes, "tile-check", "--image", images / "noise.png", "--image", images / "flat.png",
        "--preview", tmp_path / "preview.png", expected_exit=2,
    )
    assert "--preview" in completed.stderr


def test_a_profile_rule_on_the_seam_error_passes_and_fails(scenes, images, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"name": "tile-test", "classes": {"any": {
        "match": "*", "rules": {"tile_seam_error_x": {"max": 2.0}, "tile_flat": {"equals": False}},
    }}}), encoding="utf-8")

    passed, _ = run_tool(scenes, "tile-check", "--image", images / "sine_periodic.png", "--profile", profile)
    assert passed["passed"] is True

    failed, _ = run_tool(
        scenes, "tile-check", "--image", images / "sine_half_more.png", "--profile", profile, expected_exit=1
    )
    assert [rule["status"] for rule in failed["rules"]] == ["fail", "pass"]


@pytest.mark.parametrize("material, rewired", [
    ("M_Noise", "Noise Texture"), ("M_Voronoi", "Voronoi Texture"), ("M_Noise_Object", "Noise Texture"),
])
def test_the_helper_makes_noise_and_voronoi_textures_tile(scenes, tmp_path, material, rewired):
    periodic = bake(scenes, tmp_path, material, *BAKE_ARGS, "--make-periodic", name="periodic")
    plain = bake(scenes, tmp_path, material, *BAKE_ARGS, name="plain")

    assert periodic["tile"]["rewired"] == [rewired] and periodic["tile"]["seamless"] is True
    assert plain["tile"]["needs_rewiring"] == [rewired] and plain["tile"]["seamless"] is False
    for with_helper, without in zip(seam_errors(periodic), seam_errors(plain)):
        assert with_helper < PERIODIC_SEAM_ERROR_MAX
        assert without > PLAIN_SEAM_ERROR_MIN
        assert without > PLAIN_OVER_PERIODIC_MIN * with_helper


def test_a_tile_is_one_plane_of_the_tile_size_with_all_uvs_and_is_kept_with_save(scenes, tmp_path):
    saved = tmp_path / "saved.blend"
    result = bake(scenes, tmp_path, "M_Noise", *BAKE_ARGS, "--make-periodic", "--save", saved)

    measured, _ = run_tool(saved, "measure", "--object", "M_Noise_tile")
    assert measured["measurements"]["bounds_x"] == pytest.approx(2.0) and measured["measurements"]["bounds_y"] == 2.0
    assert measured["measurements"]["uv_coverage"] == pytest.approx(1.0)
    assert result["tile"]["texel_density"] == SIZE / 2.0


def test_maps_packing_and_the_tile_size_come_from_the_profile(scenes, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"name": "tile-test", "classes": {"any": {"match": "*", "settings": {
        "tile": {"size_metres": 1.5},
        "bake": {
            "size": SIZE, "samples": 2, "image_format": "PNG", "device": "CPU",
            "maps": ["base_color", "ao", "roughness", "metallic"],
            "packing": {"orm": ["ao", "roughness", "metallic"]},
        },
    }}}}), encoding="utf-8")

    result = bake(scenes, tmp_path, "M_Noise", "--profile", profile, "--make-periodic")

    images = {image["path"].replace("\\", "/").rsplit("/", 1)[1]: image for image in result["images"]}
    assert sorted(images) == ["M_Noise_tile_base_color.png", "M_Noise_tile_orm.png"]
    assert images["M_Noise_tile_orm.png"]["channels"] == {"r": "ao", "g": "roughness", "b": "metallic"}
    assert (images["M_Noise_tile_orm.png"]["width"], images["M_Noise_tile_orm.png"]["height"]) == (SIZE, SIZE)
    assert result["tile"]["size_metres"] == 1.5 and result["tile"]["texel_density"] == SIZE / 1.5
    assert all("tile_seam_error_x" in image["measurements"] for image in images.values())


def test_a_missing_tile_size_or_bake_setting_is_a_usage_error_that_names_the_key(scenes, tmp_path):
    assert "tile.size_metres" in bake(scenes, tmp_path, "M_Noise", *BAKE_ARGS[2:], expected_exit=2)

    arguments = list(BAKE_ARGS)
    del arguments[arguments.index("--size"):arguments.index("--size") + 2]
    assert "bake.size" in bake(scenes, tmp_path, "M_Noise", *arguments, expected_exit=2)

    assert "No material named 'M_Nothing'" in bake(scenes, tmp_path, "M_Nothing", *BAKE_ARGS, expected_exit=2)


def test_require_seamless_refuses_what_is_not_known_to_tile_and_bakes_nothing(scenes, tmp_path):
    refusals = {
        "M_Wave": ["Wave Texture"],
        "M_Checker_Odd": ["5 squares", "even"],
        "M_Brick_Offset": ["offset", "colours differ"],
    }
    for material, words in refusals.items():
        error = bake(scenes, tmp_path, material, *BAKE_ARGS, "--make-periodic", "--require-seamless",
                     expected_exit=2)
        assert all(word in error for word in words), error
        assert "nothing was baked" in error
        assert not (tmp_path / material).exists()

    error = bake(scenes, tmp_path, "M_Noise", *BAKE_ARGS, "--require-seamless", expected_exit=2)
    assert "--make-periodic" in error and not (tmp_path / "M_Noise").exists()


def test_a_checker_with_an_even_scale_ends_on_a_cell_border_and_is_accepted(scenes, tmp_path):
    result = bake(scenes, tmp_path, "M_Checker", *BAKE_ARGS, "--require-seamless")

    assert result["tile"]["periodic"] == ["Checker Texture"] and result["tile"]["rewired"] == []
    path = result["images"][0]["path"]
    # Four squares over the tile: the first and the last column belong to squares of different colours, so the
    # pattern goes on across the wrap, and the squares at 0.05 and 0.55 are two apart, of the same colour.
    assert pixel(path, 0.05, 0.05) != pixel(path, 0.95, 0.05)
    assert pixel(path, 0.05, 0.05) == pixel(path, 0.55, 0.05)
    assert pixel(path, 0.05, 0.05) != pixel(path, 0.05, 0.30)


def test_a_brick_texture_with_whole_bricks_and_rows_is_accepted(scenes, tmp_path):
    result = bake(scenes, tmp_path, "M_Brick", *BAKE_ARGS, "--require-seamless")

    assert result["tile"]["periodic"] == ["Brick Texture"] and result["tile"]["seamless"] is True


def test_tile_check_and_tile_bake_leave_the_scene_as_it_was(scenes, images, tmp_path):
    completed = run_blender(
        SCRIPTS / "check_tile_unchanged.py", "--image", images / "noise.png", "--output-dir", tmp_path / "out",
        blend=scenes,
    )

    line = next(line for line in completed.stdout.splitlines() if line.startswith("state "))
    shots = json.loads(line.removeprefix("state "))
    assert shots["exit"] == [0, 0]
    assert shots["after"] == shots["before"]
    assert (tmp_path / "out" / "M_Noise_tile_base_color.png").is_file()
    assert (tmp_path / "out" / "preview.png").is_file()
