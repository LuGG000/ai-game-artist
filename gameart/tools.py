"""Say which 3D tools this machine has, where they are and whether they run, and start Blender with its MCP server.

An agent does not have to guess: `python -m gameart tools` prints the programs with paths and versions, what is
running, every command of the toolkit and every skill. The paths come from a machine file written once with
`python -m gameart tools --init`; it lives in the user's configuration directory, or where $GAMEART_MACHINE points.
Standard library only.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

MACHINE_ENV = "GAMEART_MACHINE"
ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "gameart" / "blender" / "run.py"
START_MCP = ROOT / "gameart" / "blender" / "start_mcp.py"
PROBE_TIMEOUT = 20.0  # Seconds a program gets to print its version.
PORT_TIMEOUT = 0.5  # Seconds to wait for a local port to answer.
START_POLL = 1.0  # Seconds between two looks at the port while Blender starts.

# Key in the machine file (and its --argument), what it is, the arguments that print its version.
PROGRAMS = (
    ("blender", "Blender executable", ("--version",)),
    ("gltf_validator", "Khronos glTF-Validator executable", ("--version",)),
    ("gltfpack", "gltfpack executable", ("-v",)),
    ("unity", "Unity CLI executable", ("--version",)),
)
DIRECTORIES = (
    ("gltf_tools_dir", "Directory with glTF-Transform installed (node_modules)"),
    ("unity_project", "Unity test project of the toolkit; games use their own (settings engine.unity_project)"),
    ("jobs_dir", "Directory for detached jobs (python -m gameart job)"),
)
SETTINGS = (("blender_mcp_port", "Port of the Blender MCP add-on", int),)


class ToolsError(ValueError):
    """The machine file is missing or cannot be used."""


def machine_file():
    """Where the machine file is: $GAMEART_MACHINE, else the user's configuration directory."""
    if os.environ.get(MACHINE_ENV):
        return Path(os.environ[MACHINE_ENV])
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "gameart" / "machine.json"


def load_machine():
    path = machine_file()
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ToolsError(f"No machine file at '{path}'; write it with `python -m gameart tools --init`") from error
    except json.JSONDecodeError as error:
        raise ToolsError(f"Machine file '{path}' is not valid JSON: {error}") from error


def write_machine(values):
    """Merge values into the machine file. A program that was not given is looked up on PATH once."""
    path = machine_file()
    machine = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    machine.update({key: value for key, value in values.items() if value is not None})
    for key, _description, _version in PROGRAMS:
        if machine.get(key) is None:
            machine[key] = shutil.which(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(machine, indent=2) + "\n", encoding="utf-8")
    return machine


def _version(executable, arguments):
    try:
        completed = subprocess.run(
            [executable, *arguments], capture_output=True, text=True, timeout=PROBE_TIMEOUT, stdin=subprocess.DEVNULL
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = (completed.stdout + completed.stderr).strip().splitlines()
    return lines[0].strip() if lines else None


def _port_open(port):
    with socket.socket() as probe:
        probe.settimeout(PORT_TIMEOUT)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _unity_editors(unity):
    """Running Unity Editors as the Unity CLI reports them; None when the CLI gives no answer."""
    try:
        completed = subprocess.run(
            [unity, "status", "--json"], capture_output=True, text=True, timeout=PROBE_TIMEOUT,
            stdin=subprocess.DEVNULL, env={**os.environ, "UNITY_NO_BANNER": "1"},
        )
        return json.loads(completed.stdout)["data"]["instances"]
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, KeyError, TypeError):
        return None


def blender_commands():
    """Name and summary of every command of gameart/blender/run.py, read from its docstring."""
    listing = RUN.read_text(encoding="utf-8").split('"""')[1]
    return dict(re.findall(r"^    ([a-z][a-z-]*)\s{2,}(.+)$", listing, flags=re.M))


def skills():
    """Name and description of every skill of the toolkit, read from the front matter."""
    found = {}
    for skill in sorted((ROOT / "skills").glob("*/SKILL.md")):
        front_matter = skill.read_text(encoding="utf-8").split("---")[1]
        fields = dict(re.findall(r"^(\w+):\s*(.+)$", front_matter, flags=re.M))
        found[fields["name"]] = fields["description"]
    return found


def invoke_prefix():
    """The command line that runs `python -m gameart` from any folder: through uv when it exists, else this Python."""
    if shutil.which("uv"):
        return f'uv run --project "{ROOT}" python -m gameart'
    return f'"{sys.executable}" -m gameart'


def inventory(cli_commands):
    """Everything an agent needs to choose and start its tools on this machine."""
    machine = load_machine()
    programs = {}
    for key, description, version_arguments in PROGRAMS:
        path = machine.get(key)
        exists = bool(path) and Path(path).is_file()
        programs[key] = {
            "description": description,
            "path": path,
            "exists": exists,
            "version": _version(path, version_arguments) if exists else None,
        }
    directories = {
        key: {
            "description": description,
            "path": machine.get(key),
            "exists": bool(machine.get(key)) and Path(machine[key]).is_dir(),
        }
        for key, description in DIRECTORIES
    }
    port = machine.get("blender_mcp_port")
    blender = programs["blender"]["path"]
    invoke = invoke_prefix()
    return {
        "machine_file": str(machine_file()),
        "toolkit": str(ROOT),
        "invoke": invoke,
        "programs": programs,
        "directories": directories,
        "running": {
            "blender_mcp": {"port": port, "open": _port_open(port) if port else None},
            "unity_editors": _unity_editors(programs["unity"]["path"]) if programs["unity"]["exists"] else None,
        },
        "start": {
            "blender_headless": f'"{blender}" --background --factory-startup <file.blend> --python-exit-code 1 '
            f'--python "{RUN}" -- <command> [options]',
            "blender_with_mcp": f"{invoke} blender-start",
            "unity_editor": f'unity open "{machine.get("unity_project")}" --until-ready',
        },
        "commands": {
            "python -m gameart": cli_commands,
            "blender run.py": blender_commands(),
            "unity command art": {
                "measure": "Measurement document of a model asset or scene object",
                "import": "Import a model file and optionally save a prefab with the settings given",
                "review": "Render an asset isolated, with neutral light, to PNG files",
            },
        },
        "skills": skills(),
    }


def start_blender(port=None, wait=60.0, snapshots=False):
    """Start Blender with a window and its MCP server, detached, and wait until the port answers."""
    machine = load_machine()
    blender = machine.get("blender")
    port = port or machine.get("blender_mcp_port")
    if not blender or not Path(blender).is_file():
        raise ToolsError("The machine file names no Blender executable; set it with `tools --init --blender PATH`")
    if not port:
        raise ToolsError("No port: pass --port or set it with `tools --init --blender-mcp-port PORT`")
    if _port_open(port):
        return {"started": False, "port": port, "open": True, "note": "The port already answers"}

    detach = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    command = [blender, "--python", str(START_MCP), "--", "--port", str(port)]
    if snapshots:
        command.append("--snapshots")
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detach
    )
    deadline = time.monotonic() + wait
    while not _port_open(port) and time.monotonic() < deadline and process.poll() is None:
        time.sleep(START_POLL)
    return {"started": True, "pid": process.pid, "port": port, "open": _port_open(port)}


def add_commands(commands, list_cli_commands):
    """Register `tools` and `blender-start`. list_cli_commands() gives the commands of `python -m gameart`."""
    summary = "List the 3D tools of this machine, what is running, and every command and skill"
    parser = commands.add_parser("tools", help=summary, description=summary)
    parser.add_argument("--init", action="store_true", help="Write the machine file from the arguments, then list")
    for key, description, _version_arguments in PROGRAMS:
        parser.add_argument(f"--{key.replace('_', '-')}", help=f"{description}; with --init")
    for key, description in DIRECTORIES:
        parser.add_argument(f"--{key.replace('_', '-')}", help=f"{description}; with --init")
    for key, description, kind in SETTINGS:
        parser.add_argument(f"--{key.replace('_', '-')}", type=kind, help=f"{description}; with --init")
    parser.set_defaults(run=lambda args: _run_tools(args, list_cli_commands()))

    summary = "Start Blender with a window and its MCP server"
    start = commands.add_parser("blender-start", help=summary, description=summary)
    start.add_argument("--port", type=int, help="Port of the MCP add-on; default: the machine file's")
    start.add_argument("--wait", type=float, default=60.0, help="Seconds to wait for the port")
    start.add_argument("--snapshots", action="store_true", help="Switch on the add-on's snapshot before each script")
    start.set_defaults(run=_run_start)


def _run_tools(args, cli_commands):
    keys = [key for key, *_rest in (*PROGRAMS, *DIRECTORIES, *SETTINGS)]
    given = {key: getattr(args, key) for key in keys}
    if args.init:
        write_machine(given)
    elif any(value is not None for value in given.values()):
        raise ToolsError("Paths are only written with --init")
    json.dump(inventory(cli_commands), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _run_start(args):
    result = start_blender(args.port, args.wait, args.snapshots)
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if result["open"] else 1
