"""Tests of the bake command in headless Blender: 64 pixel textures and a few samples, a launch takes seconds."""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gameart import jobs
from png_pixels import pixel, read_png

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "gameart" / "blender" / "run.py"
BLENDER_SCRIPTS = ROOT / "tests" / "blender"

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

SIZE = 64
SELF_ARGS = [
    "--size", SIZE, "--samples", 2, "--margin-pixels", 3, "--image-format", "PNG", "--device", "CPU",
]
HIGH_TO_LOW_ARGS = [*SELF_ARGS, "--cage-extrusion", 0.2, "--max-ray-distance", 0.5]
FLAT_NORMAL = (128, 128, 255)
RED, BLUE = (255, 0, 0), (0, 0, 255)
GREY_FILL = (128, 128, 128)
TOLERANCE = 2  # Out of 255: rounding of 8-bit textures.


def run_job(jobs_dir, action, *args, expected_exit=0):
    completed = subprocess.run(
        [sys.executable, "-m", "gameart", "job", action, "--jobs-dir", str(jobs_dir), *map(str, args)],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
    return json.loads(completed.stdout)


def blender_command(script, *script_args, blend=None):
    command = [BLENDER, "--background", "--factory-startup", "--python-exit-code", "1"]
    if blend is not None:
        command.append(str(blend))
    return [*command, "--python", str(script), "--", *map(str, script_args)]


def run_blender(script, *script_args, blend=None, expected_exit=0):
    completed = subprocess.run(blender_command(script, *script_args, blend=blend), capture_output=True, text=True)
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
    return completed


def bake(scenes, tmp_path, *args, name="out", expected_exit=0):
    """Run `bake` on the scenes file; returns the parsed result document, or the stderr when it must fail."""
    output = tmp_path / f"{name}.json"
    completed = run_blender(
        RUN, "bake", *args, "--textures-dir", tmp_path / "textures", "--output", output, blend=scenes,
        expected_exit=expected_exit,
    )
    return json.loads(output.read_text(encoding="utf-8")) if expected_exit == 0 else completed.stderr


def assert_color(actual, expected, tolerance=TOLERANCE):
    assert all(abs(a - e) <= tolerance for a, e in zip(actual, expected)), f"{actual} is not {expected}"


def channel_stats(path, channel):
    values = [px[channel] for row in read_png(path)[3] for px in row]
    return min(values), max(values), statistics.pstdev(values)


@pytest.fixture(scope="session")
def scenes(tmp_path_factory):
    blend = tmp_path_factory.mktemp("bake_scenes") / "bake.blend"
    run_blender(BLENDER_SCRIPTS / "build_bake_scenes.py", "--output", blend)
    return blend


def test_self_bake_puts_the_colours_in_their_uv_regions_and_extends_the_margin(scenes, tmp_path):
    result = bake(scenes, tmp_path, "--object", "Plane_TwoColor", *SELF_ARGS, "--maps", "base_color",
                  "--fill", '{"base_color": [0.5, 0.5, 0.5]}')

    image = result["images"][0]
    assert (image["width"], image["height"], image["colorspace"], image["maps"]) == (SIZE, SIZE, "sRGB", ["base_color"])
    path = image["path"]
    assert_color(pixel(path, 0.25, 0.5), RED)
    assert_color(pixel(path, 0.75, 0.5), BLUE)
    assert_color(pixel(path, 0.5, 0.5), GREY_FILL)  # between the islands: the fill value
    assert_color(pixel(path, 0.5, 0.02), GREY_FILL)  # below the islands
    assert_color(pixel(path, 0.42, 0.5), RED)  # 1.5 texels outside the left island: inside the margin of 3 texels
    assert_color(pixel(path, 0.58, 0.5), BLUE)
    assert result["mode"] == "self" and result["device"] == "CPU" and result["device_note"] is None
    assert set(result["timings"]["maps"]) == {"base_color"}


def test_channel_packing_puts_each_map_or_constant_in_its_channel(scenes, tmp_path):
    packing = {"orm": ["ao", "roughness", "metallic"], "mix": ["roughness", 0.5, "metallic.r", 1.0]}
    result = bake(scenes, tmp_path, "--object", "Plane_Const", *SELF_ARGS, "--maps", "ao,roughness,metallic,base_color",
                  "--packing", json.dumps(packing))

    images = {Path(image["path"]).name: image for image in result["images"]}
    assert sorted(images) == ["Plane_Const_base_color.png", "Plane_Const_mix.png", "Plane_Const_orm.png"]
    assert images["Plane_Const_orm.png"]["channels"] == {"r": "ao", "g": "roughness", "b": "metallic"}
    assert images["Plane_Const_orm.png"]["colorspace"] == "Non-Color"
    assert_color(pixel(images["Plane_Const_orm.png"]["path"], 0.5, 0.5), (255, 64, 255))  # roughness 0.25, metallic 1
    assert_color(pixel(images["Plane_Const_mix.png"]["path"], 0.5, 0.5), (64, 128, 255, 255))
    assert_color(pixel(images["Plane_Const_base_color.png"]["path"], 0.5, 0.5), (231, 231, 231))  # 0.8 in sRGB


def test_material_id_gives_each_slot_its_own_colour(scenes, tmp_path):
    result = bake(scenes, tmp_path, "--object", "Plane_Slots", *SELF_ARGS, "--maps", "material_id")

    path = result["images"][0]["path"]
    left, right = pixel(path, 0.25, 0.5), pixel(path, 0.75, 0.5)
    assert left != right
    assert [entry["color"] for entry in result["material_ids"]] == [list(left), list(right)]
    assert [entry["material"] for entry in result["material_ids"]] == ["M_Slot0", "M_Slot1"]


def test_coverage_marks_exactly_the_texels_of_the_islands(scenes, tmp_path):
    error = bake(scenes, tmp_path, "--object", "Plane_TwoColor", *SELF_ARGS, "--maps", "coverage",
                 "--fill", '{"coverage": [0.5, 0.5, 0.5]}', expected_exit=2)
    assert "cannot be filled" in error

    result = bake(scenes, tmp_path, "--object", "Plane_TwoColor", *SELF_ARGS, "--maps", "coverage")

    path = result["images"][0]["path"]
    assert_color(pixel(path, 0.25, 0.5), (255, 255, 255))  # inside the left island
    assert_color(pixel(path, 0.42, 0.5), (0, 0, 0))  # 1.5 texels outside it: no margin, although one of 3 is set
    assert_color(pixel(path, 0.5, 0.5), (0, 0, 0))
    assert result["maps_not_in_material"] == []


def test_curvature_and_thickness_follow_the_shape(scenes, tmp_path):
    result = bake(scenes, tmp_path, "--object", "Plane_Const", "--object", "Cube_Thick", "--object", "Slab_Thin",
                  *SELF_ARGS, "--maps", "curvature,thickness", "--thickness-distance", 0.5)

    paths = {(entry["object"], image["maps"][0]): image["path"] for entry in result for image in entry["images"]}
    assert_color(pixel(paths["Plane_Const", "curvature"], 0.5, 0.5), (128, 128, 128))  # flat: 0.5
    assert channel_stats(paths["Cube_Thick", "curvature"], 0)[1] > 160  # convex corners: above 0.5
    assert channel_stats(paths["Cube_Thick", "thickness"], 0)[1] >= 250  # centres of faces: a full 0.5 m of solid
    assert channel_stats(paths["Slab_Thin", "thickness"], 0)[1] < 40  # 2 cm thick: the rays leave after a hand's width


def test_high_to_low_normal_of_a_bumpy_plane_is_not_flat_and_of_a_flat_plane_is(scenes, tmp_path):
    result = bake(scenes, tmp_path, "--low", "Bumpy_low", "--low", "Flat_low", "--pair-suffixes", "_high,_low",
                  *HIGH_TO_LOW_ARGS, "--maps", "normal", "--fill", '{"normal": [0.5, 0.5, 1.0]}')

    normals = {entry["object"]: entry["images"][0]["path"] for entry in result}
    assert [entry["high"] for entry in result] == [["Bumpy_high"], ["Flat_high"]]
    assert channel_stats(normals["Bumpy_low"], 0)[2] > 10  # standard deviation of the red channel
    assert channel_stats(normals["Bumpy_low"], 2)[0] < 250
    flat = read_png(normals["Flat_low"])[3]
    assert all(abs(px[i] - FLAT_NORMAL[i]) <= TOLERANCE for row in flat for px in row for i in range(3))
    assert result[0]["mode"] == "high_to_low"


def test_high_to_low_with_explicit_objects(scenes, tmp_path):
    result = bake(scenes, tmp_path, "--low", "Bumpy_low", "--high", "Bumpy_high", *HIGH_TO_LOW_ARGS, "--maps", "normal")

    assert result["high"] == ["Bumpy_high"]
    assert channel_stats(result["images"][0]["path"], 0)[2] > 10


@pytest.mark.parametrize("args, key", [
    (["--object", "Plane_Const", "--samples", 2, "--margin-pixels", 3, "--image-format", "PNG", "--device", "CPU",
      "--maps", "ao"], "bake.size"),
    (["--object", "Plane_Const", *SELF_ARGS], "bake.maps"),
    (["--low", "Bumpy_low", "--high", "Bumpy_high", *SELF_ARGS, "--max-ray-distance", 0.5, "--maps", "normal"],
     "bake.cage_extrusion"),
    (["--low", "Bumpy_low", "--high", "Bumpy_high", *SELF_ARGS, "--cage-extrusion", 0.2, "--maps", "normal"],
     "bake.max_ray_distance"),
    (["--object", "Plane_Const", *SELF_ARGS, "--maps", "thickness"], "bake.thickness_distance"),
    (["--low", "Bumpy_low", *HIGH_TO_LOW_ARGS, "--maps", "normal"], "bake.pair_suffixes"),
])
def test_a_missing_required_value_is_a_usage_error_that_names_the_key(scenes, tmp_path, args, key):
    error = bake(scenes, tmp_path, *args, expected_exit=2)

    assert f"'{key}'" in error
    assert not (tmp_path / "textures").exists()


def test_settings_come_from_the_profile_and_arguments_win(scenes, tmp_path):
    profile = tmp_path / "art-profile.json"
    profile.write_text(json.dumps({
        "name": "bake-test",
        "classes": {"plane": {"match": "Plane_*", "settings": {"bake": {
            "size": 32, "samples": 2, "margin_pixels": 2, "maps": ["roughness"], "image_format": "PNG",
            "device": "CPU", "fill": {"roughness": [1.0]},
        }}}},
    }), encoding="utf-8")

    result = bake(scenes, tmp_path, "--object", "Plane_TwoColor", "--profile", profile, "--size", SIZE)

    image = result["images"][0]
    assert image["maps"] == ["roughness"]  # from the profile
    assert image["width"] == SIZE  # the argument wins over the profile's 32
    assert_color(pixel(image["path"], 0.5, 0.5), (255, 255, 255))  # the profile's fill, where no island is


def test_baked_material_and_saved_file(scenes, tmp_path):
    saved = tmp_path / "baked.blend"
    result = bake(scenes, tmp_path, "--object", "Plane_Const", *SELF_ARGS,
                  "--maps", "base_color,normal,ao,roughness,metallic,curvature",
                  "--packing", '{"orm": ["ao", "roughness", "metallic"]}', "--material-name", "M_Baked",
                  "--save", saved)

    assert result["material"] == "M_Baked"
    assert result["maps_not_in_material"] == ["curvature"]
    inspected = run_blender(BLENDER_SCRIPTS / "inspect_bake_material.py", "--object", "Plane_Const", blend=saved)
    document = json.loads(next(line for line in inspected.stdout.splitlines() if line.startswith("inspect "))[8:])
    assert document["slots"] == ["M_Baked"] and document["material_indices"] == [0]
    assert ["SEPARATE_COLOR", "Green", "BSDF_PRINCIPLED", "Roughness"] in document["links"]
    assert ["SEPARATE_COLOR", "Blue", "BSDF_PRINCIPLED", "Metallic"] in document["links"]
    assert ["SEPARATE_COLOR", "Red", "GROUP", "Socket_0"] in document["links"]  # the glTF occlusion group
    assert ["NORMAL_MAP", "Normal", "BSDF_PRINCIPLED", "Normal"] in document["links"]
    assert len(document["images"]) == 3  # base colour, normal, orm
    assert document["image_datablocks"] == ["Plane_Const_base_color", "Plane_Const_normal", "Plane_Const_orm"]


def test_a_material_name_that_exists_is_a_usage_error_and_not_a_numbered_copy(scenes, tmp_path):
    saved = tmp_path / "baked.blend"
    bake(scenes, tmp_path, "--object", "Plane_Const", *SELF_ARGS, "--maps", "base_color", "--material-name", "M_Baked",
         "--save", saved)

    error = bake(saved, tmp_path, "--object", "Plane_Const", *SELF_ARGS, "--maps", "base_color",
                 "--material-name", "M_Baked", name="again", expected_exit=2)

    assert "'M_Baked' exists already" in error


def test_the_scene_is_exactly_as_before_after_baking(scenes, tmp_path):
    completed = run_blender(BLENDER_SCRIPTS / "check_bake_state.py", "--textures-dir", tmp_path, blend=scenes)

    assert "STATE OK" in completed.stdout


def test_a_bake_runs_as_a_job_and_reports_progress(scenes, tmp_path):
    jobs_dir = tmp_path / "jobs"
    command = blender_command(
        RUN, "bake", "--object", "Plane_Const", *SELF_ARGS, "--maps", "ao,roughness,metallic",
        "--textures-dir", tmp_path / "textures", "--output", tmp_path / "result.json", blend=scenes,
    )

    job = run_job(jobs_dir, "start", "--name", "bake", "--", *command)
    finished = run_job(jobs_dir, "wait", job["id"], "--timeout", 120)

    assert finished["state"] == "succeeded", finished["log"]
    progress = json.loads((Path(job["directory"]) / "progress.json").read_text(encoding="utf-8"))
    assert progress["fraction"] == 1.0 and progress["step"] == "done"
    assert finished["progress"]["fraction"] == 1.0
    assert (tmp_path / "textures" / "Plane_Const_ao.png").is_file()
    assert json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))["object"] == "Plane_Const"


def test_cancelling_a_job_ends_the_blender_process(tmp_path):
    jobs_dir, pid_file = tmp_path / "jobs", tmp_path / "blender.pid"
    sleep = f"import os, time; open(r'{pid_file}', 'w').write(str(os.getpid())); time.sleep(600)"
    job = run_job(jobs_dir, "start", "--", BLENDER, "--background", "--factory-startup", "--python-expr", sleep)
    try:
        deadline = time.monotonic() + 60
        while not pid_file.is_file():
            assert time.monotonic() < deadline, "Blender did not start"
            time.sleep(0.1)
        blender_pid = int(pid_file.read_text())
        assert jobs.pid_alive(blender_pid)

        assert run_job(jobs_dir, "cancel", job["id"])["state"] == "cancelled"

        deadline = time.monotonic() + 30
        while jobs.pid_alive(blender_pid):
            assert time.monotonic() < deadline, "Blender is still running after the cancel"
            time.sleep(0.1)
    finally:
        if jobs.pid_alive(job["pid"]):
            run_job(jobs_dir, "cancel", job["id"])
