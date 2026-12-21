<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Qt native-test crash investigation — December 17–19, 2026

**Status: CLOSED — December 19, 2026, after independent reconciliation at 08:39 UTC. Final confirmation: 100/100 passed; 407,300 raw cases; zero failures, errors, skips, or missing reports.**

The investigation identified an asynchronous traceback crash, an accessory test sequence dependency
and CPU scheduling problem, a test-owned Qt object destruction deadlock, and a scope test event-order
dependency. Each correction preserves the original functional assertions and deadlines. The final
acceptance applies to immutable source and harness `36794c779b05fcd504e67614de064e8d03870f57`
and the qualified Linux environment below. Earlier failed campaigns remain failed.

## Root causes and corrections

### Asynchronous diagnostic SIGSEGV

[Diagnostic 50102454688](https://github.com/cdswindell/PyCab-Qt/actions/runs/50102454688),
job `154478710199`, internal attempt 6, captured a spontaneous SIGSEGV during the unchanged
roster-mouse haptic scenario. The faulting thread was CPython's asynchronous faulthandler watchdog:

```text
Py_TYPE → _PyFrame_SafeGetCode → dump_frame → dump_traceback
→ _Py_DumpTracebackThreads → faulthandler_thread → pythread_wrapper
```

The main thread was concurrently retiring Python objects through PySide6's application event-filter
path. The accepted complete native capture attributes this crash to asynchronous diagnostic frame
traversal. Concurrent frame/code retirement is the leading explanation; the exact invalid object's
allocation/free history was not established. This does not attribute every historical SIGSEGV to
the same mechanism or claim that an upstream Qt/CPython defect was patched.

[Fix cba9dbb](https://github.com/cdswindell/PyCab-Qt/commit/cba9dbbb0cf2b23ff7926b212269239922932500)
replaced active native-test `dump_traceback_later` registrations with an owned Python worker calling
synchronous `faulthandler.dump_traceback(all_threads=True)`. It preserves repeating/one-shot
diagnostics, cancellation, worker retirement, fatal-signal reporting, and primary failure identity.
Normalized original test-module ASTs matched after excluding diagnostic registration/wrapping.

The capture had accepted thread unwinds, empty GDB stderr, and no observer/cleanup errors. Runtime
was CPython 3.13.18, PySide6/Qt 6.12.1, PyTrain Core 2.17.12, application `d923392`, Linux x86-64.
Core SHA-256: `0af428ea08995b5a74d9ea4abbd535fd23c836d01af5787805a3e48dbbcd8378`.
The core was analyzed on the runner and removed by owned cleanup; stacks, registers, mappings,
metadata, and hashes remain retained. A deliberate collector-qualification fault was kept separate.

### Accessory snapshot timeout and test sequencing

Confirmation [50176924816](https://github.com/cdswindell/PyCab-Qt/actions/runs/50176924816),
iteration 84, hit the accessory child's unchanged 20-second guard after all four completion markers.
Its retained Python dump showed QML loading; it did not prove the last native blocked location or
the exact historical timeout cause. No SIGSEGV was recorded.

[Fix a7dad37](https://github.com/cdswindell/PyCab-Qt/commit/a7dad37e25e3e157c743a749d81fd48f9b827b4e)
removed nested event-pumping/sleep loops and desired-motor-value polling. The test observes actual
timer scheduling, worker completion, owner publication, and real target frames, then asserts the
original values immediately. It rejects a refresh that never schedules work and covers an already
queued completion. All 26 original explicit native assertions remain, with eight additions.

The repaired sequence still timed out under four native workers. Controlled diagnostic
[50368802549](https://github.com/cdswindell/PyCab-Qt/actions/runs/50368802549) retained all 160
exposures: 157 passed, three timed out. Each failure completed all accessory assertions, called quit,
emitted `aboutToQuit`, and returned from the main executor. QML startup consumed 13.05–13.52 seconds;
assertions finished at 17.32–17.65 seconds. One child returned from `run_deck` at 19.46 seconds before
the process guard expired. This demonstrates total-budget exhaustion in the reproduction.

With the same immutable application, frozen dependencies, scenario, assertions, and four-CPU VMs,
the [two-worker comparison 50370005655](https://github.com/cdswindell/PyCab-Qt/actions/runs/50370005655)
passed 160/160 exposures. Maximum child duration was 12.55 seconds; durations were diagnostic
observations, never functional pass thresholds. [Fix eac47cb](https://github.com/cdswindell/PyCab-Qt/commit/eac47cb42dfa52cf7c55d895abbb63681a0eb11a)
uses two native pytest workers per VM, retaining four concurrent soak VMs and the complete cohort.
Versioned policy `units-and-functional-v2` records that scheduling change. No retries were added.

### Ordinary-unit Qt object destruction deadlock

Iteration 84 of [50344506372](https://github.com/cdswindell/PyCab-Qt/actions/runs/50344506372)
hit the separate 300-second ordinary-unit limit in management-controller construction. Its native
phase subsequently passed all 341 cases. This is distinct from the earlier accessory iteration 84.

Complete original CLI diagnostic [50398952860](https://github.com/cdswindell/PyCab-Qt/actions/runs/50398952860)
reproduced a native lock inversion in shard 3, exposure 19. The GUI thread held the GIL while blocked
in `QBasicMutex::lockInternal` / `QObjectPrivate::connectImpl`. A background
`QtStateChangeBridge._receive` thread was performing cyclic Python collection and destroying a Qt
object graph through `QObject::~QObject`, then waiting for the GIL in
`PySide::SignalManager::retrieveMetaObject` / `Shiboken::GilState` / `take_gil`.
The debugger captured the lock inversion before the unchanged diagnostic guard retired the child.
The historical unit-84 run lacks a native stack, so its exact object/lock identity is not proven
retroactively. Of 96 requested diagnostic exposures, 90 passed, one timed out, and five never started;
332,010 available raw cases passed. The missing failed-child XML is never counted as passed.

[Fix e1e7160](https://github.com/cdswindell/PyCab-Qt/commit/e1e71608e21bdd717f581e4285d6823fbab9c8d4)
explicitly retires all 25 test-owned management controllers on their owner thread. Follow-up
[e7a0b53](https://github.com/cdswindell/PyCab-Qt/commit/e7a0b53e2bef0910c03951c23ca334a0e721f1bf)
records the actual destroyed signal and asserts exactly one destruction on that thread. Original
explicit/mock assertions remain, with six additions. Status delivery now checks the actual scheduled
timer, real worker submission/whole-call return, and queued completion before immediate assertions;
the original one-second worker guard remains. No collection mechanism is disabled.

The matched [corrected-controller diagnostic 50400981339](https://github.com/cdswindell/PyCab-Qt/actions/runs/50400981339)
used the same original application wheel and byte-identical frozen dependencies, injecting only the
corrected controller tests. All 96 full-CLI exposures passed: 354,144 raw cases, zero failures,
errors, skips, or missing reports. Injected test SHA-256:
`b8a91d92b518b5639b2d05ef2193bb4525f7f2ccbf1e8d504764fee98f416c05`.

### Scope pointer event-order dependency

Older two-worker [50375276739](https://github.com/cdswindell/PyCab-Qt/actions/runs/50375276739),
iteration 67, failed the scope-navigation assertion that scope remains unchanged during press.
Its complete report contained 3,689 passed ordinary cases and 341 native cases with exactly one
assertion failure, zero errors/skips, and no timeout or emergency cleanup.

A controlled native reproduction queued the actual scope-hold producer before a Pi touch press.
The original `QTest.touchEvent(...).commit()` pumped queued events before returning, firing the hold
while pressed and changing ENGINE to SWITCH before release. The existing no-pump real-pointer
helper made the same queued producer run after release, see the released key, and preserve every
original navigation/keypad/hold check. This proves the event-loop dependency; the historical failed
report did not record which producer ran, so its exact supplier cannot be identified retroactively.

[Fix 36794c7](https://github.com/cdswindell/PyCab-Qt/commit/36794c779b05fcd504e67614de064e8d03870f57)
uses real mouse/touch delivery with an actual queued-turn receipt requiring no event processing
inside press/release. All 29 original embedded assertions remain, with two event-turn guards added.
Eight ordinary actual-call-site controls reject event-pumping transports for both pointer devices
and both calls. A native regression retains the entire original scope scenario and queues the real
hold producer. Production scope/button code, hold/double-tap thresholds, and the child guard remain
unchanged. The older `265057b` campaign predates this fix and cannot establish final acceptance alone.

## Assertion and deadline preservation

| Contract | Retained value |
| --- | --- |
| Accessory child / step / held barrier / holder retirement | 20 / 3 / 8 / 1 seconds |
| Management whole-worker return | 1 second |
| Scope scenario child | 60 seconds |
| Production scope hold / double tap | 0.45 seconds / 400 milliseconds |
| Ordinary / native phase limits | 300 / 1,800 seconds |
| Native workers / concurrent soak iterations | 2 / 4 |
| Reruns or omitted original test identities | None |

Functional checks use actual call sequences, publication receipts, and immediate original value
assertions. Watchdogs bound stalled tests; elapsed duration is not a functional pass criterion.
All previous 4,034 identities remain in the final 4,073-case cohort. Separate concurrent native-volume
and Mac voice work plus new regression controls account for the additions; no old case was removed.

## Final validation

| Validation | Verified result |
| --- | --- |
| Local ordinary suite on the scope correction | 3,728 passed |
| Actual-call-site sequence controls | 79 selected ordinary controls passed |
| Original scope scenario and queued-hold native regression | Both passed with the original 60-second guard |
| PyCharm warnings and weak warnings on both changed scope test files | Zero findings |
| Whole-repository Ruff check and formatting before the fix check-in | Passed |
| [Clean-source Linux qualification 50421641548](https://github.com/cdswindell/PyCab-Qt/actions/runs/50421641548) | All four Python 3.11–3.14 jobs passed; Python 3.13 included all 345 native functional cases |
| [Final confirmation 50424131933](https://github.com/cdswindell/PyCab-Qt/actions/runs/50424131933) | 100 original iterations passed, seeds 12401–12500, no reruns |
| Per iteration | 3,728 ordinary + 345 native = 4,073 cases |
| Complete raw audit | 100 iteration JSON reports and 200 JUnit XML reports; 407,300 cases; zero failures/errors/skips/missing |
| Workflow reconciliation | All 102 original-attempt jobs succeeded; summary and independent raw audit agree |
| Source and harness | Both `36794c779b05fcd504e67614de064e8d03870f57` |
| Frozen runtime | CPython 3.13.18, Qt/PySide6 6.12.1, PyTrain Core 2.20.1; all 59 dependency pins matched qualification |
| Application wheel | `pycab_qt_nogpio-2.20.0+g36794c779-py3-none-any.whl` |
| Wheel SHA-256 | `ac8070682809877208d3e16c06821520a9fea850f7ee6fd312086de19aabec21` |

The final audit checked every original test identity, source/harness receipt, package/runtime record,
phase argument, timeout, return code, cleanup flag, and raw XML outcome. Every report and log has a
retained hash. No iteration required emergency cleanup or a phase timeout. Iterations 67 and 84 both
passed on the corrected source. The independent closure receipt reconciles the raw reports with
all original GitHub jobs and the aggregate summary, without accepting a rerun in place of a failure.

Closure is bound to the immutable source and qualified environment above. Later voice-feature
commits on master have their own validation; they were not included in this pinned soak.

Performance diagnostics remain separate from the functional soak. The directly modified performance
diagnostic passed locally during the original workaround validation; this report does not claim that
the functional soak covers every performance diagnostic or every future revision/dependency set.

## Retained campaign outcomes

| Campaign | Iterations passed / failed | Available raw cases | Retained outcome |
| --- | --- | --- | --- |
| [50110602647](https://github.com/cdswindell/PyCab-Qt/actions/runs/50110602647), initial watchdog fix | 100 / 0 | 402,600 | Complete, clean audit |
| [50176924816](https://github.com/cdswindell/PyCab-Qt/actions/runs/50176924816), extra confirmation | 99 / 1 | 402,600 | One accessory child timeout, iteration 84; all reports retained |
| [50344506372](https://github.com/cdswindell/PyCab-Qt/actions/runs/50344506372), four native workers | 94 / 6 | 391,251 | Three native child failures; ordinary phase 84 timed out with only its native XML available; checkout failures 61/62 produced no reports |
| [50375276739](https://github.com/cdswindell/PyCab-Qt/actions/runs/50375276739), two native workers | 98 / 2 | 398,970 | Scope assertion 67; checkout failure 7 produced no reports; all 100 outcomes accounted for |
| [50379083388](https://github.com/cdswindell/PyCab-Qt/actions/runs/50379083388), scheduling acceptance | 100 / 0 | 403,000 | Complete, clean audit; predates later lifecycle/scope repairs |
| [50404940664](https://github.com/cdswindell/PyCab-Qt/actions/runs/50404940664), controller correction | 100 / 0 | 403,400 | Complete, clean audit; predates scope repair and was not used alone for closure |
| [50424131933](https://github.com/cdswindell/PyCab-Qt/actions/runs/50424131933), final scope correction | 100 / 0 | 407,300 | Complete, clean audit; final closure evidence |

All available raw cases in these campaigns had zero errors or skips. Their original XML failures
remain failures: one in the extra confirmation, three in the four-worker campaign, and one scope
assertion in the older two-worker campaign. Missing cases are never included as passed.

The original failed attempts and raw reports were retained without reruns or relabeling. Checkout
failures produced no test reports and stay explicitly missing. Partial reports never imply that
unavailable cases passed. Initial shallow diagnostic 50394037186 failed the existing CLI-version
check; corrected full-history prefix diagnostic 50394674032 passed 120 exposures/253,680 cases but
did not reproduce the later complete-CLI hang. Both remain separately identifiable.

Concurrent voice test qualification 50400977346 and targeted check 50401235270 failed a genuine
screenshot-save assertion using macOS-only `/private/tmp`. Portability fix
[265057b](https://github.com/cdswindell/PyCab-Qt/commit/265057b64c2a533a4f924f33866f41a8af72b689)
uses the platform temporary directory and retains the image-save/input/emergency assertions.
Qualification 50401881706 passed afterward. Preparation 50404702795 failed before iterations because
a numeric validation tag confused source-version parsing; that tag was removed and failed setup
retained. Letters-only pinned validation refs avoid that source-version issue.

## Evidence retention

GitHub artifacts expire after seven days. Original logs, reports, hashes, native receipts, matched
environment records, and independent audits are retained under
`/Users/davids/Documents/ChatGPT/PyTrain/` in these separate directories:

- `crash-investigation-2026-12-17/` and `watchdog-fix-validation-2026-12-17/`
- `accessory-timeout-fix-2026-12-18/` and `accessory-scheduling-validation-2026-12-18/`
- `accessory-final-acceptance-2026-12-18/` and `accessory-unit-hang-2026-12-18/`
- `qt-final-confirmation-2026-12-18/` and `scope-order-validation-2026-12-19/`

The final directory's `FINAL_CLOSURE_ACCEPTANCE.json`, `ALL_REPORTS_RAW_AUDIT.json`, full
qualification/environment receipts, and `soak-summary/summary.json` reconcile the complete original
attempts and raw reports. The closure receipt records each report/log hash and final GitHub job ID.
Earlier audits, native captures, missing-report classifications, and failed job logs remain intact.

## Pull requests

At 2026-12-19 08:39:39 UTC, the GitHub open-PR searches returned no open pull requests in either
`cdswindell/PyCab-Qt` or `cdswindell/PyLegacy`. The investigation fixes were published directly to
master; no additional PR merge is required for this investigation.


## December 20 corrected-source follow-up confirmation

The later call-sequence audit's release-stop follow-up is also **closed** after
[50649669871](https://github.com/cdswindell/PyCab-Qt/actions/runs/50649669871) passed
100/100 iterations on source and harness
`805b3b83ee9de878354ef334787f0d6735a04ea9`. Independent reconciliation verified
all 412,200 original raw records: zero failures, zero errors, 600 separately
reported optional voice skips, no missing cases, no phase timeouts, and no
emergency cleanup. All 102 jobs and original artifact digests reconcile.

The [timing-audit closure](../pycab-qt/QT_TEST_TIMING_AUDIT.md#corrected-source-confirmation-and-closure)
documents the real ramp-return acknowledgment correction, fresh full Linux
qualification, unchanged assertions and deadlines, and retained evidence.
Earlier failed campaign 50568706773 remains failed at 94/6. Newer voice-feature
commits are outside this pinned acceptance. This confirmation supplements the
December 19 closure above without rewriting its source-bound historical result.


## December 21 final published-master confirmation

The user-selected published source `c0754b87054b206918e926af9a62fb9cd15d5f9c`
passed the final 100-run campaign
[50839035413](https://github.com/cdswindell/PyCab-Qt/actions/runs/50839035413).
All 100 original JSON/XML/log report sets were independently audited:
**416,800 test records, zero failures, zero errors, and 1,200 separately
reported optional skips**. All 102 jobs, original artifact ZIP digests,
the aggregate summary, and every per-run notification reconcile. No case
or report was missing; no phase timed out or needed emergency cleanup.
There were no test reruns or iteration retries. Assertions and deadlines
were unchanged. The investigation remains **closed**.

The [final timing-audit confirmation](../pycab-qt/QT_TEST_TIMING_AUDIT.md#final-published-master-suite-confirmation)
records the fresh full qualification, exact harness and environment, and
retained evidence. The user explicitly selected `c0754b8` while newer
Deck/voice work was pending; later commits are outside this pinned acceptance.
Earlier failed campaigns retain their original outcomes.
