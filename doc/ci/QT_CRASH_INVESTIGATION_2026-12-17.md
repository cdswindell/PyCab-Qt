<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Qt native-test crash investigation — December 17, 2026

**Status: confirmation soak in progress; investigation remains open pending its complete raw-report audit.**

The first post-fix acceptance soak passed all 100 iterations. The user requested one additional
100-iteration soak before final closure. Its acceptance conditions are recorded below.

## Root cause and evidence

A spontaneous SIGSEGV during the unchanged roster-mouse haptic scenario was captured in
[diagnostic run 50102454688](https://github.com/cdswindell/PyCab-Qt/actions/runs/50102454688),
job `154478710199`, attempt 6 of that job's internal scenario loop. The failing case was
`test_roster_feedback_and_route_editor_button_availability[roster-mouse]`.

The faulting thread was CPython's asynchronous `faulthandler` watchdog, rather than Qt's GUI
thread. The accepted native stack was:

```text
Py_TYPE
_PyFrame_SafeGetCode
dump_frame
dump_traceback
_Py_DumpTracebackThreads
faulthandler_thread
pythread_wrapper
```

The main thread was concurrently executing `_Py_Dealloc` / `Py_DECREF` through PySide6's
application event-filter path. This attributes the captured crash to asynchronous diagnostic
frame traversal. Concurrent frame/code-object retirement is the leading explanation; the exact
invalid object's allocation/free history was not established. This evidence does not attribute
every historical SIGSEGV to the same mechanism.

The capture was complete, with all thread unwinds accepted, empty GDB stderr, and no observer
or cleanup errors. Runtime: Linux x86-64, CPython 3.13.18, PySide6/Qt 6.12.1, PyTrain Core
2.17.12, original application `d923392`. The complete core's SHA-256 was
`0af428ea08995b5a74d9ea4abbd535fd23c836d01af5787805a3e48dbbcd8378`.
The raw core was analyzed on the runner and removed by its owned cleanup; bounded stacks,
registers, mappings, metadata, hashes, and JUnit evidence were retained. A separate deliberate
first-paint SIGSEGV qualified the collector; it was not the spontaneous fault used for attribution.

## Fix

[Commit cba9dbbb0cf2b23ff7926b212269239922932500](https://github.com/cdswindell/PyCab-Qt/commit/cba9dbbb0cf2b23ff7926b212269239922932500)
replaced active native-test `dump_traceback_later` registrations with an owned Python diagnostic
worker in `tests/ui/periodic_tracebacks.py`. The worker calls synchronous
`faulthandler.dump_traceback(all_threads=True)` through Python's synchronized entry point.

The helper preserves one-shot/repeating intervals and all-thread diagnostics, cancels its wait
on scenario exit, and joins its worker. Diagnostic failures preserve primary test failures and
genuine cancellation precedence. The shared native runner supports this helper, and the affected
functional and performance scenarios use it.

No production code changed. Original functional assertions, scenario behavior, native-child
watchdogs, fatal-signal reporting, and 300/1,800-second unit/functional phase limits were retained.
Normalized original test-module ASTs matched after excluding only diagnostic registration and
wrapping changes. This is a validated workaround for the captured diagnostic failure, not a claim
that Qt itself or CPython upstream was patched.

## Completed validation

| Validation | Result |
| --- | --- |
| Local ordinary tests | 3,687 passed |
| Local functional native Qt tests | 339 passed |
| Directly modified LCS performance diagnostic | Passed |
| Synchronized diagnostic controls | 13 passed, included in the ordinary suite |
| PyCharm inspections on all 15 changed/new test files | Zero findings, including warnings and weak warnings |
| Whole-repository Ruff and formatting | Passed |
| Assertion and timeout preservation review | Passed |
| Full Linux qualification, Python 3.11–3.14 | All four jobs passed; Python 3.13 included all 339 native functional cases |

The [full Linux qualification](https://github.com/cdswindell/PyCab-Qt/actions/runs/50107339455)
was bound to `cba9dbb`. The successful Python 3.13 job supplied the actual 58-pin tested-environment
receipt used for both acceptance soaks: CPython 3.13.18, PySide6 6.12.1, and PyTrain Core 2.17.14.
All 4,026 test identities matched the locally validated cohort.

## First post-fix 100-run soak

[Run 50110602647](https://github.com/cdswindell/PyCab-Qt/actions/runs/50110602647) completed successfully
on December 17 at approximately 22:26 UTC (5:26 PM Eastern), without reruns.

| Property | Audited result |
| --- | --- |
| Source | `cba9dbbb0cf2b23ff7926b212269239922932500` |
| Harness | `b3515ea5fc41e88c092601df72d52567798e2a16` |
| Hash seeds | 12301–12400 |
| Iterations | 100 passed; zero failed or missing |
| Raw reports | 100 iteration JSON reports and 200 JUnit XML reports independently audited |
| Raw test cases | 402,600; zero failures, errors, or skips |
| Per iteration | 3,687 ordinary and 339 functional native cases |
| Provenance and policy | Source, harness, runtime, packages, test identities, and phase limits matched |
| Timeout/emergency cleanup | None reported |
| Workflow reconciliation | All 102 paginated jobs succeeded; aggregate summary matched the raw audit |

Performance diagnostics are a separate workflow and are not included in the functional soak total.
The directly modified performance scenario passed locally; this functional acceptance does not
declare all performance diagnostics passed.

## Confirmation soak and closure criteria

[Run 50176924816](https://github.com/cdswindell/PyCab-Qt/actions/runs/50176924816) is the single authorized
confirmation campaign, with source `cba9dbbb0cf2b23ff7926b212269239922932500`, reviewed harness
`7ca86e154e5a81af3082dcd2dd09faa02cd471db`, and new seeds 12401–12500. The harness's executable
content is identical to the first campaign; only initial copyright comments changed in its four
critical files. The original successful qualification and frozen dependency receipt are reused.

Closure requires all 100 unique iterations and 402,600 raw cases to pass, with zero missing reports,
failures, errors, skips, provenance/cohort mismatches, changed limits, or emergency cleanup. Every
paginated job and the workflow summary must agree with the independent JSON/XML audit. Any failed
iteration must be reported and its original evidence retained without hiding it behind a rerun.

The investigation will be marked **closed** only after these conditions pass. Both campaigns remain
individually identifiable. Closure applies to the demonstrated diagnostic failure on the qualified
source and environment; later master revisions with newer dependencies have separate validation.

## Evidence retention

GitHub artifacts expire after seven days. The complete first campaign's reports, native crash
evidence, qualification receipt, and independent audits were preserved locally under:

```text
/Users/davids/Documents/ChatGPT/PyTrain/crash-investigation-2026-12-17/
/Users/davids/Documents/ChatGPT/PyTrain/watchdog-fix-validation-2026-12-17/
```

The first campaign's `FINAL_RAW_AUDIT.json`, `FINAL_ACCEPTANCE.json`, and `soak-summary/summary.json`
record per-report hashes and reconciled results. The confirmation campaign uses its own
`confirmation-soak/` evidence directory and does not overwrite the first campaign.

## Pull request status

At the start of the confirmation campaign, the GitHub open-PR lists were empty for both
`cdswindell/PyCab-Qt` and `cdswindell/PyLegacy`. The watchdog fix was already committed and pushed
directly to master; no outstanding pull request was required to deliver it.
