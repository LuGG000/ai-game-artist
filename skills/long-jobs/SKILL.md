---
name: long-jobs
description: Starts a long-running command, such as a headless Blender bake, as a detached job and polls its progress, waits for it or cancels it. Use for any step that may take longer than a minute or two, and never run such a step through the Blender MCP socket, which times out after 180 seconds.
---

# Run long work as a job

The Blender MCP socket gives up after 180 seconds and has no progress or cancel. Anything that can take longer
(bakes, large exports, batch measuring) runs as a separate headless process that this skill starts and polls.
Details are in `docs/jobs.md` of the toolkit.

## Steps

1. Choose a jobs directory inside the game's working area (for example `build/jobs`) and use it for every
   command, either as `--jobs-dir` or as the environment variable `GAMEART_JOBS_DIR`. There is no default.
2. Start the job. Everything after `--` is the command, for a Blender job the full headless call:

   ```
   python -m gameart job start --jobs-dir build/jobs --name bake-crate -- "<blender.exe>" --background --factory-startup --python-exit-code 1 crate.blend --python gameart/blender/run.py -- bake --object SM_Crate_01 ...
   ```

   The JSON it prints holds the job `id`. Keep it; `start` returns at once.
3. Poll with `job status <id> --jobs-dir build/jobs`. Read `state` (`running`, `succeeded`, `failed`,
   `cancelled`), `progress` (`fraction`, `step`, `age_seconds`) and the end of `log`. A progress that has not
   moved for much longer than the earlier steps took suggests a hang.
4. Or block with `job wait <id> --jobs-dir build/jobs --timeout 120`. Exit 0 means succeeded, 1 failed or
   cancelled, 3 means the timeout passed and the job is still running: wait again or poll.
5. When the job is no longer needed, or the arguments were wrong, end it with `job cancel <id>`. That ends the
   whole process tree, including Blender.
6. On `failed`, read `exit_code`, `reason` and `log` (raise `--log-lines`), fix the cause and start a new job.
   `job list` shows earlier jobs, newest first.

## Rules

- Do not start a job again while one with the same output is still `running`; cancel or wait for it first.
- Judge the result by the files and JSON the command wrote, not only by `succeeded`.
- A job that reports progress does it through `gameart.jobs.report_progress(fraction, step)`; a command that
  never calls it simply shows `progress: null`.
