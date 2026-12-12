# Overnight Linux Qt diagnostics

`linux-soak.yml` is manual only. It never publishes packages, creates tags, or changes routine CI.
Dispatch it once with a unique campaign label:

```bash
gh workflow run linux-soak.yml -R cdswindell/PyCab-Qt --ref master \
  -f source_ref=master -f iterations=100 -f seed_start=1 \
  -f campaign=2026-12-12-midnight-EST
```

The prepare job resolves the source and diagnostic harness to immutable commits, builds one no-GPIO
wheel, and freezes its installed dependencies. Each iteration installs those same inputs on a fresh
Ubuntu VM with Python 3.13. At most four iterations run concurrently. Each executes units, all
functional GUI tests with four pytest workers and `--dist=loadfile`, then latency with no workers.
Every phase gets a fresh pytest process; native phases use the standard offscreen/software settings.
Each VM has a fresh home directory; its XDG configuration/cache/data directories are private to the
iteration. The runner retires each phase's private process group before starting the next phase.

Hash seeds increment across iterations; collection order is unchanged. The source/harness revisions,
Python and package versions, seed, phase command, duration, logs, and JUnit reports are retained.
There are no retries. A failing or timed-out phase does not prevent later phases or other iterations.
Unit, functional GUI, and latency phases have 5-, 30-, and 5-minute limits; each VM has a 55-minute
job limit. Setup failures or interrupted jobs appear as missing/incomplete reports and fail the campaign.

The Actions summary counts failures by test case and shows failed phases and missing iterations.
Artifacts `soak-iteration-N` contain raw logs/JUnit/metadata; `soak-summary` contains aggregate JSON
and Markdown, and `soak-inputs` retains the wheel and dependency lock. Artifacts expire after seven
days. Use paginated GitHub API calls when listing all jobs/artifacts in a 100-iteration campaign.

This is a diagnostic campaign on Python 3.13; the existing 3.11–3.14 compatibility matrix remains
separate. A two-iteration pilot can validate infrastructure before scheduling the full campaign.
For 100 iterations with four concurrent VMs, allow roughly 3–5 hours, depending on queueing and
native test runtime. Unexpected hangs can make it longer; each iteration remains bounded.
