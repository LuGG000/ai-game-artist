# Jobs

Long work, such as a bake in headless Blender, must not run through the Blender MCP socket: it times out after
180 seconds and has neither progress nor cancel. `python -m gameart job` starts a command as a detached
process that the agent polls and can cancel. It is standard library only and works for any command.

```
python -m gameart job start [--jobs-dir DIR] [--name NAME] -- <command> [args...]
python -m gameart job status <id> [--jobs-dir DIR] [--log-lines N]
python -m gameart job wait <id> [--jobs-dir DIR] [--timeout SECONDS] [--log-lines N]
python -m gameart job cancel <id> [--jobs-dir DIR]
python -m gameart job list [--jobs-dir DIR]
```

`--jobs-dir` defaults to the environment variable `GAMEART_JOBS_DIR`. If neither is given, or the directory of
`status`, `wait`, `cancel` or `list` does not exist, the command stops with exit code 2; there is no default
location. `start` creates the directory. Every command prints JSON on stdout.

## What `start` does

It creates `<jobs-dir>/<id>/` (the id is `YYYYMMDD-HHMMSS-<random>`), starts a supervisor process
(`python -m gameart job supervise`, internal) that runs the command, and prints the job document without waiting.
The job survives the end of `job start`: on Windows the supervisor is created with
`CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW` and has no handle of the starter's console or pipes, on POSIX it
leads a new session. The supervisor's own working directory and environment are those of the starter, and
`PYTHONPATH` gets the repository root, so a Python command can `import gameart.jobs`.

The directory holds:

| File | Content |
|---|---|
| `job.json` | `id`, `name`, `command`, `directory`, `pid`, `started`, `state` and, when finished, `exit_code`, `reason`, `finished` |
| `stdout.log` | stdout and stderr of the command; the environment has `PYTHONUNBUFFERED=1`, so Python output shows up while the job runs |
| `progress.json` | `fraction`, `step` and `updated` (Unix time), written by the command |

`pid` is the pid of the supervisor, the root of the job's process tree. The supervisor records the exit code of
the command in `job.json`, so it is known after the starter is gone. A command that cannot be started at all
(for example a misspelled executable) is a `failed` job with `exit_code` null and the error in `reason`.

## Reporting progress

The command finds the path of `progress.json` in the environment variable `GAMEART_JOB_PROGRESS`.

```python
from gameart.jobs import report_progress
report_progress(0.25, "normal")   # fraction 0..1, what the command works on now
```

It writes a temporary file and replaces `progress.json` with it, so a reader never sees a half-written file. Outside
a job (variable not set) it does nothing, so a tool can call it unconditionally. The `bake` command of
`docs/bake.md` calls it before each map.

## States

`status` reads the files and checks whether the supervisor is alive; it never touches the command.

| State | Meaning |
|---|---|
| `running` | The supervisor is alive and has not recorded an outcome |
| `succeeded` | The command exited with 0 |
| `failed` | The command exited with another code, could not be started, or the supervisor died without recording an outcome (`reason`: `supervisor died`) |
| `cancelled` | `job cancel` ended it |

The status document is `job.json` plus `elapsed_seconds` (to the finish time, or to now while running),
`progress` (`fraction`, `step`, `age_seconds` since the last update; null before the first report) and `log`, the
last `--log-lines` lines of `stdout.log` (default 20; 0 for none). A job whose supervisor was killed from outside
is reported as `failed` / `supervisor died` but is not rewritten; the pid of a finished job may be reused by another
process, which only matters for such a job.

## wait

Blocks until the job is finished or `--timeout` seconds have passed (default: no timeout) and prints the status.

| Exit code | Meaning |
|---|---|
| 0 | `succeeded` |
| 1 | `failed` or `cancelled` |
| 2 | usage error: no jobs directory, unknown job |
| 3 | timeout, the job is still `running` |

## cancel

Ends the whole process tree of the supervisor and records `cancelled`: on Windows `taskkill /PID <pid> /T /F`, on
POSIX `SIGKILL` to the process group. A Blender started by the command goes down with it. Cancelling a job that has
finished is a usage error (exit 2).

## list

An array of `id`, `name`, `state`, `exit_code`, `started`, `finished`, newest first.
