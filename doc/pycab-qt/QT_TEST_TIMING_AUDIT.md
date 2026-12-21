<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Qt test timing audit

December 19, 2026. Validation completed.

**Confirmation investigation: CLOSED on December 20, 2026.** The corrected-source
[100-run confirmation](#corrected-source-confirmation-and-closure) and independent
raw-report and artifact audit passed on source `805b3b8`.

The audit found additional functional tests that waited for displayed values or
sampled a fixed interval before checking asynchronous work. Those tests now
observe the originating submission, scheduled callback, whole worker return,
and owner-thread publication before evaluating the original result assertions.
The changes are confined to tests and their shared helpers.

## Scope and findings

The initial inventory covered 147 files and 1,157 references to clocks, waits,
timers, and event processing. Review included the final generated native
programs: several modules retain historical source strings that their
functional scenarios replace before execution.

The conversions cover 31 Python files:

| Area | Completion sequence |
| --- | --- |
| Info, Cab, LCS, Train Link, working-set, and layout snapshots | Verify the actual refresh scheduled its timer; deliver that timer callback; observe the selected whole submitted call; deliver its queued owner application; check the original snapshot identity and values. |
| Background transactions and record edits | Install the result observer before submission; acknowledge actual queue publication and worker reference release; deliver the scheduled completion pump; verify retirement and the original result. |
| Record clearing | Observe the separate clear worker, wait for its whole call to return, and deliver the actual queued controller completion. |
| Artwork and asset discovery | Observe the originating preparation or file-operation callback and its owner publication; preserve blocked-close, cache, and thread-identity checks. |
| Command delivery and retirement | Acknowledge the selected delivery, FIFO fence, worker queue reentry, or whole retirement thread; preserve ordering, retry, and ownership assertions. |
| Native input, discovery, and navigation | Observe the actual upstream invalidation, current input callback, snapshot publication, and painted target. Artwork holds deliver the active handler's long-press callback. Drag steps observe current layout. |
| Ramp completion | Join the actual selected ramp thread within the original one-second guard, then check the original speed and packet assertions. |
| Continuous feedback | Deliver the already-scheduled feedback and capture callbacks in order; acknowledge each actual read and publication without sampling a host-clock interval. |

A body-finally flag alone cannot acknowledge a submitted call. Snapshot receipts
also require the actual thread to return or the selected Future to finish. A
reusable executor thread need not exit after its Future finishes.

Lifetime tests use a plain-data result observer that does not retain the Qt
owner. Otherwise, an observer could accidentally prevent the very destruction
that the test must verify.

## Assertions and bounds

Original data, geometry, packet ordering, target identity, draft preservation,
close/discard, callback-count, and owner-thread assertions remain in place.
Train Link's generated scenario retains its AST comparison against every
original runtime assertion.

No production delay or test watchdog was increased. Multi-stage receipt waits
share the original aggregate budget. Explicit callbacks require evidence that
the real producer was scheduled or active; they do not synthesize expected
results or force an unscheduled refresh.

Negative controls reject an old or unrelated snapshot, an unfinished outer
executor, missing queue publication, unreleased worker references, a missing
automatic timer schedule, and missing owner-thread application. Genuine worker
errors and cancellation retain their original identity.

## Intentional clock use

A clock reference is not itself a timing-dependent completion oracle. These
uses remain:

- Failure and cleanup watchdogs around actual worker, signal, publication,
  native-window, frame, or object-retirement receipts.
- Injected clocks and explicit animation positions that test policy boundaries,
  such as the double-tap limit, relay expiry, hold/repeat settings, and marquee
  pause duration.
- Explicit `qt_performance` diagnostics that measure real latency, cadence, CPU,
  or animation policy. Their numerical assertions remain unchanged.
- Diagnostic-only sampling after an original assertion has already failed. A
  later recovery cannot replace the original failing measurement.

Historical LCS idle/drag samples also remain behind the explicit
`LCS_IDLE_DIAGNOSTIC` switch. Functional scenarios use current callbacks,
style-state checks, and native layout receipts.

The real Clear button still declares its 3,000 ms delay. Its native tests observe
activation and subsequent worker calls; they do not shorten that production
policy or manufacture an activation signal.

## Validation

- Full ordinary suite: **3,753 passed**, 408 deselected.
- Complete functional native Qt selection: **326 passed, 4 skipped**, 2,494
  deselected. All 330 JUnit records were audited: no failures or errors. The four
  skips require the optional shared voice package; they are outside these timing
  conversions.
- The final release and sustained-ramp programs also passed their two targeted
  native scenarios after their completion sequences changed.
- PyCharm inspected all 31 changed Python files with warnings and weak warnings
  enabled: **zero findings**. The inspected copies match the final files by hash.
- Repository-wide Ruff lint and formatting checks, explicit formatting checks for
  the changed Python files, and the whitespace check passed.

The native sweep ran once for the broad helper regression. Subsequent changes
were inspection fixes and typing clarifications; affected ordinary selections
and the complete ordinary suite passed again. Performance diagnostics retain
separate timing assertions and were not counted as functional native tests.

This audit does not reopen the previously closed Qt crash investigation or
substitute a new soak result for its published validation.


## Follow-up: release-stop ramp admission

Iteration 13 of the December 20 confirmation campaign
[50568706773](https://github.com/cdswindell/PyCab-Qt/actions/runs/50568706773)
failed the release-stop scenario's final `state.speed == 2` assertion. This was
an assertion failure, separate from the four optional voice skips. Neither phase
timed out or needed emergency cleanup.

The test recorded a requested target before the real `RampRegistry.ramp_to`
call returned and appended its ramp object. Observing target 2 therefore did
not establish that the selected ramp was registered. The subsequent
`ramps[-1].join(1)` could join the previous ramp for target 16. A controlled
native reproduction held the real target-2 call before return and held an
intermediate speed step: the old test joined the target-16 ramp while the real
target-2 ramp was still running, then failed at state speed 13.

The correction records each selected call's actual return value before
acknowledging it. The scenario joins that exact returned ramp object, rather
than the most recent object in a shared list. Acceleration and deceleration
also acknowledge the real speed update producer instead of polling the
expected state. The final speed, packet, direction-cancellation, All Stop, and
layout assertions remain in place. The existing three-second delivery bounds,
one-second ramp joins, and 60-second native subprocess limit are unchanged.

The same controlled delayed-admission ordering passes with the correction:
the received object is the target-2 ramp and the final state speed is 2. The
ordinary release-stop and sustained-throttle scenarios both pass. Receipt
selection, exact error/cancellation, and forwarding of unexpected or repeated
calls pass all 30 regression cases; the complete ordinary suite passes all
3,769 tests. The observer forwards extra calls through the original function,
so observing the selected return cannot prevent other activity from occurring
or being detected. The campaign above
continues to test its original immutable source, so this correction does not
replace iteration 13's recorded failure or turn that campaign into a clean
100-run validation.


## Final December 20 confirmation results

The [100-run campaign](https://github.com/cdswindell/PyCab-Qt/actions/runs/50568706773) finished on its original attempt,
without iteration retries. It tested application/test source
`1566074c780f413bb279ccc00c35627ae0f4fb89` using harness
`5ef0d3d274581d73b37bbd75fc62ffa48ab85d8e` and policy `units-and-functional-v3`.
The harness retains skipped cases in every report and in the case cohort;
skips do not make a successful phase fail. Assertion failures, errors,
nonzero exits, timeouts, emergency cleanup, and invalid or incomplete reports
still fail the phase. No assertion or deadline was relaxed.

**94 iteration jobs passed; 6 failed.** All 100 original
JSON/XML/log report sets were independently audited, including failed runs:
**410,400 test records, 6 assertion failures, 0 errors, and
400 skips**. The audit checked exact test identities against the real
full Linux qualification, source and harness revisions, seeds, Python and
frozen dependencies, shared wheel hash, actual commands and deadlines, and
raw XML counts against both logs and JSON. All 102 original artifact ZIPs
were retained and matched GitHub's SHA-256 digests. All 102 jobs, all 100
iteration notifications, and the workflow summary reconcile with the raw
results; no report or iteration is missing.

Failed iterations: **13, 28, 43, 79, 82, 94**. Each failed the release-stop case
`test_deck_workspaces_and_profile_targets_are_independent[release-stop]`.
Iterations 13, 28, and 43 reached the final speed assertion before the
selected ramp finished. Iterations 79, 82, and 94 observed initial motion before
the original ramp had been appended to the test's list. Both symptoms arise
from recording the requested target before acknowledging the real call's
returned ramp, as described above. The optional voice skips were separate
from these failures.

The subsequent fixes `1dda0de` and `19e7e0b` are published on master.
The final correction passed all 3,769 ordinary unit tests, 30 receipt
regression cases, both affected native scenarios on macOS, both targeted
native scenarios on Linux with Qt 6.12.1, and routine CI on Python
3.11–3.14. PyCharm inspections, including weak warnings, found no findings in
the three changed Python files; inspected copies matched the final hashes.
Whole-repository Ruff lint and formatting checks passed.

This campaign's immutable source predates those corrections. Its failed
outcome is preserved and does not establish a clean 100-run result for
`19e7e0b`. The confirmation investigation therefore remains open; closure
requires a successful 100-run campaign of the corrected source and its full
raw-report audit. The earlier published Qt crash investigation's historical
validation is unchanged.


## Corrected-source confirmation and closure

**Status: CLOSED after the corrected-source 100-run confirmation and complete
independent audit on 2026-12-20.**

Campaign [50649669871](https://github.com/cdswindell/PyCab-Qt/actions/runs/50649669871) passed **100/100** independent
iterations on immutable application/test source `805b3b83ee9de878354ef334787f0d6735a04ea9`
and harness `805b3b83ee9de878354ef334787f0d6735a04ea9`. It includes exact-ramp return receipts
(`1dda0de`), forwarding of repeated and unexpected original calls (`19e7e0b`),
and separate skip accounting (`5ef0d3d`).

The release-stop test had recorded a target before the real `ramp_to` call
returned its selected ramp. That let the test join the previous ramp or assert
against an empty ramp list. The correction acknowledges the actual returned
object and joins that exact ramp; motion checks observe the real speed-update
producer. Original speed, packet, target, direction-cancellation, All Stop,
and geometry assertions remain. No assertion or deadline was weakened.

The fresh full Linux qualification
[50647905251](https://github.com/cdswindell/PyCab-Qt/actions/runs/50647905251)
belongs to this exact source. All four Python compatibility jobs passed;
the 3.13 full native run, with no name filter, supplied the exact test cohort
and frozen dependency receipt, including Qt 6.12.1. Each soak iteration used
that receipt, one shared source wheel, a fresh Ubuntu VM, and its assigned
unique hash seed. There were no test reruns or iteration retries.

The independent audit checked all **412,200 raw test records** in
all 100 original JSON/XML/log report sets: **zero failures, zero errors,
600 skips**, no missing cases, no phase timeout, and no emergency
cleanup. Skips remain in case identities and report totals and do not count
as failures. It verified source/harness revisions, runtime and dependency pins,
wheel hash, actual commands, deadlines, outcomes, and test identities against
the real full qualification. All 102 jobs and original artifact ZIP digests,
the workflow summary, and every per-run notification reconcile independently.

The earlier failed campaign 50568706773 retains its original 94/6 result;
its failures were not retried or relabeled. This new corrected-source evidence
satisfies the previously unmet confirmation requirement and closes the
follow-up investigation. Acceptance is bound to this source and environment;
performance diagnostics remain separate.

Original artifacts, qualification logs and receipt, independent raw audit,
`FINAL_100_OUTCOMES_ACCOUNTING.json`, and the aggregate summary are retained in
`/Users/davids/Documents/ChatGPT/PyTrain/qt-corrected-soak-805b3b8-2026-12-20/`.

Later voice-feature commits `a670d46`, `7ca1a77`, and `818aebf` were not included
in this pinned campaign; their validation is separate.


## Final published-master suite confirmation

The final current-suite campaign
[50839035413](https://github.com/cdswindell/PyCab-Qt/actions/runs/50839035413) passed **100/100** independent iterations.
The complete independent raw-report and artifact reconciliation passed on
2026-12-21. The investigation remains **closed** with this
additional acceptance bound to application/test source
`c0754b87054b206918e926af9a62fb9cd15d5f9c` and harness
`972cdb0c74c8eb84e0fee4ac5dfb1cabb0ef4c2e`.

The user selected published master `c0754b8` and explicitly excluded the
uncommitted Deck/voice work present at dispatch, including the in-progress
shoulder-button test change. The committed local branch and remote master
were synchronized when selected. This campaign does not silently include
later commits or working-tree edits.

Fresh full Linux qualification
[50834812073](https://github.com/cdswindell/PyCab-Qt/actions/runs/50834812073)
passed on that exact source, with no native name filter. It supplied the
actual full test identities and Python/dependency receipt, including Qt
6.12.1. Each iteration used one shared source wheel, those frozen dependencies,
a fresh Ubuntu VM, two native pytest workers, and its unique hash seed
12601–12700. Assertions, phase selection, and deadlines were unchanged.

All 100 original JSON/XML/log report sets were independently audited:
**416,800 test records, 0 failures, 0 errors, and
1,200 separately reported skips**. No case or report was missing;
no phase timed out or needed emergency cleanup. The audit checked actual
commands and deadlines, source/harness provenance, runtime and dependency
pins, shared wheel hash, exact case identities, and log/XML/JSON outcomes.
All 102 jobs, all 102 original artifact ZIP digests, the workflow summary,
and all 100 per-run notifications reconciled. There were no test reruns or
iteration retries. Optional skips remained visible and did not count as
failures under `units-and-functional-v3`.

The original failed campaigns and the earlier successful closure remain
separate historical results. Performance diagnostics and later source
revisions remain outside this pinned functional acceptance.

Evidence is retained under
`/Users/davids/Documents/ChatGPT/PyTrain/qt-current-suite-soak-c0754b8-2026-12-21/`,
including the full qualification receipt and logs, original ZIP archives,
`ALL_REPORTS_RAW_AUDIT.json`, `FINAL_100_OUTCOMES_ACCOUNTING.json`, and the
original aggregate summary.
