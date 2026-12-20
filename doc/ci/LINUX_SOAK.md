<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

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
Ubuntu VM with Python 3.13. At most four iterations per campaign run concurrently. Campaigns with different labels use
independent concurrency groups so a failed historical campaign can drain while its replacement
validates; campaigns sharing a label remain serialized. Each executes units, all
functional GUI tests with two pytest workers and `--dist=loadfile`. Performance diagnostics run separately on the same pinned SHA.
Two native workers per VM leave resources for Qt rendering and background work; the four-VM
campaign concurrency, complete case selection, assertions, and all deadlines remain unchanged.
New reports use `units-and-functional-v3`: the two-worker scheduling remains unchanged, and skipped
cases are counted separately instead of failing an iteration. Earlier policy versions and their
retained reports keep their original meaning.
Every phase gets a fresh pytest process; native phases use the standard offscreen/software settings.
Each VM has a fresh home directory; its XDG configuration/cache/data directories are private to the
iteration. The runner retires each phase's private process group before starting the next phase.

Hash seeds increment across iterations; collection order is unchanged. The source/harness revisions,
Python and package versions, seed, phase command, duration, logs, and JUnit reports are retained.
There are no retries. A failing or timed-out phase does not prevent later phases or other iterations.
Unit and functional GUI phases have 5- and 30-minute limits; each VM has a 55-minute
job limit. Setup failures or interrupted jobs appear as missing/incomplete reports and fail the campaign.

Skipped cases remain in raw JUnit reports, case-identity checks, and aggregate skip totals. They do
not count as assertion failures or fail otherwise successful iterations, including phases whose
reported cases are all skipped. Nonzero exits, assertion failures, errors, timeouts, emergency
cleanup, incomplete or invalid reports, and provenance or case-cohort mismatches still fail the campaign.

The Actions summary counts failures by test case and shows failed phases, skipped-case totals, and missing iterations.
Artifacts `soak-iteration-N` contain raw logs/JUnit/metadata; `soak-summary` contains aggregate JSON
and Markdown, and `soak-inputs` retains the wheel and dependency lock. Artifacts expire after seven
days. Use paginated GitHub API calls when listing all jobs/artifacts in a 100-iteration campaign.

This is a diagnostic campaign on Python 3.13; the existing 3.11–3.14 compatibility matrix remains
separate. A clean combined full Linux verification and a ten-iteration bounded campaign precede the next 100-iteration campaign.
For 100 iterations with four concurrent VMs, allow roughly 3–5 hours, depending on queueing and
native test runtime. Unexpected hangs can make it longer; each iteration remains bounded.

## Historical December 11 pilot readiness

**Infrastructure validated; the midnight diagnostic campaign is ready.** The two-iteration pilot
[48920598272](https://github.com/cdswindell/PyCab-Qt/actions/runs/48920598272) tested source and harness
`9f70a571c6b80e2e5c9f3b4973c871dc17a88edf` using seeds 9001 and 9002. Its overall result is intentionally
red because a real native assertion failed; this does not indicate an infrastructure failure.

Both unit runs passed all 1,967 tests. Seed 9001 passed 194 of 195 functional GUI tests; seed 9002
passed all 195. Both isolated latency tests passed, including the latency phase after the functional
failure. The aggregate retained all 4,326 test executions, one assertion failure, and zero errors,
skips, missing reports, or provenance problems. All phase logs, JUnit reports, iteration metadata,
shared inputs, and aggregate reports were uploaded. Compressed report artifacts totaled about
179 KB, excluding the 836 KB shared wheel/input artifact. Each iteration took about 8 minutes
17 seconds, suggesting about 3.5–4 hours for 100 iterations with four concurrent VMs.

The existing Deck workspace assertion failed for Engine 16 with a vertical gap of -16 pixels.
The target measured 92 by 88 pixels, but its text parent measured 0 by 0; both name and state
labels were at (0, 0). Diagnostics reported 302 frames, an exposed window, a ready scene graph,
and a frame after targets became ready. The same assertion passed in the second iteration.
The failure remains visible for investigation; no assertion was weakened or automatically retried.

The authorized midnight run should resolve `source_ref=master` again, then pin that revision once
for all 100 iterations. It should include later checked-in fixes rather than reusing the pilot's
source revision. The known intermittent assertion is a reason to run diagnostics, and does not
block the campaign now that failure retention and continuation have been verified. The workflow
has no schedule; the one-time midnight dispatch is managed separately.

## Functional policy and separate performance observations

New campaigns run unit tests and the complete native functional GUI selection (`qt_gui and not qt_performance`). A clean campaign means every requested functional iteration passed with complete reports; it does not claim performance diagnostics passed. Each report records the versioned phase policy, pinned source/harness revisions, seed, logs, and JUnit results. Invalid, duplicate, missing, or failed functional reports keep the aggregate failed.

Run **Qt responsiveness diagnostics** (`qt-performance.yml`) separately with `source_ref` set to the same pinned source SHA. Preserve its outcome and artifact alongside the functional campaign. A failed diagnostic remains a failed diagnostic; it does not become a functional failure or silently become passed. The historical composite 250 ms reference remains separate from release and functional soak decisions.

The earlier three-phase campaign and its 72/28 aggregate remain historical evidence under their original policy; these changes do not reinterpret or overwrite those reports.

## Native process liveness and elapsed references

The cold startup-window and extensive Layout scenarios use a 120-second child-process liveness
cap. Their functional checks still require actual main-loop admission, completed checks, native
input, and the original model and geometry outcomes. The former 20- and 35-second wall limits
remain elapsed references: JUnit properties retain `native_elapsed_seconds`,
`native_reference_seconds`, `native_reference_exceeded`, and
`native_liveness_watchdog_seconds`. Reference exceedance is a nongating observation and is also
printed as `NATIVE_REFERENCE_DIAGNOSTIC`. Earlier watchdog failures remain failed historical
results under their original policy; this change claims no application startup-speed improvement.

Startup's separate 15-second main-loop guard starts when its selected executor is actually invoked.
The child-process cap bounds construction. The guard is canceled and retired when the executor
returns, including error or cancellation paths. Constructor event dispatch cannot consume its
interval. Completion sentinels and repeated 15-second stack dumps remain in place, and genuine
hold, double-tap, cadence, and transport requirements keep their own explicit contracts.

## December 17–19 native-test crash investigation

The [native-test crash investigation](QT_CRASH_INVESTIGATION_2026-12-17.md) is closed after the
final corrected-source confirmation passed 100/100 iterations and an independent audit verified
all 407,300 raw cases with zero failures, errors, skips, or missing reports. The report documents
the CPython watchdog fault, call-sequence and owner-thread lifecycle corrections, native-worker
scheduling evidence, unchanged assertions/deadlines, and all retained historical failed campaigns.
