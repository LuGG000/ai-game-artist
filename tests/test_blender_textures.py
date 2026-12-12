"""Tests of texture-check on synthetic images with known values, in one headless Blender launch.

The images and what is in them are listed in tests/blender/check_textures.py; every expectation below is computed
by hand from those values.
"""
import json
import math

import pytest

from blender_run import BLENDER, SCRIPTS, run_blender

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

PACKING = '{"orm": ["ao", "roughness", "metallic"]}'
METALLIC_BOUNDS = ("--metallic-mid-low", 0.2, "--metallic-mid-high", 0.8)
ORM_CHANNELS = ("--channels", "ao,roughness,metallic")
PROFILE = {
    "name": "texture-test",
    "classes": {"any": {
        "match": "*",
        "rules": {"base_color_luminance_srgb_p05": {"min": 30}, "metallic_mid_fraction": {"max": 0.15}},
        "settings": {"textures": {"metallic": {"mid_low": 0.2, "mid_high": 0.8}}},
    }},
}
NORMAL_Z = math.sqrt(1.0 - 0.3 ** 2 - 0.4 ** 2)  # of the tilted normal (0.3, 0.4, z), 30 degrees from flat


def linear(value):
    """Linear value of a stored sRGB value of 0..255."""
    stored = value / 255.0
    return stored / 12.92 if stored <= 0.04045 else ((stored + 0.055) / 1.055) ** 2.4


@pytest.fixture(scope="module")
def summary(tmp_path_factory):
    directory = tmp_path_factory.mktemp("texture_check")

    def image(name):
        return str(directory / f"{name}.png")

    def single(name, role, *args):
        return ["texture-check", "--image", image(name), "--role", role, *map(str, args)]

    profile = directory / "profile.json"
    profile.write_text(json.dumps(PROFILE), encoding="utf-8")
    def pair(base, *args):
        """The base colour and the metallic map of one asset."""
        return [
            "texture-check", "--image", image(base), "--role", "base_color", "--image", image("metallic"),
            "--role", "metallic", "--asset", "Crate", *map(str, args),
        ]

    cases = {
        "grey": single("grey128", "base_color"),
        "two_value": single("two_value", "base_color"),
        "red": single("red", "base_color"),
        "metallic": single("metallic", "metallic", *METALLIC_BOUNDS),
        "metallic_unbounded": single("metallic", "metallic"),
        "metallic_one_bound": single("metallic", "metallic", "--metallic-mid-low", 0.2),
        "roughness": single("roughness", "roughness"),
        "emission": single("emission", "emission", "--emission-lit-above", 0.5),
        "split": single("split", "base_color"),
        "split_alpha_mask": single("split", "base_color", "--mask-alpha"),
        "split_mask_image": single("split", "base_color", "--mask-image", image("mask_right")),
        "normal_tilt": single("normal_tilt", "normal"),
        "normal_inverted": single("normal_inverted", "normal"),
        "normal_short": single("normal_short", "normal"),
        "normal_flat": single("normal_flat", "normal"),
        "normal_mixed": single("normal_mixed", "normal"),
        "orm_channels": single("orm", "orm", *ORM_CHANNELS, "--ao-dark-below", 0.9),
        "orm_packed": single(
            "orm", "orm", "--packed", "orm", "--set", f"bake.packing={PACKING}", "--ao-dark-below", 0.9
        ),
        "orm_without_channels": single("orm", "orm"),
        "orm_unknown_pack": single("orm", "orm", "--packed", "nothing"),
        "combined": [
            "texture-check", "--image", image("grey128"), "--role", "base_color", "--image", image("normal_tilt"),
            "--role", "normal", "--image", image("orm"), "--role", "orm", *ORM_CHANNELS, "--asset", "Crate",
        ],
        "combined_mixed_sizes": [
            "texture-check", "--image", image("grey128"), "--role", "base_color", "--image", image("roughness"),
            "--role", "roughness", "--asset", "Crate",
        ],
        "combined_twice": [
            "texture-check", "--image", image("grey128"), "--role", "base_color", "--image", image("dark"),
            "--role", "base_color", "--asset", "Crate",
        ],
        "several_without_asset": [
            "texture-check", "--image", image("grey128"), "--role", "base_color", "--image", image("dark"),
            "--role", "base_color",
        ],
        "profile_pass": pair("grey128", "--profile", profile),
        "profile_fail": pair("dark", "--profile", profile),
        "profile_fail_brief": pair("dark", "--profile", profile, "--brief"),
        "missing_image": single("nothing", "roughness"),
        "unknown_role": single("grey128", "albedo"),
        "missing_role": ["texture-check", "--image", image("grey128")],
    }
    cases_file = directory / "cases.json"
    cases_file.write_text(json.dumps([{"name": name, "args": args} for name, args in cases.items()]), encoding="utf-8")
    run_blender(
        SCRIPTS / "check_textures.py", "--images-dir", directory, "--cases", cases_file,
        "--output", directory / "summary.json",
    )
    return json.loads((directory / "summary.json").read_text(encoding="utf-8"))


def measurements(summary, name):
    case = summary["cases"][name]
    assert case["exit"] == 0, case["stderr"]
    return case["result"]["measurements"]


def error(summary, name):
    case = summary["cases"][name]
    assert case["exit"] == 2 and case["result"] is None
    return case["stderr"]


def test_a_grey_base_colour_has_the_linear_luminance_of_its_stored_value(summary):
    result = measurements(summary, "grey")

    assert result["luminance_p05"] == pytest.approx(linear(128), abs=1e-6)  # 0.215861
    assert result["luminance_p50"] == pytest.approx(linear(128), abs=1e-6)
    assert result["luminance_srgb_p05"] == pytest.approx(128, abs=1e-4)
    assert result["luminance_srgb_p95"] == pytest.approx(128, abs=1e-4)
    assert result["saturation_max"] == 0.0
    assert result["flat"] is True and result["unique_values"] == 1
    assert result["mean"] == pytest.approx(128 / 255, abs=1e-6)


def test_the_file_facts_are_those_of_the_file(summary):
    assert {key: measurements(summary, "grey")[key] for key in (
        "width", "height", "power_of_two", "channels", "has_alpha", "alpha_min", "colorspace"
    )} == {
        "width": 16, "height": 16, "power_of_two": True, "channels": 3, "has_alpha": False, "alpha_min": 1.0,
        "colorspace": "sRGB",
    }
    grey = measurements(summary, "metallic")
    assert (grey["width"], grey["height"], grey["power_of_two"], grey["channels"]) == (20, 20, False, 1)
    split = measurements(summary, "split")
    assert (split["channels"], split["has_alpha"], split["alpha_min"]) == (4, True, 0.0)
    assert measurements(summary, "normal_tilt")["channels"] == 3  # 16 bit


def test_a_two_value_image_has_its_values_as_percentiles(summary):
    result = measurements(summary, "two_value")  # 12.5 % of the texels are 40, the others 200

    assert result["p01"] == result["p05"] == pytest.approx(40 / 255, abs=1e-6)
    assert result["p50"] == result["p95"] == result["p99"] == pytest.approx(200 / 255, abs=1e-6)
    assert result["luminance_p05"] == pytest.approx(linear(40), abs=1e-6)
    assert result["luminance_p95"] == pytest.approx(linear(200), abs=1e-6)
    assert result["luminance_srgb_p05"] == pytest.approx(40, abs=1e-3)
    assert result["luminance_srgb_p95"] == pytest.approx(200, abs=1e-3)
    assert result["mean"] == pytest.approx((32 * 40 + 224 * 200) / 256 / 255, abs=1e-6)
    assert result["contrast"] == pytest.approx(math.sqrt(0.125 * 0.875) * 160 / 255, abs=1e-6)
    assert result["min"] == pytest.approx(40 / 255, abs=1e-6) and result["max"] == pytest.approx(200 / 255, abs=1e-6)
    assert result["unique_values"] == 2 and result["flat"] is False
    assert result["clipped_low_fraction"] == 0.0 and result["clipped_high_fraction"] == 0.0


def test_pure_red_is_fully_saturated_with_the_luminance_weight_of_red(summary):
    result = measurements(summary, "red")

    assert result["saturation_p95"] == 1.0 and result["saturation_max"] == 1.0
    assert result["luminance_p50"] == pytest.approx(0.2126, abs=1e-6)
    assert result["clipped_high_fraction"] == 1.0 and result["clipped_low_fraction"] == 0.0


def test_a_metallic_map_counts_its_mid_texels_between_the_given_bounds(summary):
    result = measurements(summary, "metallic")  # 45 % are 0, 10 % are 128, 45 % are 255

    assert result["mid_fraction"] == 0.1 and result["binary_fraction"] == 0.9
    assert result["p50"] == pytest.approx(128 / 255, abs=1e-6)
    assert result["clipped_low_fraction"] == 0.45 and result["clipped_high_fraction"] == 0.45


def test_without_bounds_there_is_no_mid_fraction_and_one_bound_is_an_error(summary):
    unbounded = measurements(summary, "metallic_unbounded")
    assert "mid_fraction" not in unbounded and "binary_fraction" not in unbounded and "p50" in unbounded

    assert "both bounds" in error(summary, "metallic_one_bound")


def test_a_roughness_map_has_its_range_between_the_first_and_the_last_percentile(summary):
    result = measurements(summary, "roughness")  # 16 bit grey, 20 x 12, half 0.2 and half 0.8

    assert (result["width"], result["height"], result["power_of_two"], result["channels"]) == (20, 12, False, 1)
    assert result["p01"] == pytest.approx(0.2, abs=1e-6) and result["p99"] == pytest.approx(0.8, abs=1e-6)
    assert result["range"] == pytest.approx(0.6, abs=1e-6)
    assert result["mean"] == pytest.approx(0.5, abs=1e-6) and result["contrast"] == pytest.approx(0.3, abs=1e-6)
    assert result["unique_values"] == 2


def test_emission_counts_the_lit_texels_by_their_brightest_channel(summary):
    result = measurements(summary, "emission")

    assert result["lit_fraction"] == 0.25 and result["max"] == 1.0


def test_an_alpha_channel_or_a_mask_image_selects_the_texels_that_count(summary):
    assert measurements(summary, "split")["p05"] == pytest.approx(50 / 255, abs=1e-6)

    by_alpha = measurements(summary, "split_alpha_mask")  # the left half is opaque and 200
    assert by_alpha["p05"] == by_alpha["p95"] == pytest.approx(200 / 255, abs=1e-6)
    assert by_alpha["alpha_min"] == 1.0 and by_alpha["luminance_srgb_p05"] == pytest.approx(200, abs=1e-3)

    by_image = measurements(summary, "split_mask_image")  # the mask has the right half, which is 50
    assert by_image["p05"] == by_image["p95"] == pytest.approx(50 / 255, abs=1e-6)
    assert by_image["alpha_min"] == 0.0


def test_a_valid_normal_map_has_unit_vectors_and_the_angle_of_its_tilt(summary):
    result = measurements(summary, "normal_tilt")  # 16 bit, (0.3, 0.4, 0.866): 30 degrees from flat

    assert result["length_error_max"] < 1e-4 and result["length_error_mean"] < 1e-4
    assert result["strength_p95"] == pytest.approx(30.0, abs=0.01)
    assert result["z_min"] == pytest.approx(NORMAL_Z, abs=1e-4) and result["z_mean"] == pytest.approx(NORMAL_Z, abs=1e-4)
    assert result["negative_z_fraction"] == 0.0 and result["flat_fraction"] == 0.0
    assert result["red_mean"] == pytest.approx(0.65, abs=1e-4) and result["green_mean"] == pytest.approx(0.7, abs=1e-4)


def test_an_inverted_green_channel_mirrors_the_green_mean_only(summary):
    valid, inverted = measurements(summary, "normal_tilt"), measurements(summary, "normal_inverted")

    assert inverted["green_mean"] == pytest.approx(1.0 - valid["green_mean"], abs=2e-5)  # 0.3
    assert inverted["red_mean"] == valid["red_mean"] and inverted["z_mean"] == valid["z_mean"]
    assert inverted["strength_p95"] == pytest.approx(valid["strength_p95"], abs=0.01)


def test_an_unnormalised_normal_map_has_the_length_error_of_its_scale(summary):
    result = measurements(summary, "normal_short")  # the tilted normal times 0.8

    assert result["length_error_max"] == pytest.approx(0.2, abs=1e-4)
    assert result["length_error_mean"] == pytest.approx(0.2, abs=1e-4)
    assert result["strength_p95"] == pytest.approx(30.0, abs=0.01)  # the angle does not depend on the length
    assert result["z_mean"] == pytest.approx(0.8 * NORMAL_Z, abs=1e-4)


def test_a_flat_normal_map_is_all_flat(summary):
    result = measurements(summary, "normal_flat")  # 8 bit (128, 128, 255), which is not exactly (0, 0, 1)

    assert result["flat_fraction"] == 1.0 and result["z_min"] == 1.0
    assert result["strength_p95"] == pytest.approx(0.318, abs=0.001)  # x and y are 1 / 255 off the middle
    assert result["length_error_max"] < 1e-3 and result["negative_z_fraction"] == 0.0
    assert result["red_mean"] == pytest.approx(128 / 255, abs=1e-6)


def test_half_a_flat_normal_map_has_half_flat_texels(summary):
    result = measurements(summary, "normal_mixed")

    assert result["flat_fraction"] == 0.5
    assert result["strength_p95"] == pytest.approx(30.0, abs=0.01)
    assert result["red_mean"] == pytest.approx((0.5 + 0.65) / 2, abs=1e-4)
    assert result["z_mean"] == pytest.approx((1.0 + NORMAL_Z) / 2, abs=1e-4)


def test_a_packed_image_gives_each_channel_under_its_role_from_channels_or_packing(summary):
    result = measurements(summary, "orm_channels")  # red 0.8, green 0.4, blue 1.0

    assert result["ao_mean"] == pytest.approx(0.8, abs=1e-6) and result["ao_dark_fraction"] == 1.0
    assert result["roughness_mean"] == pytest.approx(0.4, abs=1e-6)
    assert result["roughness_range"] == 0.0 and result["roughness_flat"] is True
    assert result["metallic_p50"] == 1.0 and result["metallic_clipped_high_fraction"] == 1.0
    assert "metallic_mid_fraction" not in result  # no bounds
    assert (result["width"], result["channels"], result["colorspace"]) == (16, 3, "sRGB")
    assert "mean" not in result
    assert measurements(summary, "orm_packed") == result


def test_a_packed_image_needs_its_channels_and_a_known_pack(summary):
    assert "--channels" in error(summary, "orm_without_channels")
    assert "bake.packing.nothing" in error(summary, "orm_unknown_pack")


def test_several_images_of_one_asset_give_one_document_each_and_a_combined_one(summary):
    case = summary["cases"]["combined"]
    assert case["exit"] == 0, case["stderr"]
    *images, combined = case["result"]

    assert [(document["asset"], document["role"]) for document in images] == [
        ("Crate", "base_color"), ("Crate", "normal"), ("Crate", "orm"),
    ]
    assert images[0]["measurements"]["luminance_srgb_p05"] == pytest.approx(128, abs=1e-4)
    assert [member["role"] for member in combined["images"]] == ["base_color", "normal", "orm"]
    result = combined["measurements"]
    assert combined["asset"] == "Crate"
    assert result["base_color_luminance_srgb_p05"] == pytest.approx(128, abs=1e-4)
    assert result["base_color_width"] == 16 and result["normal_green_mean"] == pytest.approx(0.7, abs=1e-4)
    assert result["orm_width"] == 16 and result["ao_mean"] == pytest.approx(0.8, abs=1e-6)
    assert result["roughness_range"] == 0.0
    assert result["sizes_equal"] is True and result["size_ratio_max"] == 1.0
    assert "width" not in result and "mean" not in result


def test_maps_of_different_sizes_are_reported_by_the_combined_document(summary):
    case = summary["cases"]["combined_mixed_sizes"]
    assert case["exit"] == 0, case["stderr"]
    combined = case["result"][-1]["measurements"]

    assert combined["sizes_equal"] is False
    assert combined["size_ratio_max"] == pytest.approx(16 / 12, abs=1e-6)  # 20 / 16 across, 16 / 12 down
    assert combined["base_color_width"] == 16 and combined["roughness_width"] == 20


def test_a_role_may_be_given_once_per_asset_and_images_without_an_asset_are_not_combined(summary):
    assert "base_color" in error(summary, "combined_twice")

    documents = summary["cases"]["several_without_asset"]["result"]
    assert [document["asset"] for document in documents] == ["grey128", "dark"]


def test_a_profile_rule_on_a_prefixed_id_passes_and_fails(summary):
    passed = summary["cases"]["profile_pass"]
    assert passed["exit"] == 0, passed["stderr"]
    combined = passed["result"][-1]
    assert combined["passed"] is True
    assert [rule["status"] for rule in combined["rules"]] == ["pass", "pass"]
    assert combined["measurements"]["metallic_mid_fraction"] == 0.1  # the bounds are from the profile's settings

    failed = summary["cases"]["profile_fail"]
    assert failed["exit"] == 1, failed["stderr"]
    combined = failed["result"][-1]
    assert combined["passed"] is False
    assert [(rule["id"], rule["status"]) for rule in combined["rules"]] == [
        ("base_color_luminance_srgb_p05", "fail"), ("metallic_mid_fraction", "pass"),
    ]
    assert combined["rules"][0]["value"] == pytest.approx(20, abs=1e-3)
    assert all(document["passed"] is True for document in failed["result"][:-1])  # rules they do not measure


def test_a_brief_texture_report_keeps_only_the_failed_rules_and_the_same_exit_code(summary):
    brief = summary["cases"]["profile_fail_brief"]

    assert brief["exit"] == 1, brief["stderr"]
    combined = brief["result"][-1]
    assert [rule["id"] for rule in combined["rules"]] == ["base_color_luminance_srgb_p05"]
    assert combined["passed_rules"] == 1 and "measurements" not in combined
    assert [member["role"] for member in combined["images"]] == ["base_color", "metallic"]


def test_a_missing_image_an_unknown_role_and_a_missing_role_are_usage_errors(summary):
    assert "does not exist" in error(summary, "missing_image")
    assert "albedo" in error(summary, "unknown_role")
    assert "--role" in error(summary, "missing_role")


def test_the_scene_keeps_no_images(summary):
    assert summary["images"]["after"] == summary["images"]["before"]
