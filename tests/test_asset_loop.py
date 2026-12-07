"""The headless part of the asset loop on the crate, driven only by its example profile.

Model, UV pipeline, bake, LOD levels, collision mesh, verified export, glTF report. Each tool has its own tests;
this one checks that they work on each other's output.
"""
import json

import pytest

from gameart import __main__ as cli
from tests.blender_run import BLENDER, MODEL_CRATE, ROOT, VALIDATOR, run_blender, run_tool

PROFILE = ROOT / "examples" / "crate" / "art-profile.json"
ASSET = "SM_Crate_01"
TEST_BAKE = ("--size", 64, "--samples", 1, "--margin-pixels", 2, "--device", "CPU")

pytestmark = pytest.mark.skipif(
    not (BLENDER and VALIDATOR), reason="GAMEART_BLENDER and GAMEART_GLTF_VALIDATOR are not set"
)


def test_the_crate_goes_through_every_step_with_its_profile(tmp_path):
    model, unwrapped, baked = (tmp_path / name for name in ("model.blend", "uv.blend", "baked.blend"))
    with_lods, complete = tmp_path / "lods.blend", tmp_path / "complete.blend"

    run_blender(MODEL_CRATE, "--output", model)
    uv, _ = run_tool(
        model, "uv", "--object", ASSET, "--steps", "seams,unwrap,density,pack,lightmap",
        "--profile", PROFILE, "--save", unwrapped,
    )
    assert uv["measurements"]["uv_overlapping_faces"] == 0

    source, _ = run_tool(unwrapped, "measure", "--object", ASSET, "--profile", PROFILE)
    assert source["passed"] is True
    statuses = {rule["id"]: rule["status"] for rule in source["rules"]}
    assert "fail" not in statuses.values()
    assert statuses["uv_island_min_width_pixels"] == "pass"  # the texture size comes from the profile's settings

    run_tool(
        unwrapped, "bake", "--object", ASSET, "--profile", PROFILE, *TEST_BAKE,
        "--textures-dir", tmp_path / "textures", "--material-name", "M_Crate_01", "--save", baked,
    )
    lods, _ = run_tool(
        baked, "lod", "--object", ASSET, "--profile", PROFILE,
        "--no-preserve-uv-seams", "--no-preserve-sharp", "--no-preserve-boundaries", "--save", with_lods,
    )
    assert lods["measurements"]["lod_levels"] == 3
    run_tool(with_lods, "collision", "--object", ASSET, "--profile", PROFILE, "--save", complete)

    exported, _ = run_tool(
        complete, "export", "--object", ASSET, "--profile", PROFILE, "--class", "test_prop_lods",
        "--output-dir", tmp_path / "export",
    )
    assert exported["verified"] is True
    assert exported["passed"] is True

    report_path = tmp_path / "gltf_report.json"
    exit_code = cli.main([
        "gltf-measure", "--file", str(tmp_path / "export" / f"{ASSET}.glb"), "--validator", VALIDATOR,
        "--profile", str(PROFILE), "--class", "test_prop_lods", "--output", str(report_path),
    ])
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert report["measurements"]["validator_errors"] == 0
    assert report["measurements"]["triangles"] == sum(lods["measurements"]["lod_triangles"]) + 108
