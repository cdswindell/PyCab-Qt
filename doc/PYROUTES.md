<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# PyRoutes: build and operate routes

PyRoutes opens the Routes roster and Route Builder in a separate window. Use it
when you want to line up a route or change its sequence of turnout settings
without opening PyCab. The route information and controls are shared with
[PyCab](PYCAB.md#routes), through PyTrain and the **Lionel Base 3**.

Start with the [installation guide](INSTALLATION.md). The executable is
`pyroutes-qt`.

## Contents

1. [Start PyRoutes](#start-pyroutes)
2. [Find and align a route](#find-and-align-a-route)
3. [Build a route](#build-a-route)
4. [Edit its elements](#edit-its-elements)
5. [Save, clear, or leave](#save-clear-or-leave)
6. [Make the display fit](#make-the-display-fit)
7. [Troubleshooting](#troubleshooting)
8. [Glossary](#glossary)
9. [Index](#index)

## Start PyRoutes

Activate the installed environment and change to the intended working directory:

```sh
pyroutes-qt -client
```

This discovers a PyTrain Server. Use `-server 192.168.1.20` for a known server or
`-base` if this device connects directly as the server to the **Lionel Base 3**.
See the [installation connection examples](INSTALLATION.md#choose-the-railroad-connection).
For a source installation, use `python cli/pyroutes-qt.py -client` from the
checkout root. No custom `buttons.py` is needed.

The standalone **Routes** title has no PyCab title-menu pull-down indicator.
Use its roster controls and the bottom **Close** button. The emergency halt
control remains separate from the route editor.

## Find and align a route

![Illustrative standalone Routes roster with search, sorting, filters, and Align/Edit actions](images/pyroutes-roster.svg)

*Illustrative mockup using example routes and addresses.*

- Search by route identity, then sort with **TMCC ID / Name / Road #**.
- Choose **All / Aligned / Unset** to limit the list. Empty state filters remain
  available and show **None found** when nothing matches.
- The **RTE** badge shows the route's TMCC ID; its smaller road/route number is
  identity information and can be different.
- Tap **Align**, or double-tap the row body, to request the route.
- The row flashes while its alignment request is pending. It remains green
  when alignment is reported. An unset route is amber; unknown state is neutral.

There is no reverse “unalign” action. An aligned indication describes the
information PyTrain has; verify that the physical railroad is ready before
running a train through a newly configured route.

## Build a route

1. Tap roster **Add…** to begin a new route, or the pencil **Edit** key to change
   one. Existing routes populate the builder with their current elements.
2. Enter **TMCC ID (1–98)**. This is the command address used to request the route.
3. Enter **Route Name** and **Route Number**. The name can contain up to
   **31 characters**; the number is an identity field, not a replacement for its
   TMCC ID. Tap a field on the Pi for its keyboard/keypad.
4. Tap the builder's **Add…** to choose a switch or nested route element.
5. Add the remaining elements. A route can hold **up to 16 elements**.
6. Set the selected turnout positions and arrange the sequence as described below.
7. Review the entire draft, then **Save**.

<a href="screenshots/pyroutes-builder.md"><img src="images/pyroutes-builder-screenshot.png" alt="Route Builder showing three switches and the Roundhouse to Service Track subroute, with editing controls and Save/Cancel"></a>

*This example combines Switch 1 Thru, Switch 2 Out Left, Switch 4 Thru, and the
Roundhouse to Service Track subroute (Route 6). Adding or selecting an element
edits the draft; Align in the roster requests the saved route.*

## Edit its elements

Tap an element to select it. For a switch element, choose **Thru** for the
straight path or **Out** for the diverging path. The diagram helps you recognize
the turnout drawing; it does not change your physical wiring.

- **Move Left / Move Right** changes the selected element's position in the
  sequence.
- **Remove** deletes the selected element from this draft.
- **Clear All** empties the draft's element list.
- Double-tap an Out element, or double-tap/hold **Out**, to flip the diagram's
  left/right turnout depiction.

The builder can include a nested route as an element. Inspect its existing
contents and avoid creating an unintended dependency; follow any validation
message rather than assuming a displayed nested route contains the desired switches.

## Save, clear, or leave

**Save** writes the route draft. It is different from aligning that route.
After saving, return to the roster and request Align when you intend to set it.

**Cancel** leaves the builder. If the draft changed, **Keep Editing** retains it
and **Discard** abandons those unsaved changes. The standalone window close
action has the same unsaved-edit protection.

The footer's guarded **Clear** clears a stored record; it is different from
**Clear All**, which empties the draft's element list. Use the displayed hold
and confirmation behavior deliberately. Neither is a normal Close button.

If another device updates a record while you edit, read the conflict notice and
its Reload/Keep Editing choices. Do not assume an older draft has silently
replaced the newly received information.

Press the standalone window's **Close** button to leave PyRoutes. An unsaved
draft must be kept or discarded before the exit completes.

## Make the display fit

Open **Options** on the roster for the shared **Row Height** choice. **Small**
shows more rows; **Large** enlarges the badge, name, and action keys. The setting
is saved locally and shared with PyCab's rosters/My LCS Modules. Large route
names can wrap; smaller rows use scrolling names when needed.

The program also accepts startup display settings:

```sh
pyroutes-qt -client -row-height large
pyroutes-qt -client -windowed -width 800 -height 480 -scale-by 0.8
pyroutes-qt -help
```

On the Pi, omit width/height for automatic display sizing. `-scale-by` changes
text and controls together; it does not alter the physical display resolution.
For source use, substitute `python cli/pyroutes-qt.py`.

`make_pycab` configures the **PyCab or PyControls** startup launcher, not a
separate PyRoutes launcher. Use the installation guide and commands above for
this standalone utility; the [make_pycab guide](MAKE_PYCAB.md) is relevant if you
also want route access through those programs.

## Troubleshooting

| Situation | Check |
| --- | --- |
| No routes appear | Confirm synchronization and the connection; remove a search or selected filter that hides entries. |
| Align never settles | Check the route's saved contents, the PyTrain connection, and the reported switch state. Do not treat a timeout as success. |
| An ID is rejected | Use the builder's shown **1–98** record range, not a different module's output range or a road number. |
| Save is unavailable | Complete required fields, read validation/conflict messages, and review the draft. |
| Cannot exit the draft | Choose Keep Editing or Discard in the unsaved-change prompt. |

For installation/display/connection errors, see
[installation troubleshooting](INSTALLATION.md#troubleshooting).

## Glossary

- **Client / Server:** the PyTrain device using a shared connection / the device connected to the Lionel Base 3.
- **Aligned:** reported route alignment; not simply that the Align key was touched.
- **Draft:** the unsaved route being edited.
- **Element:** one switch or nested route within the route sequence.
- **LCS:** Lionel's Layout Control System, supplying supported layout modules.
- **Nested route:** another route included as an element.
- **Road/Route number:** a displayed identity number, distinct from the TMCC ID.
- **Thru / Out:** straight/diverging turnout settings.
- **TMCC:** Lionel's TrainMaster Command Control; a route's **TMCC ID** is its command address.

## Index

[Add](#build-a-route) · [Align](#find-and-align-a-route) · [Clear](#save-clear-or-leave) ·
[Drafts](#save-clear-or-leave) · [Elements](#edit-its-elements) · [Filters](#find-and-align-a-route) ·
[Nested routes](#edit-its-elements) · [Route Builder](#build-a-route) ·
[Row size](#make-the-display-fit) · [Save](#save-clear-or-leave) ·
[Thru/Out](#edit-its-elements) · [Troubleshooting](#troubleshooting)
