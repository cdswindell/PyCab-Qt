<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Responsiveness diagnostics

Run `tox -e qt-performance`, or use **Qt responsiveness diagnostics** in GitHub Actions. These measurements run separately from functional tests and release publication. Routine `tox -p`, functional GUI verification, and release checks do not select `qt_performance`.

## Historical composite measurement

The original populated-Deck scenario measured the time between iterations of a Python driver loop. One iteration could include widget lookup, Route input, Bell press/release, nested event processing, screenshot work, and loop bookkeeping. The recorded 259.18 ms and 255.79 ms failures remain useful historical measurements of that composite. They do not establish an uninterrupted GUI freeze of that duration.

The scenario remains as `test_legacy_populated_deck_composite_iteration_diagnostic`. Its original 250 ms reference assertion and workload are retained. Its output explicitly calls the result a legacy composite driver iteration rather than a freeze. A failed legacy diagnostic does not block package or Flatpak publication, and does not prevent the other diagnostics from recording their data.

## Event-driven input response

`test_populated_deck_reports_qualified_input_response_and_independent_heartbeat` records separate stages for the first Route visit, Bell press, and Bell release under continuous state feedback:

| Metric | Definition |
| --- | --- |
| `dispatch_return_ms` | Actual input dispatch until the native Qt test input call returns. Nested Qt work can occur within that call; this is not a freeze measurement. |
| `state_ack_ms` | Input until the requested scope or pressed-state notification is observed. |
| `target_ready_ms` | Input until the requested visual target is visible, complete, and has positive geometry. Route specifically requires the Route row for TMCC ID 12; Bell requires its requested pressed/released visual state. |
| `qualified_frame_ms` | Input until Qt queues a frame whose synchronization generation includes that ready target. The GUI verifies the target again before accepting the receipt. |

Every response starts at entry to its native Qt test input call. Each call explicitly requests `delay=0`; for QWindow mouse input this adjusts synthetic event timestamps, may be clamped by QtTest defaults, and does not remove a wall-clock wait. The native call still processes queued Qt work. See the pinned [Qt 6.12.1 mouse-event implementation](https://raw.githubusercontent.com/qt/qtbase/v6.12.1/src/testlib/qtestmouse.h). This origin is test-call entry, not hardware event arrival or the exact instant Qt delivers the event to the control. All four response metrics use that same origin. Controls and native hit coordinates are prepared before observation, without visiting the Route page. The first Route visit remains cold within that process; the diagnostic does not clear disk compilation or image caches. The driver does not insert a settling sleep, warm the measured Route action, or combine multiple inputs into one response span. Each subsequent input waits for the previous dispatch, state acknowledgment, target readiness, and qualified frame.

An unrelated feedback frame cannot acknowledge a response. The diagnostic copies the ready-target generation at `beforeSynchronizing`; `frameSwapped` carries that generation and its emission timestamp back to the GUI thread. Frames already in flight before the target became ready are ignored. This follows Qt's [scene synchronization contract](https://doc.qt.io/qt-6/qquickwindow.html#beforeSynchronizing).

`frameSwapped` means a frame has been queued for presentation, not that physical display pixels have changed. Readiness is sampled, so this is a conservative qualified-frame confirmation, not a claim about the first physical pixel. These offscreen measurements do not measure a device's display scanout or touch sensor. See Qt's [frame signal definition](https://doc.qt.io/qt-6/qquickwindow.html#frameSwapped).

## Independent heartbeat

A precise Qt timer samples delivery every 16 ms during the observation window. The report includes callback delivery-gap and lateness p50, p95, and maximum values, using nearest-rank percentiles. Lateness is the positive excess over one scheduled interval; a late callback does not accumulate artificial drift into all later samples. This measures callback availability, not a diagnosis of what caused the delay. OS scheduling and application work can both contribute. Qt documents the limits of [timer accuracy and overruns](https://doc.qt.io/qt-6/qtimer.html#accuracy-and-timer-resolution).

The observation window is explicitly 1.5 seconds for this performance workload; it is not a graphics-readiness assumption. Startup and target preparation use exposed/painted geometry outcomes. Screenshot capture and worker retirement happen after heartbeat observation and are reported separately. The watchdog only detects missing outcomes or teardown deadlock.

## Reading the results

The report records Python/Qt versions, platform/backend, collector setting, CPU count, and feedback period so results can be interpreted in their actual runtime context. The event-driven diagnostic reports data without assigning a new response pass/fail budget. The old composite's 250 ms reference is not silently copied to a different metric. A future target should name its metric, workload, platform, and statistical rule explicitly.

The metric definitions have graphics-free tests with injected clocks and explicit render/queue sequences. Native integration verifies the real input, target-state, synchronization, frame, heartbeat, and shutdown paths. This separates functional correctness from performance observations and keeps an unrelated timing sample out of release decisions.
