"""Tests of the detached job runner with children that are plain Python processes."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gameart import jobs

ROOT = Path(__file__).resolve().parent.parent
WAIT_LIMIT = 30  # Seconds a test waits for something that normally takes a fraction of a second.

REPORTING_CHILD = """
import time
from gameart.jobs import report_progress
for step in ("one", "two", "three"):
    report_progress({"one": 1 / 3, "two": 2 / 3, "three": 1.0}[step], step)
    print("finished", step, flush=True)
    time.sleep(0.1)
"""

# Writes the pids of itself and of a grandchild, reports a quarter and then runs "forever".
LONG_CHILD = """
import os, subprocess, sys, time
from pathlib import Path
from gameart.jobs import report_progress
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
Path(sys.argv[1]).write_text(f"{os.getpid()} {grandchild.pid}")
report_progress(0.25, "warming up")
time.sleep(600)
"""


def run_job(*args, jobs_dir, expected_exit=0):
    environment = {key: value for key, value in os.environ.items() if key != jobs.JOBS_DIR_ENV}
    if jobs_dir is not None:
        environment[jobs.JOBS_DIR_ENV] = str(jobs_dir)
    completed = subprocess.run(
        [sys.executable, "-m", "gameart", "job", *map(str, args)],
        cwd=ROOT, env=environment, capture_output=True, text=True,
    )
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
    return json.loads(completed.stdout) if completed.stdout else completed.stderr


def start_python(jobs_dir, code, *arguments, name=None):
    name_arguments = ["--name", name] if name else []
    return run_job("start", *name_arguments, "--", sys.executable, "-c", code, *arguments, jobs_dir=jobs_dir)


def wait_until(condition):
    deadline = time.monotonic() + WAIT_LIMIT
    while not condition():
        assert time.monotonic() < deadline, "condition not met in time"
        time.sleep(0.05)


@pytest.fixture
def jobs_dir(tmp_path):
    directory = tmp_path / "jobs"
    yield directory
    if directory.is_dir():  # Never leave a sleeping child behind, even when a test failed.
        for job in jobs.list_jobs(directory):
            if job["state"] == jobs.RUNNING:
                jobs.cancel(directory, job["id"])


def test_a_job_that_reports_progress_and_exits_zero_succeeds(jobs_dir):
    job = start_python(jobs_dir, REPORTING_CHILD, name="reporting")
    assert job["state"] == "running"
    assert job["name"] == "reporting"

    finished = run_job("wait", job["id"], "--timeout", WAIT_LIMIT, jobs_dir=jobs_dir)

    assert finished["state"] == "succeeded"
    assert finished["exit_code"] == 0
    assert finished["progress"]["fraction"] == 1.0
    assert finished["progress"]["step"] == "three"
    assert finished["log"] == ["finished one", "finished two", "finished three"]
    assert Path(job["directory"], "progress.json").is_file()


def test_the_job_survives_the_process_that_started_it(jobs_dir):
    job = start_python(jobs_dir, "import time; time.sleep(0.5)")

    # run_job returned, so the starter is gone; the job must still be there and finish on its own.
    assert run_job("status", job["id"], jobs_dir=jobs_dir)["state"] == "running"
    assert run_job("wait", job["id"], "--timeout", WAIT_LIMIT, jobs_dir=jobs_dir)["state"] == "succeeded"


def test_a_failing_job_keeps_its_exit_code(jobs_dir):
    job = start_python(jobs_dir, "import sys; print('boom', file=sys.stderr); sys.exit(7)")

    finished = run_job("wait", job["id"], "--timeout", WAIT_LIMIT, jobs_dir=jobs_dir, expected_exit=1)

    assert finished["state"] == "failed"
    assert finished["exit_code"] == 7
    assert finished["log"] == ["boom"]


def test_a_command_that_does_not_exist_fails_the_job(jobs_dir):
    job = run_job("start", "--", "no-such-command-gameart", jobs_dir=jobs_dir)

    finished = run_job("wait", job["id"], "--timeout", WAIT_LIMIT, jobs_dir=jobs_dir, expected_exit=1)

    assert finished["state"] == "failed"
    assert finished["exit_code"] is None
    assert "cannot run the command" in finished["reason"]


def test_status_of_a_running_job_shows_progress(jobs_dir, tmp_path):
    pids_file = tmp_path / "pids.txt"
    job = start_python(jobs_dir, LONG_CHILD, pids_file)

    def reported():
        return run_job("status", job["id"], jobs_dir=jobs_dir)["progress"] is not None

    wait_until(reported)
    running = run_job("status", job["id"], "--log-lines", 5, jobs_dir=jobs_dir)

    assert running["state"] == "running"
    assert running["exit_code"] is None
    assert running["progress"]["fraction"] == 0.25
    assert running["progress"]["step"] == "warming up"
    assert running["progress"]["age_seconds"] >= 0
    assert running["elapsed_seconds"] > 0


def test_cancel_ends_the_whole_process_tree(jobs_dir, tmp_path):
    pids_file = tmp_path / "pids.txt"
    job = start_python(jobs_dir, LONG_CHILD, pids_file)
    wait_until(lambda: pids_file.is_file() and len(pids_file.read_text().split()) == 2)
    child, grandchild = map(int, pids_file.read_text().split())
    assert jobs.pid_alive(child) and jobs.pid_alive(grandchild) and jobs.pid_alive(job["pid"])

    cancelled = run_job("cancel", job["id"], jobs_dir=jobs_dir)

    assert cancelled["state"] == "cancelled"
    wait_until(lambda: not any(jobs.pid_alive(pid) for pid in (job["pid"], child, grandchild)))
    assert run_job("status", job["id"], jobs_dir=jobs_dir)["state"] == "cancelled"
    assert run_job("wait", job["id"], jobs_dir=jobs_dir, expected_exit=1)["state"] == "cancelled"
    run_job("cancel", job["id"], jobs_dir=jobs_dir, expected_exit=2)


def test_wait_gives_up_after_the_timeout(jobs_dir, tmp_path):
    job = start_python(jobs_dir, LONG_CHILD, tmp_path / "pids.txt")

    started = time.monotonic()
    unfinished = run_job("wait", job["id"], "--timeout", 0.5, jobs_dir=jobs_dir, expected_exit=3)

    assert unfinished["state"] == "running"
    assert time.monotonic() - started < WAIT_LIMIT


def test_list_shows_the_newest_job_first(jobs_dir):
    first = start_python(jobs_dir, "pass", name="first")
    second = start_python(jobs_dir, "pass", name="second")

    listed = run_job("list", jobs_dir=jobs_dir)

    assert [job["id"] for job in listed] == [second["id"], first["id"]]
    assert [job["name"] for job in listed] == ["second", "first"]


def test_a_supervisor_that_died_without_a_final_state_is_reported_as_failed(jobs_dir):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    directory = jobs_dir / "orphan"
    directory.mkdir(parents=True)
    (directory / "job.json").write_text(json.dumps({
        "id": "orphan", "name": "orphan", "command": ["x"], "directory": str(directory), "pid": gone.pid,
        "started": "2026-01-01T00:00:00+00:00", "state": "running",
    }))

    document = run_job("status", "orphan", jobs_dir=jobs_dir)

    assert document["state"] == "failed"
    assert document["reason"] == "supervisor died"


def test_a_missing_jobs_directory_is_a_usage_error(tmp_path):
    assert "--jobs-dir" in run_job("list", jobs_dir=None, expected_exit=2)
    assert "--jobs-dir" in run_job("start", "--", sys.executable, jobs_dir=None, expected_exit=2)
    assert "does not exist" in run_job("list", jobs_dir=tmp_path / "nowhere", expected_exit=2)


def test_an_unknown_job_is_a_usage_error(jobs_dir):
    jobs_dir.mkdir()

    assert "No job 'nope'" in run_job("status", "nope", jobs_dir=jobs_dir, expected_exit=2)


def test_report_progress_does_nothing_without_the_variable(tmp_path, monkeypatch):
    monkeypatch.delenv(jobs.PROGRESS_ENV, raising=False)
    monkeypatch.chdir(tmp_path)

    jobs.report_progress(0.5, "ignored")

    assert list(tmp_path.iterdir()) == []


def test_report_progress_replaces_the_file_atomically(tmp_path, monkeypatch):
    progress = tmp_path / "progress.json"
    monkeypatch.setenv(jobs.PROGRESS_ENV, str(progress))
    jobs.report_progress(0.1, "first")
    replaced = []
    real_replace = os.replace

    def spy(source, target):
        replaced.append((Path(source), json.loads(progress.read_text())["step"], json.loads(Path(source).read_text())))
        real_replace(source, target)

    monkeypatch.setattr(os, "replace", spy)
    jobs.report_progress(0.2, "second")

    (source, step_before, step_written), = replaced
    assert source != progress and source.parent == tmp_path
    assert step_before == "first"  # Until the replace the old file is complete and readable.
    assert step_written["step"] == "second"
    assert json.loads(progress.read_text())["fraction"] == 0.2
    assert [path.name for path in tmp_path.iterdir()] == ["progress.json"]
