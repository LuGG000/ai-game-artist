"""Run Blender headless for the tests that need it."""
import json
import os
import subprocess
from pathlib import Path

BLENDER = os.environ.get("GAMEART_BLENDER")
ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "gameart" / "blender" / "run.py"
HELPERS = ROOT / "tests" / "blender"


def run_blender(script, *script_args, blend=None, expected_exit=0):
    command = [BLENDER, "--background", "--factory-startup"]
    if blend is not None:
        command.append(str(blend))
    command += ["--python-exit-code", "1", "--python", str(script), "--", *map(str, script_args)]
    completed = subprocess.run(command, capture_output=True, text=True)
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
    return completed


def tagged_json(completed, prefix="gameart "):
    """The JSON of the one stdout line that starts with the prefix."""
    line = next(line for line in completed.stdout.splitlines() if line.startswith(prefix))
    return json.loads(line.removeprefix(prefix))
