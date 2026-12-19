<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Qt native-test crash investigation — December 17, 2026

**Status: OPEN. The confirmation accessory timeout has a sequence and native-worker scheduling correction. Fresh acceptance is running; a distinct ordinary-unit hang also requires validation. No failed campaign has been relabeled as passed.**

The first post-fix acceptance soak passed all 100 iterations. The user requested one additional
100-iteration soak before final closure. That campaign completed with one liveness failure; its
original evidence and final audit are recorded below.

## Accessory sequence repair under validation

The follow-up removes the accessory native scenario's nested `processEvents()`/sleep loops and
its waits for desired motor values. Snapshot completion and real target frames now resume short
scenario steps through the selected Qt dispatcher. Motor values are asserted immediately after
native input. The actual loader must have scheduled work before the test delivers its scheduled
callback; a no-op refresh is rejected. A queued owner publication also wakes the observation when
the worker emitted completion before observation began.

All 26 original explicit native assertions remain. The child cap remains 20 seconds; completion
and target guards remain 3 seconds, the held-state barrier remains 8 seconds, and holder retirement
remains 1 second. Real input, close-while-capture-blocked, whole-worker return, publication/discard,
completion sentinels, and shutdown checks remain. No elapsed duration is a functional pass criterion.

The original scenario deterministically fails when nested event pumping is forbidden. The new
scenario passes that control. A separate real-loader regression proves that an already queued
completion cannot lose its owner-delivery acknowledgment. These controls establish the test
sequence defects being removed; the exact historical C-level cause of iteration 84's final blocked
location is not independently proven by its retained Python dumps.

Local validation: 3,689 ordinary tests passed; the full functional native run passed 340 cases,
with the subsequently added no-op-refresh native control also passing in the affected selection.
The new source still requires full Linux qualification and a new independently audited 100-run
soak before final acceptance and closure. Historical failed evidence below remains unchanged.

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

Iteration 84 (seed 12484, job `154739890635`) failed the unchanged 20-second native-child watchdog in
`tests.ui.test_qt_accessory_snapshot::test_native_deck_operating_snapshot_does_not_block_both_panes`.
Its 3,687 unit cases passed; its 339 functional cases contained one failure. The child printed
`ACCESSORY_CHECKS_STARTED`, `ACCESSORY_CAPTURE_ENTERED`, `ACCESSORY_CLOSED_WHILE_CAPTURE_BLOCKED`,
and `ACCESSORY_CHECKS_COMPLETED`, but did not exit before the child deadline. Retained diagnostic
stacks place the main thread in `engine.load(...)` at `pytrain_ui/qt/app.py:496` in the actual
qualified wheel. No SIGSEGV is recorded in this failure report. This does not demonstrate a
recurrence of the original asynchronous native fault; the precise cause of the liveness failure
is still unproven. Original logs and raw JSON/XML were preserved without a rerun or relaxed limits.
The unchanged campaign completed all 100 iterations without reruns. Its summary correctly failed
because of this original test failure.

The investigation remains **open** because the confirmation campaign failed. Both campaigns remain
individually identifiable. Closure applies to the demonstrated diagnostic failure on the qualified
source and environment; later master revisions with newer dependencies have separate validation.

## Final confirmation results

The confirmation completed at approximately 04:03 UTC on December 18, 2026 (11:03 PM Eastern on
December 17). The independent raw audit and downloaded workflow summary agree:

| Property | Audited result |
| --- | --- |
| Iterations | 99 passed; 1 failed (iteration 84); zero missing |
| Raw reports | All 100 iteration JSON reports and 200 JUnit XML reports audited |
| Raw test cases | 402,600; one failure, zero errors or skips |
| Provenance and policy | Source, harness, runtime, packages, all original test identities, and phase limits matched |
| Phase timeout/emergency cleanup | None; the one native-child timeout is retained as a functional test failure |
| Jobs | 102 accounted for: preparation and 99 iterations passed; iteration 84 and the aggregate summary failed |
| Reruns, relaxed assertions, or extended deadlines | None |

Across both post-fix campaigns: **200 iterations; 199 passed, one failed; 805,200 raw cases with one
failure, zero errors/skips, and no missing iteration reports**. The first campaign remains a clean
100/100 result; it does not erase the confirmation failure. Final closure was not performed.

The remaining work is to establish and resolve the accessory scenario's startup/exit liveness
failure while preserving its assertions and deadlines, then obtain passing confirmation evidence.
The existing native watchdog fault attribution remains supported; the new timeout's exact cause
must not be inferred solely from its last Python stack location.

## Sequence repair follow-up: investigation remains open

Commit `a7dad37e25e3e157c743a749d81fd48f9b827b4e` passed the complete Linux
qualification [50342154347](https://github.com/cdswindell/PyCab-Qt/actions/runs/50342154347):
3,689 unit cases and 341 native cases on Python 3.13, with the other supported Python jobs passing.
The subsequent [100-iteration campaign 50344506372](https://github.com/cdswindell/PyCab-Qt/actions/runs/50344506372)
failed at iteration 37, seed 12437, in the same accessory child watchdog. All four accessory completion
markers were captured; earlier periodic dumps show QML loading and a later dump shows the main loop.
Those separately captured streams do not establish the exact time of each marker or the timeout's cause.
The sequence conversion therefore has not resolved the timeout, and closure is blocked.

The manual `Accessory call receipts` diagnostic reuses the original scenario and every original AST
assertion, preserves the 20-second child watchdog, and records call entry/return for QML loading,
the main executor, quit, and application return. It runs against the immutable `a7dad37` application
wheel and the failed campaign's frozen dependencies. Elapsed readings are diagnostic receipts, never
functional pass criteria. Diagnostic exposures are separate from the unchanged acceptance cohort.
The original failed campaign continues to completion and retains its failure; no failed job is rerun.

## Accessory timeout reproduction and scheduling correction

The [four-worker diagnostic 50368802549](https://github.com/cdswindell/PyCab-Qt/actions/runs/50368802549)
retained 160 original accessory exposures: 157 passed and three timed out. All three completed every
accessory assertion, called quit, emitted `aboutToQuit`, and returned from the main executor before
the process watchdog killed the child. QML loading took 13.05–13.52 seconds in those failures;
assertions completed at 17.32–17.65 seconds, leaving little of the unchanged 20-second total bound for
production teardown and interpreter exit. One timeout even recorded `run_deck` returning at 19.46
seconds. This reproduces budget exhaustion without a blocked snapshot assertion or a lost quit call.
These diagnostic receipts explain the reproduced failure mechanism; the old iteration-84 capture
alone did not contain equivalent timestamps and cannot independently prove that attribution.

The [two-worker comparison 50370005655](https://github.com/cdswindell/PyCab-Qt/actions/runs/50370005655)
used the same immutable application wheel, frozen dependencies, hash seed, scenario, and assertions.
All 160 exposures passed, with zero errors/skips; all four VMs reported four available CPUs.
Median child wall time changed from 14.43 to 9.84 seconds; the maximum passing comparison child
was 12.55 seconds. These durations are observations, never functional acceptance thresholds.
All 320 original raw cases and source/harness receipts were audited and retained, including all
three diagnostic failures.

Linux native qualification and soak scheduling now use two pytest workers per VM so concurrent Qt
applications have CPU headroom. The four independent soak VMs, complete test cohort, real windows
and input, snapshot barriers, close-during-capture assertions, and provider teardown remain intact.
The child timeout stays 20 seconds; step guards stay three seconds, the held-state barrier eight
seconds, and holder retirement one second. Unit/native phase caps stay 300/1800 seconds. There are
no retries. Versioned policy `units-and-functional-v2` records the scheduling change rather than
reinterpreting earlier failed reports. Full qualification and a fresh 100-run audit are still required;
**the investigation remains open**.

## Separate ordinary-unit hang in the sequence campaign

Iteration 84 of [campaign 50344506372](https://github.com/cdswindell/PyCab-Qt/actions/runs/50344506372)
(seed 12484) hit the unchanged 300-second unit-phase bound. Its last started case was
`test_quit_respects_node_selection_and_normal_shutdown[True-True]`; the retained Python dump
shows `BackgroundTasks.__init__` at its `destroyed.connect` call during `AdminController`
construction. No unit JUnit file was produced; emergency cleanup and the failed outcome remain
recorded. The subsequent full native phase passed all 341 cases. This is distinct from the earlier
confirmation campaign's accessory child timeout at the same iteration number and seed.

The exact 2,114-case ordinary prefix passed locally under controlled collection pressure, as did
isolated background-task and admin-controller construction probes. Those results do not establish
the original native lock's cause. The manual `Unit connection receipts` diagnostic repeats that
unchanged prefix on the original Linux runtime and frozen application wheel; if a child stalls,
it preserves Python diagnostics and attempts a native debugger stack before its bounded retirement.
It retains the existing 20-minute diagnostic job limit, uses a 60-second diagnostic child guard
(smaller than the original 300-second unit-phase limit), changes no normal assertion or deadline,
and stops each diagnostic shard on its first failed exposure. The investigation remains open.

The first unit-prefix diagnostic [50394037186](https://github.com/cdswindell/PyCab-Qt/actions/runs/50394037186)
completed one 2,114-case exposure on each of four VMs. Each failed the existing CLI-version assertion
because the diagnostic incorrectly used a shallow source checkout, producing a source-version
warning on stderr. No connection hang or child timeout was reproduced. All four original failed
results remain retained. The corrected diagnostic uses the same full-history checkout as the soak,
keeps that assertion, and requests 30 exposures per VM within the unchanged 20-minute job limit.

The corrected full-history prefix diagnostic
[50394674032](https://github.com/cdswindell/PyCab-Qt/actions/runs/50394674032) passed all 120
exposures (253,680 raw cases; zero failures/errors/skips). It did not reproduce the connection
hang. A follow-up diagnostic invokes the complete original ordinary suite through plain
`python -m pytest`, rather than the prefix wrapper, preserving default collection settings and
fresh XDG profiles. It requests 24 exposures per VM within the same 20-minute job limit and
retains the 60-second diagnostic process guard; no normal assertion or deadline changes.


## Deterministic management-test ownership and status delivery

The management tests closed their controllers but left their native Qt object graphs to later
Python collection. They now close and explicitly destroy each test-owned controller on its owner
thread before the next construction, assert native invalidation, and use the existing best-effort
cleanup helper so cancellation identity and cleanup attempts are preserved. This removes a concrete
lifecycle dependency; it does **not** prove the C-level cause of the historical `destroyed.connect`
hang, which has not yet been reproduced with a native blocking stack.

The initial status test no longer polls the desired synchronization value with 100 ten-millisecond
waits. It checks that construction scheduled the real loader timer, emits that timer's actual timeout
signal, observes exactly one real worker submission and whole-call return, delivers the actual queued
completion, then immediately checks the original status, loading, command-availability, and command
assertions. The whole-worker guard remains one second. All ten original explicit assertions and all
original mock call assertions remain, with six additional sequence/ownership assertions. Controller
cleanup covers all 25 controller-owning parameter cases in the file.

Local validation passed all 26 management unit cases, all six real native management cases, and the
complete current workspace ordinary suite (3,718 cases, including separate concurrent feature work).
A clean committed-source Linux qualification and a fresh 100-run audit remain required before closure.
The unchanged-source full ordinary CLI diagnostic is
[50398952860](https://github.com/cdswindell/PyCab-Qt/actions/runs/50398952860); its results are retained
separately from validation of this lifecycle correction.


The complete original CLI diagnostic reproduced a native lock inversion in shard 3, exposure 19
of [run 50398952860](https://github.com/cdswindell/PyCab-Qt/actions/runs/50398952860).
The main thread was blocked in `QBasicMutex::lockInternal` / `QObjectPrivate::connectImpl` while
connecting the management test's exit signal. A background `QtStateChangeBridge._receive` thread
was performing CPython cyclic collection: `gc_collect_main` / `delete_garbage` / `subtype_clear`
entered `QObject::~QObject`, which attempted `PySide::SignalManager::retrieveMetaObject` /
`Shiboken::GilState` / `take_gil`. Thus background collection was deleting a Qt graph while the
GUI thread held the GIL and waited for Qt connection synchronization. The native debugger capture
completed successfully before the unchanged 60-second diagnostic guard retired the hung child.
Its missing JUnit report is retained as missing, never counted as passed.

This establishes the reproduced deadlock mechanism and supports explicit owner-thread retirement
of the management tests' Qt graphs. It is consistent with the original iteration 84's connection
hang; that historical run lacks a native stack, so its exact object and lock identity cannot be
proved retroactively. The corrected tests now also record the actual `destroyed` signal's thread
and assert exactly one destruction on the owner thread for every controller-owning case. No
background collection scheduling, assertion, or normal test deadline is disabled or relaxed.


## Concurrent feature validation

While the owner-thread correction was being qualified, separate feature commit `1bdf478` added
three ordinary cases and one native voice case to `master`. The final cohort therefore retains
all 4,030 original cases and includes these four additional cases. Targeted Linux check
[50401235270](https://github.com/cdswindell/PyCab-Qt/actions/runs/50401235270) exposed a portable-path
bug in that new native test: its real screenshot-save assertion used macOS-only `/private/tmp`.
The test now obtains the platform temporary directory from Python and retains the same actual
image-save assertion, all input and emergency-control checks, and its existing watchdog. This
separate portability failure is preserved and is not evidence of a Qt deadlock or accessory timeout.
A clean-source qualification of the combined final tests is required before the acceptance soak.


## Remaining scope pointer event-order dependency

Older two-worker campaign [50375276739](https://github.com/cdswindell/PyCab-Qt/actions/runs/50375276739)
iteration 67 (seed 12467) failed
`test_deck_workspaces_and_profile_targets_are_independent[scope-navigation]`. All 3,689 ordinary
cases passed; the complete 341-case native report contained one assertion failure, with no phase
timeout, cleanup, error, or skip. The assertion required a scope to remain unchanged during press
and change only after release. The original failed report and job log remain retained as failures.

A controlled native reproduction queued the actual scope hold producer before a Pi-profile touch
press. The original `QTest.touchEvent(...).commit()` processed that queued event before returning:
the key was still pressed, its real hold signal fired, and scope changed from ENGINE to SWITCH
before the release assertion. The same queued producer with existing no-pump `pointer_event`
delivery ran after release, observed the released key, and all original navigation/keypad/hold
assertions passed. This establishes the event-loop dependency; the historical failed report did
not record which queued producer ran, so its exact supplier cannot be identified retroactively.

Scope press/release now use real mouse/touch delivery through the existing helper, with an actual
queued-turn receipt requiring no event-loop processing inside either delivery. All original
assertions remain; both guards are additional. Eight ordinary actual-call-site controls reject
transports that process queued holds, and a native queued-hold regression retains the complete
original scope scenario. The original 60-second child guard and all production hold/double-tap
thresholds remain unchanged. This correction requires clean-source qualification and a fresh
100-run confirmation. The running 265057b campaign predates it and cannot alone close this issue.

## Evidence retention

GitHub artifacts expire after seven days. The complete first campaign's reports, native crash
evidence, qualification receipt, and independent audits were preserved locally under:

```text
/Users/davids/Documents/ChatGPT/PyTrain/crash-investigation-2026-12-17/
/Users/davids/Documents/ChatGPT/PyTrain/watchdog-fix-validation-2026-12-17/
```

The first campaign's `FINAL_RAW_AUDIT.json`, `FINAL_ACCEPTANCE.json`, and `soak-summary/summary.json`
record per-report hashes and reconciled results. The confirmation campaign uses its own
`confirmation-soak/` evidence directory and does not overwrite the first campaign. Its
`ALL_REPORTS_RAW_AUDIT.json`, `FINAL_CONFIRMATION_RESULT.json`, `FAILED_ITERATION_84.json`, original
failed job log, failure detail, and raw iteration artifacts retain the failed outcome and hashes.

## Pull request status

At the start and completion of the confirmation campaign, the GitHub open-PR lists were empty for both
`cdswindell/PyCab-Qt` and `cdswindell/PyLegacy`. The watchdog fix was already committed and pushed
directly to master; no outstanding pull request was required to deliver it.
