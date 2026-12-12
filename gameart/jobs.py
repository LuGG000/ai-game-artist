"""Run long commands as detached jobs that an agent starts, polls and cancels.

A bake can take minutes. Through the Blender MCP socket it would time out after 180 seconds and could neither
report progress nor be cancelled, so long work runs as a separate process:

    python -m gameart job start --jobs-dir jobs --name bake -- blender --background ... run.py -- bake ...
    python -m gameart job status <id> --jobs-dir jobs
    python -m gameart job wait <id> --jobs-dir jobs --timeout 600
    python -m gameart job cancel <id> --jobs-dir jobs
    python -m gameart job list --jobs-dir jobs

Every job has a directory <jobs-dir>/<id>/ with

    job.json      id, name, command, pid, start time, state and, when finished, exit code and finish time
    stdout.log    stdout and stderr of the command
    progress.json written by the command through report_progress(); the path is in GAMEART_JOB_PROGRESS

`start` launches a small supervisor (`job supervise`, internal) that detaches from the starter, runs the command
and records its exit code in job.json. `pid` is the pid of the supervisor, the root of the job's process tree;
`cancel` ends that tree. Status only reads files and checks whether the supervisor is alive.

Standard library only, so a command that runs inside Blender's Python can import report_progress.
"""
import argparse
import json
import os
import secrets
import signal
import subprocess
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from gameart import workspace

JOBS_DIR_ENV = "GAMEART_JOBS_DIR"
PROGRESS_ENV = "GAMEART_JOB_PROGRESS"

JOB_FILE = "job.json"
LOG_FILE = "stdout.log"
PROGRESS_FILE = "progress.json"

RUNNING = "running"
SUCCEEDED = "succeeded"
FAILED = "failed"
CANCELLED = "cancelled"

EXIT_FAILED = 1
EXIT_TIMEOUT = 3

DEFAULT_LOG_LINES = 20  # Log lines `status` shows when --log-lines is not given.
POLL_INTERVAL = 0.2  # Seconds between two looks at a job while waiting for it.
SUPERVISOR_START_TIMEOUT = 30.0  # Seconds the supervisor waits for the starter to write job.json.
FILE_RETRIES = 20  # Windows refuses os.replace and open for a moment while another process has the file open.
FILE_RETRY_DELAY = 0.01  # Seconds between those attempts.

# Windows process API values used to ask whether a pid is still running.
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259
ERROR_INVALID_PARAMETER = 87


class JobError(ValueError):
    """The jobs directory, the job or the command cannot be used."""


def report_progress(fraction, step):
    """Tell the job runner how far the command is (0..1) and what it works on. No-op outside a job."""
    path = os.environ.get(PROGRESS_ENV)
    if path:
        _write_json(Path(path), {"fraction": fraction, "step": step, "updated": time.time()})


def _retry(operation):
    for attempt in range(FILE_RETRIES):
        try:
            return operation()
        except PermissionError:
            if attempt == FILE_RETRIES - 1:
                raise
            time.sleep(FILE_RETRY_DELAY)


def _write_json(path, document):
    """Write through a temporary file and replace, so a reader sees the old or the new file, never half of one."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    _retry(lambda: os.replace(temporary, path))


def _read_json(path):
    return json.loads(_retry(lambda: path.read_text(encoding="utf-8")))


def _now():
    return datetime.now(timezone.utc)


def pid_alive(pid):
    if os.name == "nt":
        return _alive_on_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _alive_on_windows(pid):
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ctypes.get_last_error() != ERROR_INVALID_PARAMETER
    try:
        exit_code = wintypes.DWORD()
        return not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) or exit_code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def resolve_jobs_dir(argument, must_exist):
    """--jobs-dir, else GAMEART_JOBS_DIR; there is no default location."""
    value = argument or os.environ.get(JOBS_DIR_ENV)
    if not value:
        raise JobError(f"No jobs directory: pass --jobs-dir or set {JOBS_DIR_ENV}")
    path = Path(workspace.check_output_path(value)).resolve()
    if must_exist and not path.is_dir():
        raise JobError(f"Jobs directory '{path}' does not exist")
    return path


def _job_directory(jobs_dir, job_id):
    directory = jobs_dir / job_id
    if not (directory / JOB_FILE).is_file():
        raise JobError(f"No job '{job_id}' in '{jobs_dir}'")
    return directory


def _load(directory):
    """job.json, with a job whose supervisor vanished without a final state reported as failed."""
    job = _read_json(directory / JOB_FILE)
    if job["state"] == RUNNING and not pid_alive(job["pid"]):
        job = _read_json(directory / JOB_FILE)  # The supervisor may have written its final state meanwhile.
        if job["state"] == RUNNING:
            job.update(state=FAILED, exit_code=None, reason="supervisor died")
    return job


def start(jobs_dir, command, name=None):
    """Start a command as a detached job and return its job document."""
    if not command:
        raise JobError("Give the command to run after --")
    job_id = f"{_now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    directory = jobs_dir / job_id
    directory.mkdir(parents=True)

    package_root = str(Path(__file__).resolve().parent.parent)
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, (package_root, environment.get("PYTHONPATH"))))
    detach = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    supervisor = subprocess.Popen(
        [sys.executable, "-m", "gameart", "job", "supervise", "--job-dir", str(directory), "--", *command],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=environment, **detach,
    )
    job = {
        "id": job_id,
        "name": name or Path(command[0]).stem,
        "command": command,
        "directory": str(directory),
        "pid": supervisor.pid,
        "started": _now().isoformat(),
        "state": RUNNING,
    }
    _write_json(directory / JOB_FILE, job)
    return job


def supervise(directory, command):
    """Run the command of a job, wait for it and record the outcome in job.json."""
    directory = Path(directory)
    job_file = directory / JOB_FILE
    deadline = time.monotonic() + SUPERVISOR_START_TIMEOUT
    while not job_file.is_file():  # The starter writes job.json once it knows this process's pid.
        if time.monotonic() > deadline:
            raise JobError(f"{job_file} was not written")
        time.sleep(FILE_RETRY_DELAY)

    environment = dict(os.environ)
    environment[PROGRESS_ENV] = str(directory / PROGRESS_FILE)
    environment["PYTHONUNBUFFERED"] = "1"  # Python commands then show their output in the log while they run.
    reason = None
    with open(directory / LOG_FILE, "ab") as log:
        try:
            exit_code = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=environment
            ).returncode
        except OSError as error:
            exit_code, reason = None, f"cannot run the command: {error}"

    job = _read_json(job_file)
    job.update(
        state=SUCCEEDED if exit_code == 0 else FAILED, exit_code=exit_code, reason=reason,
        finished=_now().isoformat(),
    )
    _write_json(job_file, job)
    return 0


def status(jobs_dir, job_id, log_lines=DEFAULT_LOG_LINES):
    """State, exit code, elapsed time, progress and the end of the log of one job."""
    directory = _job_directory(jobs_dir, job_id)
    job = _load(directory)
    started = datetime.fromisoformat(job["started"])
    finished = datetime.fromisoformat(job["finished"]) if job.get("finished") else _now()
    document = {
        "exit_code": None, "reason": None, "finished": None, **job,
        "elapsed_seconds": round((finished - started).total_seconds(), 3),
    }

    document["progress"] = None
    if (directory / PROGRESS_FILE).is_file():
        progress = _read_json(directory / PROGRESS_FILE)
        document["progress"] = {
            "fraction": progress["fraction"],
            "step": progress["step"],
            "age_seconds": round(time.time() - progress["updated"], 3),
        }

    log = directory / LOG_FILE
    document["log"] = []
    if log.is_file() and log_lines > 0:
        with open(log, encoding="utf-8", errors="replace") as file:
            document["log"] = [line.rstrip("\r\n") for line in deque(file, maxlen=log_lines)]
    return document


def wait(jobs_dir, job_id, timeout=None, log_lines=DEFAULT_LOG_LINES):
    """Block until the job is finished or the timeout in seconds has passed; return its status."""
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        document = status(jobs_dir, job_id, log_lines)
        if document["state"] != RUNNING or (deadline is not None and time.monotonic() >= deadline):
            return document
        time.sleep(POLL_INTERVAL)


def cancel(jobs_dir, job_id):
    """End the whole process tree of a running job and record it as cancelled."""
    directory = _job_directory(jobs_dir, job_id)
    job = _load(directory)
    if job["state"] != RUNNING:
        raise JobError(f"Job '{job_id}' is already {job['state']}")
    if pid_alive(job["pid"]):
        _kill_tree(job["pid"])
    job.update(state=CANCELLED, exit_code=None, reason="cancelled", finished=_now().isoformat())
    _write_json(directory / JOB_FILE, job)
    return job


def _kill_tree(pid):
    if os.name == "nt":
        killed = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True)
        if killed.returncode != 0 and pid_alive(pid):
            raise JobError(f"taskkill failed: {killed.stdout.strip()} {killed.stderr.strip()}")
    else:
        os.killpg(pid, signal.SIGKILL)  # The supervisor leads its own process group.


def list_jobs(jobs_dir):
    """Every job of the jobs directory, newest first."""
    jobs = [_load(path.parent) for path in jobs_dir.glob(f"*/{JOB_FILE}")]
    return sorted(jobs, key=lambda job: job["started"], reverse=True)


def _wait_exit_code(document):
    if document["state"] == SUCCEEDED:
        return 0
    return EXIT_TIMEOUT if document["state"] == RUNNING else EXIT_FAILED


def _print(document):
    print(json.dumps(document, indent=2))


def _run_start(args):
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    _print(start(resolve_jobs_dir(args.jobs_dir, must_exist=False), command, args.name))
    return 0


def _run_supervise(args):
    return supervise(args.job_dir, args.command[1:] if args.command[:1] == ["--"] else args.command)


def _run_status(args):
    _print(status(resolve_jobs_dir(args.jobs_dir, True), args.id, args.log_lines))
    return 0


def _run_wait(args):
    document = wait(resolve_jobs_dir(args.jobs_dir, True), args.id, args.timeout, args.log_lines)
    _print(document)
    return _wait_exit_code(document)


def _run_cancel(args):
    _print(cancel(resolve_jobs_dir(args.jobs_dir, True), args.id))
    return 0


def _run_list(args):
    _print([
        {key: job.get(key) for key in ("id", "name", "state", "exit_code", "started", "finished")}
        for job in list_jobs(resolve_jobs_dir(args.jobs_dir, True))
    ])
    return 0


def add_command(commands):
    """Register `job` with the subcommands start, status, wait, cancel and list."""
    summary = "Run long commands as detached jobs: start, status, wait, cancel, list"
    parser = commands.add_parser("job", help=summary, description=summary)
    actions = parser.add_subparsers(dest="action", required=True, metavar="{start,status,wait,cancel,list}")

    def add_action(name, run, description, job_id=True):
        action = actions.add_parser(name, help=description)
        action.add_argument("--jobs-dir", help=f"Directory that holds the jobs; default: ${JOBS_DIR_ENV}")
        if job_id:
            action.add_argument("id", help="Job id, as printed by `job start`")
        action.set_defaults(run=run)
        return action

    start_parser = add_action("start", _run_start, "Start a command as a detached job", job_id=False)
    start_parser.add_argument("--name", help="Label of the job; default: the name of the command")
    start_parser.add_argument("command", nargs=argparse.REMAINDER, help="-- <command> [args...]")

    for name, run, description in (
        ("status", _run_status, "State, exit code, progress and the end of the log of a job"),
        ("wait", _run_wait, "Wait until a job is finished; exit 0 succeeded, 1 failed or cancelled, 3 timeout"),
    ):
        action = add_action(name, run, description)
        action.add_argument(
            "--log-lines", type=int, default=DEFAULT_LOG_LINES, help="Log lines to show (default: %(default)s)"
        )
        if name == "wait":
            action.add_argument("--timeout", type=float, help="Give up after this many seconds; default: wait on")

    add_action("cancel", _run_cancel, "End the whole process tree of a running job")
    add_action("list", _run_list, "List the jobs, newest first", job_id=False)

    supervise_parser = actions.add_parser("supervise", description="Internal: run by `job start`, not for direct use")
    supervise_parser.add_argument("--job-dir", required=True)
    supervise_parser.add_argument("command", nargs=argparse.REMAINDER)
    supervise_parser.set_defaults(run=_run_supervise)
