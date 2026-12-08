"""Tests of the UV steps and the `uv` command: small meshes with known numbers and the crate example."""
import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "gameart" / "blender" / "run.py"
SCENARIOS = ROOT / "tests" / "blender" / "uv_scenarios.py"
MODEL_CRATE = ROOT / "examples" / "crate" / "model_crate.py"

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

DENSITY = 256  # pixels per metre
TEXTURE = 1024
PADDING = 8
DENSITY_TOLERANCE = 0.01  # share of the target
RASTER_TOLERANCE = 1.0  # pixels; a UV edge that cuts a raster cell counts only when the cell's sample is inside


def run_blender(script, *script_args, blend=None, expected_exit=0):
    command = [BLENDER, "--background", "--factory-startup"]
    if blend is not None:
        command.append(str(blend))
    command += ["--python-exit-code", "1", "--python", str(script), "--", *map(str, script_args)]
    completed = subprocess.run(command, capture_output=True, text=True)
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
    return completed


def run_uv(blend, *args, expected_exit=0):
    return run_blender(RUN, "uv", *args, blend=blend, expected_exit=expected_exit)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture(scope="session")
def scenarios(tmp_path_factory):
    work = tmp_path_factory.mktemp("uv")
    run_blender(SCENARIOS, "--blend", work / "meshes.blend", "--result", work / "result.json")
    return work / "meshes.blend", read_json(work / "result.json")


@pytest.fixture(scope="session")
def crate(tmp_path_factory):
    blend = tmp_path_factory.mktemp("crate") / "crate.blend"
    run_blender(MODEL_CRATE, "--output", blend)
    return blend


def test_seams_are_counted_per_criterion(scenarios):
    seams = scenarios[1]["seams"]

    assert seams["sharp"] == {"seams_before": 0, "sharp_edges": 3, "seams": 3}
    assert seams["borders"] == {"seams_before": 3, "material_border_edges": 8, "seams": 8}
    # The edge between bottom and right is sharp and a material border: ten seams, not eleven.
    assert seams["both"] == {"seams_before": 8, "sharp_edges": 3, "material_border_edges": 8, "seams": 10}
    assert seams["kept"] == {"seams_before": 10, "seams": 10}
    assert seams["angle_below"] == {"seams_before": 10, "angle_edges": 12, "seams": 12}
    assert seams["angle_above"] == {"seams_before": 12, "angle_edges": 0, "seams": 0}
    assert seams["measured_seams_after_both"] == 10


def test_the_seams_cut_the_islands_of_every_unwrap_method(scenarios):
    seams = scenarios[1]["seams"]

    # Ten seams leave two edges uncut: top and front stay together, back and left stay together.
    assert {"angle_based", "conformal", "minimum_stretch", "smart_project"} <= set(seams["methods"])
    assert [seams["unwrap"][method] for method in ("angle_based", "conformal", "minimum_stretch")] == [4, 4, 4]
    assert seams["unwrap"]["smart_project"] > 1
    assert "angle" in seams["smart_project_without_angle"]


def test_density_normalisation_ends_at_the_target(scenarios):
    density = scenarios[1]["density"]
    before, normalized = density["before"], density["normalized"]

    assert before["texel_density_max"] / before["texel_density_min"] > 2.5
    assert normalized["uv_islands"] == 4
    assert normalized["texel_density_min"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    assert normalized["texel_density_max"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    result = density["normalize"]
    assert result["islands"] == 4
    assert result["texel_density_before"]["min"] == pytest.approx(before["texel_density_min"], rel=1e-3)
    assert result["texel_density_before"]["max"] == pytest.approx(before["texel_density_max"], rel=1e-3)
    assert result["texel_density_after"]["mean"] == pytest.approx(DENSITY, rel=1e-3)
    assert result["fits_unit_square"] is True


def test_packing_keeps_the_padding_the_density_and_the_islands_apart(scenarios):
    density = scenarios[1]["density"]
    packed = density["packed"]

    assert packed["uv_overlapping_faces"] == 0
    assert packed["uv_out_of_bounds_faces"] == 0
    assert packed["uv_island_min_gap_pixels"] >= PADDING - RASTER_TOLERANCE
    assert packed["texel_density_min"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    assert packed["texel_density_max"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    result = density["pack"]
    assert result["fits_unit_square"] is True
    assert result["scale_kept"] is True
    assert result["coverage"] == pytest.approx(packed["uv_coverage"], abs=1e-3)


def test_packing_without_keep_scale_reports_that_it_resized_the_islands(scenarios):
    density = scenarios[1]["density"]

    assert density["pack_rescaled"]["scale_kept"] is False
    assert density["pack_rescaled"]["fits_unit_square"] is True
    assert density["rescaled"]["texel_density_min"] > DENSITY * (1 + DENSITY_TOLERANCE)
    assert density["rescaled"]["uv_island_min_gap_pixels"] >= PADDING - RASTER_TOLERANCE


def test_islands_that_do_not_fit_are_reported_and_not_shrunk(scenarios):
    density = scenarios[1]["density"]

    assert density["big_normalize"]["fits_unit_square"] is False
    assert density["big_normalize"]["fit_scale_factor"] == pytest.approx(0.4, abs=1e-5)
    assert density["big_normalized"]["texel_density_min"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    assert density["big_normalized"]["texel_density_max"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    assert density["big_pack"]["fits_unit_square"] is False
    assert density["big_pack"]["scale_kept"] is True
    assert density["big_pack"]["packer"] == "blender"  # the rectangles do not fit either: Blender's result is kept


def test_islands_that_blender_cannot_pack_into_0_1_are_packed_as_rectangles(scenarios):
    boxes = scenarios[1]["boxes"]

    assert boxes["blender_alone"]["uv_out_of_bounds_faces"] > 0  # the operator alone leaves the premise true
    assert boxes["pack"]["packer"] == "rectangles"
    assert boxes["pack"]["fits_unit_square"] is True
    assert boxes["pack"]["scale_kept"] is True
    packed = boxes["packed"]
    assert packed["uv_overlapping_faces"] == 0
    assert packed["uv_out_of_bounds_faces"] == 0
    assert packed["uv_island_min_gap_pixels"] >= PADDING - RASTER_TOLERANCE
    assert packed["texel_density_min"] == pytest.approx(TEXTURE, rel=DENSITY_TOLERANCE)
    assert packed["texel_density_max"] == pytest.approx(TEXTURE, rel=DENSITY_TOLERANCE)


def test_islands_that_blender_packs_are_left_where_it_put_them(scenarios):
    density = scenarios[1]["density"]

    assert density["pack"]["packer"] == "blender"
    assert density["pack_rescaled"]["packer"] == "blender"


def test_the_lightmap_layer_has_no_overlaps_and_the_first_layer_is_unchanged(scenarios):
    lightmap = scenarios[1]["lightmap"]

    assert lightmap["before"]["uv_overlapping_faces"] == 5
    assert lightmap["before"]["uv_out_of_bounds_faces"] == 1
    assert "lightmap_uv_overlapping_faces" not in lightmap["before"]
    assert lightmap["after"]["lightmap_uv_overlapping_faces"] == 0
    assert lightmap["after"]["lightmap_uv_out_of_bounds_faces"] == 0
    assert lightmap["after"]["uv_overlapping_faces"] == 5
    assert lightmap["layer_unchanged"] is True
    assert lightmap["make"] == {"layer": "Lightmap", "created": True, "islands": 6}
    assert lightmap["update"]["created"] is False
    assert lightmap["layers"] == [["UVMap", True, True], ["Lightmap", False, False]]
    assert lightmap["lightmap_measure_without_layer"] == []


def flat(face):
    return [value for corner in face for value in corner]


def test_trim_fitting_puts_the_faces_of_the_material_inside_the_rect(scenarios):
    trims = scenarios[1]["trims"]

    # The first island (0.2 x 0.1) fills the height of [0, 0.75, 1, 1] and starts at u_min.
    assert flat(trims["height_faces"][0]) == pytest.approx([0.0, 0.75, 0.5, 0.75, 0.5, 1.0, 0.0, 1.0])
    # The second (0.8 x 0.1) is limited by the width; it fills it and is centred in v.
    assert flat(trims["height_faces"][1]) == pytest.approx([0.0, 0.8125, 1.0, 0.8125, 1.0, 0.9375, 0.0, 0.9375])
    assert trims["height"] == {"material": "M_Trim", "fit": "height", "faces": 2, "islands": 2, "islands_limited": 1}
    # Fit "width" fills [0.25, 0, 0.75, 0.5] in u and starts at v_min.
    assert flat(trims["width_faces"][0]) == pytest.approx([0.25, 0.0, 0.75, 0.0, 0.75, 0.25, 0.25, 0.25])
    assert trims["width"]["islands_limited"] == 0
    for face in trims["stretch_faces"]:
        assert flat(face) == pytest.approx([0.0, 0.5, 0.5, 0.5, 0.5, 1.0, 0.0, 1.0])
    for face in trims["height_faces"]:
        assert all(0.0 <= u <= 1.0 and 0.75 <= v <= 1.0 for u, v in face)
    assert trims["other_untouched"] is True


def test_trim_fitting_refuses_what_it_cannot_do(scenarios):
    trims = scenarios[1]["trims"]

    assert "contain faces of other materials" in trims["mixed"]
    assert "M_Missing" in trims["unknown_material"]
    assert "tile" in trims["unknown_fit"]


def test_island_gaps_are_measured_in_pixels(scenarios):
    gaps = scenarios[1]["gaps"]

    assert gaps["gap"]["uv_islands"] == 2
    assert gaps["gap"]["uv_island_min_gap_pixels"] == pytest.approx(0.05 * TEXTURE, abs=RASTER_TOLERANCE)
    assert gaps["gap"]["uv_island_min_width_pixels"] == pytest.approx(0.3 * TEXTURE, abs=RASTER_TOLERANCE)
    assert gaps["alone"]["uv_islands"] == 1
    assert gaps["alone"]["uv_island_min_gap_pixels"] == pytest.approx(0.25 * TEXTURE, abs=RASTER_TOLERANCE)
    assert gaps["alone_without_size"]["uv_islands"] == 1
    assert "uv_island_min_gap_pixels" not in gaps["alone_without_size"]
    assert "uv_island_min_width_pixels" not in gaps["alone_without_size"]


@pytest.mark.parametrize("mode", ["OBJECT", "EDIT"])
@pytest.mark.parametrize("step", ["seams", "unwrap", "density", "pack", "lightmap"])
def test_a_step_restores_selection_active_object_and_mode(scenarios, mode, step):
    state = scenarios[1]["restore"][f"{mode}_{step}"]

    assert state["after"] == state["before"]


def test_a_step_restores_the_face_selection(scenarios):
    assert scenarios[1]["restore"]["selected_faces"] == 2


def test_a_missing_value_is_a_usage_error_that_names_the_argument_and_the_key(scenarios):
    completed = run_uv(
        scenarios[0], "--object", "UV_Strips", "--steps", "density,pack", "--texel-density", DENSITY, "--pack-rotate",
        expected_exit=2,
    )

    assert "uv.texture_size" in completed.stderr
    assert "--texture-size" in completed.stderr


def test_the_smart_project_angle_is_required(scenarios):
    completed = run_uv(
        scenarios[0], "--object", "UV_Strips", "--steps", "unwrap", "--unwrap-method", "smart_project",
        expected_exit=2,
    )

    assert "uv.unwrap.angle" in completed.stderr


def test_profile_settings_are_used_and_an_argument_overrides_them(scenarios, tmp_path):
    blend = scenarios[0]
    settings = {
        "uv": {"texel_density": DENSITY, "texture_size": TEXTURE, "padding_pixels": PADDING, "pack": {"rotate": True}}
    }
    profile = tmp_path / "profile.json"
    profile.write_text(
        json.dumps({"name": "uv-test", "classes": {"prop": {"match": "UV_*", "settings": settings}}}),
        encoding="utf-8",
    )
    common = ("--object", "UV_Strips", "--steps", "density,pack", "--profile", profile)

    run_uv(blend, *common, "--output", tmp_path / "profile_result.json")
    run_uv(blend, *common, "--texel-density", DENSITY // 2, "--output", tmp_path / "argument.json")

    from_profile = read_json(tmp_path / "profile_result.json")
    from_argument = read_json(tmp_path / "argument.json")
    assert from_profile["measurements"]["texel_density_mean"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    assert from_profile["steps"]["pack"]["scale_kept"] is True
    assert from_profile["measurements"]["uv_island_min_gap_pixels"] >= PADDING - RASTER_TOLERANCE
    assert from_argument["measurements"]["texel_density_mean"] == pytest.approx(DENSITY / 2, rel=DENSITY_TOLERANCE)


def test_the_input_file_is_only_overwritten_by_save(scenarios, tmp_path):
    blend = scenarios[0]
    before = sha256(blend)
    saved = tmp_path / "saved.blend"
    arguments = (
        "--object", "UV_Strips", "--steps", "density", "--texel-density", DENSITY, "--texture-size", TEXTURE,
        "--output", tmp_path / "result.json",
    )

    run_uv(blend, *arguments)
    assert sha256(blend) == before
    run_uv(blend, *arguments, "--save", saved)
    assert sha256(blend) == before
    assert saved.is_file()
    measured = tmp_path / "measured.json"
    run_blender(RUN, "measure", "--object", "UV_Strips", "--texture-size", TEXTURE, "--output", measured, blend=saved)
    assert read_json(measured)["measurements"]["texel_density_mean"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)


def test_the_full_sequence_on_the_crate_gives_an_even_layout_without_overlaps(crate, tmp_path):
    baseline = tmp_path / "baseline.json"
    run_blender(RUN, "measure", "--object", "SM_Crate_01", "--texture-size", TEXTURE, "--output", baseline, blend=crate)
    run_uv(
        crate, "--object", "SM_Crate_01", "--steps", "seams,unwrap,density,pack,lightmap",
        "--seams-from-sharp", "--seams-from-material-borders", "--unwrap-method", "angle_based",
        "--texel-density", DENSITY, "--texture-size", TEXTURE, "--padding-pixels", PADDING, "--pack-rotate",
        "--lightmap-layer", "Lightmap", "--lightmap-padding-pixels", 4, "--lightmap-texture-size", 256,
        "--output", tmp_path / "uv.json",
    )

    smart = read_json(baseline)["measurements"]
    result = read_json(tmp_path / "uv.json")
    measured = result["measurements"]
    assert result["steps"]["density"]["fits_unit_square"] is True
    assert result["steps"]["pack"]["scale_kept"] is True
    assert measured["uv_overlapping_faces"] == 0
    assert measured["uv_out_of_bounds_faces"] == 0
    assert measured["lightmap_uv_overlapping_faces"] == 0
    assert measured["lightmap_uv_out_of_bounds_faces"] == 0
    assert measured["uv_island_min_gap_pixels"] >= PADDING - RASTER_TOLERANCE
    assert measured["texel_density_mean"] == pytest.approx(DENSITY, rel=DENSITY_TOLERANCE)
    assert measured["uv_island_min_width_pixels"] > 10 * smart["uv_island_min_width_pixels"]


def test_trims_come_from_the_argument_or_from_the_settings(scenarios, tmp_path):
    blend = scenarios[0]
    trims = [{"material": "M_Trim", "rect": [0, 0.75, 1, 1], "fit": "height"}]
    profile = tmp_path / "trims.json"
    profile.write_text(
        json.dumps({"name": "trims", "classes": {"prop": {"match": "UV_*", "settings": {"uv": {"trims": trims}}}}}),
        encoding="utf-8",
    )

    common = ("--object", "UV_Trims", "--steps", "trims")
    run_uv(blend, *common, "--trims", json.dumps(trims), "--output", tmp_path / "a.json")
    run_uv(blend, *common, "--profile", profile, "--output", tmp_path / "b.json")

    expected = [{"material": "M_Trim", "fit": "height", "faces": 2, "islands": 2, "islands_limited": 1}]
    assert read_json(tmp_path / "a.json")["steps"]["trims"] == expected
    assert read_json(tmp_path / "b.json")["steps"]["trims"] == expected


def test_unknown_steps_are_a_usage_error(scenarios):
    completed = run_uv(scenarios[0], "--object", "UV_Strips", "--steps", "pack,bevel", expected_exit=2)

    assert "bevel" in completed.stderr
