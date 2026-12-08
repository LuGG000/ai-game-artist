"""Run Blender headless for the tests of the Blender-side tools."""
import json
import os
import subprocess
from pathlib import Path

BLENDER = os.environ.get("GAMEART_BLENDER")
VALIDATOR = os.environ.get("GAMEART_GLTF_VALIDATOR")
ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "gameart" / "blender" / "run.py"
SCRIPTS = ROOT / "tests" / "blender"
MODEL_CRATE = ROOT / "examples" / "crate" / "model_crate.py"
SMOKE_TEST_PROFILE = ROOT / "profiles" / "examples" / "smoke-test.json"
UNITY_EXPORT_PROFILE = ROOT / "profiles" / "examples" / "unity-export.json"
GODOT_EXPORT_PROFILE = ROOT / "profiles" / "examples" / "godot-export.json"
UNREAL_EXPORT_PROFILE = ROOT / "profiles" / "examples" / "unreal-export.json"
STDOUT_PREFIX = "gameart "


def run_blender(script, *script_args, blend=None, expected_exit=0, cwd=None):
    """Run a script in headless Blender and return the completed process; the exit code must be the expected one."""
    command = [BLENDER, "--background", "--factory-startup"]
    if blend is not None:
        command.append(str(blend))
    command += ["--python-exit-code", "1", "--python", str(script), "--", *map(str, script_args)]
    completed = subprocess.run(command, capture_output=True, text=True, cwd=cwd)
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
    return completed


def run_tool(blend, command, *args, expected_exit=0, cwd=None):
    """Run a command of gameart/blender/run.py and return (result JSON, completed process)."""
    completed = run_blender(RUN, command, *args, blend=blend, expected_exit=expected_exit, cwd=cwd)
    line = next((line for line in completed.stdout.splitlines() if line.startswith(STDOUT_PREFIX)), None)
    return (json.loads(line.removeprefix(STDOUT_PREFIX)) if line else None), completed
