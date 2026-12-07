"""End-to-end test of the headless part of the crate example: model, bake, export, validate."""
import json
import os
import subprocess

VALIDATOR = os.environ.get("GAMEART_GLTF_VALIDATOR")


def test_crate_pipeline_produces_a_valid_glb(crate_build):
    exported = crate_build.exported
    assert exported["materials"] == ["M_Crate_01"]
    assert exported["lowest_z"] == 0.0
    assert sorted(path.name for path in crate_build.textures.iterdir()) == [
        "SM_Crate_01_BaseColor.png",
        "SM_Crate_01_Normal.png",
        "SM_Crate_01_ORM.png",
    ]

    report = json.loads(
        subprocess.run([VALIDATOR, "-o", str(crate_build.glb)], check=True, capture_output=True, text=True).stdout
    )
    assert report["issues"]["numErrors"] == 0
    assert report["info"]["totalTriangleCount"] == exported["triangles"]
    assert report["info"]["materialCount"] == 1
