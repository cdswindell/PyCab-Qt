<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Observe the active PyCab selection

Custom code in `buttons.py` can poll PyCab's selection, subscribe to changes, or
use both. Importing this object creates neither a GUI nor a PyTrain runtime:

```python
from pytrain_ui import cab_selection
```

## Load your buttons file

For a package installation, start PyCab from your application working directory:

```bash
pycab-qt -buttons_file buttons.py
```

For a GitHub checkout, run from its root:

```bash
python cli/pycab-qt.py -buttons_file buttons.py
```

The normal connection, interface, logging, and startup arguments still apply.
`-buttons-file` is an equivalent spelling. The filename may be absolute or
relative to the working directory. No buttons file is loaded unless requested.

PyCab waits for PyTrain state synchronization, loads the script on PyTrain's
buttons-loader thread, and then starts the GUI on the main thread. The script
must finish its top-level initialization: register callbacks or start a worker
and return. Do not put a polling loop or wait for a GUI selection at the top
level; that would prevent GUI startup. The script has its own namespace, so
callbacks can continue using its imports, constants, and helper functions.

When a buttons file launched by normal `pytrain` already creates `QtCabGui`,
the same shared object works alongside that GUI's existing observation methods.
Do not create another `QtCabGui` or launch another PyCab from a buttons file
passed to an already-running standalone `pycab-qt` command.

## Poll the current selection

```python
selection = cab_selection.current
scope = selection.scope
address = selection.tmcc_id
state = selection.state  # The actual EngineState, TrainState, or other ComponentState.
```

`selection.state` returns the matching live `ComponentState` subclass instance
from PyTrain's state store, or `None` if no target is selected or the record is
missing or deleted. It never creates a record. The same property is available
on snapshots passed to subscription callbacks.

The scope/ID snapshot is immutable, but the state instance is live, not a copy;
its operating values can change as PyTrain receives updates. Accessing `.state`
again resolves the snapshot's own scope/ID, even after the GUI selects something
else. Record arrival, deletion, or operating-state changes do not generate
selection-change notifications. Use the state's normal synchronization when
reading its mutable fields from a worker thread.

The snapshot is immutable and read atomically. Keep the snapshot when using
both fields together. `cab_selection.scope` and `cab_selection.tmcc_id` are
convenience properties, but two separate reads can straddle a selection change.

`scope` is a `pytrain.protocol.constants.CommandScope`, including `ENGINE`,
`TRAIN`, `SWITCH`, `ROUTE`, `ACC`, or `IRDA` (Sensor Track). The ID is an integer, or `None` when that
scope has no selected record. Before the first selection and after GUI shutdown,
both fields are `None`. `revision` increases when the GUI commits a different scope/ID pair.
Merely polling does not increment it or send notifications.

Tapping a Switch, Route, or Accessory row commits that item's scope and ID.
Operating its inline buttons or activating it with a controller also commits the
item. Accessory quick actions do not require opening the operating panel first.
Configured accessories report their primary ID and the command scope declared
by their registry entry; Sensor Tracks report `IRDA`.

The object describes the committed operating target. Searching, sorting,
automatically highlighting a default row, or moving a controller cursor without
activating it does not commit another item. On the Deck, this is the focused pane. Switching focus to a
different target generates a change. Selecting a Train Link car reports that
car as `ENGINE` with its engine ID; returning to the whole train reports `TRAIN`
with the train ID. This follows the existing `QtCabGui` observation behavior.

For code already running on a worker thread, an optional blocking wait avoids
repeated polling:

```python
previous = cab_selection.current
newer = cab_selection.wait_for_selection_change(previous.revision, timeout=1.0)
if newer is not None:
    print(newer.scope, newer.tmcc_id)
```

A change that happens before the wait begins is still detected. The wait returns
`None` on timeout or shutdown. It returns the latest snapshot; rapid changes can
be coalesced. Several workers can wait independently. No Qt objects are accessed
by polling or waiting.

## Subscribe and unsubscribe

A complete `buttons.py` example:

```python
from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection


def update_controls(selection):
    if selection.scope in (CommandScope.ENGINE, CommandScope.TRAIN):
        print(f"Selected {selection.scope.name} {selection.tmcc_id}")


def update_indicator(selection):
    print("Scope:", selection.scope)


stop_controls = cab_selection.subscribe(update_controls)
stop_indicator = cab_selection.subscribe(update_indicator)
```

Each registration is independent, even if the same callback is registered twice.
Each receives future scope/ID changes, including the initial GUI selection when
registered during buttons-file loading. An unchanged pair is not reported again.
Subscribing after startup does not immediately replay the current selection;
read `.current` to inspect it.

When you want to stop one subscription:

```python
stop_controls()
stop_controls()  # Calling it again is harmless.
# update_indicator remains subscribed.
```

Callbacks run synchronously on Qt's GUI thread, in registration order, outside
the polling lock. Keep them short: queue slow GPIO, network, or other work to
your own worker. A callback can poll or unsubscribe itself. Unsubscribing prevents
future notifications; a notification already being dispatched can still finish.
Ordinary callback exceptions are logged and other subscribers still run.

GUI shutdown releases all subscriptions and wakes selection waiters. Restart
loads the buttons file again and establishes fresh subscriptions.

## Select an engine or train from an application

Use the same `cab_selection` object that provides change subscriptions:

```python
from pytrain import CommandScope
from pytrain_ui import cab_selection

pending = cab_selection.request_selection(CommandScope.ENGINE, 39)
# A worker thread may wait for completion; never block the GUI thread.
selected = pending.result(timeout=5)

pending = cab_selection.request_selection("TRAIN", 8)
```

`request_selection(scope, tmcc_id)` accepts ENGINE or TRAIN, as a `CommandScope`
or a case-insensitive string, and an integer ID from 1 through 9999. The returned
`concurrent.futures.Future[CabSelection]` completes after the Qt thread selects
the target and opens its Controls page. The target must already be loaded in the
cab. On Steam Deck, the request applies to the pane focused when Qt processes it.
Other panes keep their selections. The `QtCabGui` buttons-file handle supports the
same method. This is an in-process Python interface; it introduces no MCP
integration or network endpoint.

Existing subscribers receive the committed selection after navigation, with no
intermediate scope/ID pair. Selecting the same target opens Controls without
advancing the revision or issuing another selection notification. An unavailable
target, a host without engine controls (including PyControls layout panes), or
unsaved edits prevents the request and produces a `RuntimeError` in the future.
Save or discard edits through the normal GUI before retrying. Application requests
do not discard drafts or open a discard prompt.

Invalid arguments raise `ValueError` immediately. Requests before GUI readiness
or after shutdown raise `RuntimeError`. Closing the GUI cancels queued requests;
callers may also cancel before execution. A result timeout does not cancel the
request. Callbacks and future completion run on the Qt thread and must return
promptly; never wait on a request from that thread or a selection subscriber.
