import json
import os
import subprocess
from pathlib import Path
from typing import NamedTuple

import pytest

BLENDER = os.environ.get("GAMEART_BLENDER")
VALIDATOR = os.environ.get("GAMEART_GLTF_VALIDATOR")
CRATE = Path(__file__).resolve().parent.parent / "examples" / "crate"


class CrateBuild(NamedTuple):
    glb: Path
    textures: Path
    exported: dict


def run_blender(script, *script_args, blend=None):
    command = [BLENDER, "--background", "--factory-startup"]
    if blend is not None:
        command.append(str(blend))
    command += ["--python-exit-code", "1", "--python", str(CRATE / script), "--", *map(str, script_args)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


@pytest.fixture(scope="session")
def crate_build(tmp_path_factory):
    """Run the headless crate pipeline once per session: model, bake, export."""
    if not (BLENDER and VALIDATOR):
        pytest.skip("GAMEART_BLENDER and GAMEART_GLTF_VALIDATOR are not set")
    work = tmp_path_factory.mktemp("crate")
    model = work / "crate.blend"
    baked = work / "crate_baked.blend"
    glb = work / "SM_Crate_01.glb"

    run_blender("model_crate.py", "--output", model)
    run_blender(
        "bake.py", "--output", baked, "--textures-dir", work / "textures", "--size", 64, "--samples", 4,
        blend=model,
    )
    export_log = run_blender("export_glb.py", "--output", glb, blend=baked)

    exported = json.loads(next(line for line in export_log.splitlines() if line.startswith("export ")).split(" ", 1)[1])
    return CrateBuild(glb, work / "textures", exported)
