"""End-to-end test of the headless part of the crate example: model, bake, export, validate."""
import json
import os
import subprocess
from pathlib import Path

import pytest

BLENDER = os.environ.get("GAMEART_BLENDER")
VALIDATOR = os.environ.get("GAMEART_GLTF_VALIDATOR")
CRATE = Path(__file__).resolve().parent.parent / "examples" / "crate"

pytestmark = pytest.mark.skipif(
    not (BLENDER and VALIDATOR), reason="GAMEART_BLENDER and GAMEART_GLTF_VALIDATOR are not set"
)


def run_blender(script, *script_args, blend=None):
    command = [BLENDER, "--background", "--factory-startup"]
    if blend is not None:
        command.append(str(blend))
    command += ["--python-exit-code", "1", "--python", str(CRATE / script), "--", *map(str, script_args)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def test_crate_pipeline_produces_a_valid_glb(tmp_path):
    model = tmp_path / "crate.blend"
    baked = tmp_path / "crate_baked.blend"
    glb = tmp_path / "SM_Crate_01.glb"

    run_blender("model_crate.py", "--output", model)
    run_blender(
        "bake.py", "--output", baked, "--textures-dir", tmp_path / "textures", "--size", 64, "--samples", 4,
        blend=model,
    )
    export_log = run_blender("export_glb.py", "--output", glb, blend=baked)

    exported = json.loads(next(line for line in export_log.splitlines() if line.startswith("export ")).split(" ", 1)[1])
    assert exported["materials"] == ["M_Crate_01"]
    assert exported["lowest_z"] == 0.0
    assert sorted(path.name for path in (tmp_path / "textures").iterdir()) == [
        "SM_Crate_01_BaseColor.png",
        "SM_Crate_01_Normal.png",
        "SM_Crate_01_ORM.png",
    ]

    report = json.loads(subprocess.run([VALIDATOR, "-o", str(glb)], check=True, capture_output=True, text=True).stdout)
    assert report["issues"]["numErrors"] == 0
    assert report["info"]["totalTriangleCount"] == exported["triangles"]
    assert report["info"]["materialCount"] == 1
