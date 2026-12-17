<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Qt layout controller

> **Archived user documentation.** Superseded by the [current guide set](../../README.md). This copy preserves historical instructions.

`pycontrols` opens the live layout panels in one Qt application connected to the
existing PyTrain runtime. The same panels support a single 5-inch Raspberry Pi
screen, a resizable Mac window, or multiple independent panes. It can also run from a custom PyTrain buttons file.

## Install and launch

Follow the [installation and launcher guide](INSTALLATION.md). A Python package
in a virtual environment is preferred; a GitHub source checkout is also supported.
Run package commands from your chosen application directory, and source scripts
from the checkout root, so runtime files stay in the expected location.

For a package installation, activate its environment and start a client:

```sh
pycontrols -client
```

For a GitHub installation, activate its environment and use the Python launcher:

```sh
python cli/pycontrols.py -client
```

Both discover a PyTrain server. Use `-server SERVER_IP` to specify its address.
Use `-base [IP]` for direct Base 3/server operation, and `-help` for all options.
The default Mac preview is 800 × 480. Raspberry Pi hardware opens fullscreen
using dimensions detected by Qt; omit `-width` and `-height` there. Optional
overrides can be useful on a Mac:

```sh
pycontrols -server SERVER_IP -windowed -width 1000 -height 650 -first-screen Routes
```

Replace `pycontrols` with `python cli/pycontrols.py` in these examples for a
source installation. To create a manual launcher or Pi desktop autostart, open
`make_pycab` (package) or `python cli/make_pycab.py` (source), choose **PyControls**, select the startup options on **Setup**, and press **Install launcher** as described in the
[setup guide](INSTALLATION.md#configure-a-launcher-with-make_pycab).

PyControls always uses compact rows. With two columns and filter tabs hidden,
it targets six rows (12 entries) on an 800 × 480 display at interface scale 1.0:

```sh
pycontrols -client -hide-tabs -columns 2
```

The badge shows the TMCC ID above a smaller road number, when supplied; the name
is separate. Use `-scale-by` (or **make_pycab → Advanced → Interface scale**) to
adjust startup sizing. **Options → Text Scaling** provides finger-friendly −/+ controls
in 0.1 increments; changes immediately resize rows, text, badges, and controls
across all panes for this session. Set the startup scale in make_pycab for future
launches. PyControls does not accept a row-height override. PyCab retains
its own row-height setting.

The dropdown lists panels alphabetically. Panel keys and display labels are
matched without regard to case. `-first-screen` accepts a panel key or
display label and selects the first pane's initial screen (Track Power by
default). With restricted choices, that screen must belong to the first pane.

A single pane offers all eight panel choices by default. Restrict its choices,
or repeat `-panels` to configure more panes:

```sh
pycontrols -server SERVER_IP -windowed -width 1600 -height 480 \
  -panels 'Track Power,Switches,Routes' \
  -panels 'Motor Control,Accessories,Operating Accessories,Manage PyTrain,Launch Pad'
```

Each pane retains its own selection, filter, and device controls. The panes share
one scope-state notification bridge. They do not instantiate a StateWatcher for
every switch, route, or accessory. `-launch-id` selects the Launch Pad engine
address (39 by default); `-track-id` optionally supplies its track-power accessory.

The pinned **Options** tab opens **Display Filter Tabs**, **Show Unnamed**, **Columns**, and **Text Scaling** above the roster.
Changes preview immediately while roster actions are disabled and dimmed. All Stop
remains usable. **Display Filter Tabs** hides or restores the filter strip. Hiding it
returns the panel to **All**. **Options** moves beside the **Road #** sort button
when the strip is hidden or the panel has no filter tabs.
Use `-hide-tabs` or `-show-tabs` to set the initial state, or select **Display Filter
Tabs** in **make_pycab → Options**. A buttons file can use
`QtControlsGui(show_tabs=False)`. Close Options to return to the roster. Columns starts with
one column and larger road names, and remembers the selected count locally
across restarts and all five roster panels. This preference is shared across
layout panes; it does not resize Motors, accessory operating controls, or Admin.
An optional `-columns 1` through `-columns 4` selects the initial preference;
`QtControlsGui(columns=2)` provides the same behavior in a buttons file. Omit it
to use the saved local choice. The chosen preference is still limited by available
space and can be changed at runtime.

The maximum is calculated from panel width, font measurements, road names up to
31 characters, ID and road-number badges, thumbnails, and padding. Small panels
offer at most two columns; wider panels can offer up to four. Resizing temporarily
reduces the displayed count when necessary and restores the preferred count when
space returns. The Columns selector follows the actual displayed count. Compact rows use one-line names, with more horizontal space available when fewer
columns are selected. Scale adjusts the text and row size together. The
scrollbar and its gutter appear only when the tiles overflow. State feedback
updates tiles in place, retaining the active tile and scroll position. Show
Unnamed appears only on Track Power, Switches, and Accessories. Operating
Accessories always shows the Columns selector. ID badges show the TMCC ID above a smaller, four-digit road number with its #
prefix and leading zeros. The road number is omitted when absent. Names are shown
separately, and badges widen to fit their contents. Tile and badge
colors show the current state; the state remains available to accessibility tools. Launch Pad status messages use a 60-pixel base font
and wrap within a reserved status area.

The roster retains larger touch targets and separated sort and filter rows. Its
`scale_by` default is `1.0`, matching the Qt configuration tool [make_pycab.py](../../cli/make_pycab.py).
Increase control sizing with `-scale-by 1.25` or `QtControlsGui(scale_by=1.25)`.
This setting scales roster, motor/light, Admin, and Launch Pad controls and shared
headings. It also enlarges the accessory Back/title row and ACC keypad content.
The keypad adapts its icons and labels to the available key height and remains in
a fixed layout with its throttle alongside. The setting does not change the
device resolution.

Manage PyTrain shares PyCab's versions, network card, database status, reload
controls, logging/debugging controls, and maintenance actions. The layout name
appears only in the main header. Maintenance Scope uses Local/All buttons, with
Local selected by default. The Reloading status flashes while a sync is in
progress, including reloads started on another node. Reload Database stays
disabled until synchronization completes.
The contents stay fixed when they fit; shorter windows enable scrolling instead
of shrinking the touch targets. Reload Database uses the same one-second hold as
PyCab; maintenance actions retain their three-second holds.

Tabs are about 15% taller, and AMC2 board headings use larger bold text with
additional separation before the controls. The selected AMC2 title is centered
below the panel selector and above the tabs. Show Unnamed appears below sorting
with a larger caption and spacing above and below. Launch and Abort artwork uses
up to 185-pixel squares at scale 1. Lower Launch Pad controls fit in one row and
adapt to the available width, retaining approximately 106-pixel buttons on the
portrait Pi display. The Launch Pad form scales down to fit short windows without
scrolling.

## Panel conventions

The synchronized Base 3 layout name appears above a centered panel selector,
which is capped at 420 pixels wide at the default scale. A
24-pixel gap separates the selector from ALL STOP, which spans both header rows.
The shared navy background has a 10-pixel panel identity border:

| Panel | Border |
| --- | --- |
| Track Power | Purple |
| Switches | Silver |
| Routes | Red |
| Accessories | Amber |
| Motor Control | Light teal |
| Operating Accessories | Ochre |
| Manage PyTrain | Azure |
| Launch Pad | Lavender |

Roster tiles support one to four columns, with narrower panes capped at two and
the available width limiting the count further. They retain visible state labels.
Road names wrap to at most two lines and are truncated with an ellipsis when
necessary. Accessory tiles retain configured accessory and Sensor Track artwork.
LCS board photos are omitted throughout PyControls, including configuration panels;
device names and port labels remain visible.
Road numbers follow road names with at least four digits, such as `#0001` or `#0025`.
Green indicates On, Thru, or Aligned; amber indicates Off, Out, or Unset;
unknown states use a neutral background. The badge uses the same state color.
When Show Unnamed is unchecked, unnamed objects stay hidden even if they have a
generated fallback label. Switch and route names update when new identity
information arrives, without reopening the panel.

- Track Power includes ACC and Train-addressed districts, with All/On/Off
  filters and commands sent in the district's actual scope.
- Switch tiles toggle Thru/Out. Route tiles set their route; they do not invent
  an unalign command. Existing route dependency handling is unchanged.
- Accessories includes only BPC2, ASC2, and Sensor Track modules. The All,
  Track Power/BPC2, Accessory/ASC2, and Sensor/IRDA tabs hide module types absent
  from the layout. Hardware sublabels, tile outlines, and the selected panel use
  PyCab's category colors; tile fills retain their state colors.
- BPC2 and ASC2 relay tile bodies toggle power. ASC2 relay tiles also have a separate
  Hold key at the right edge, marked with the repeat decorator: press sends On;
  release, cancellation, or navigation sends Off. Holding an ASC2 tile body still
  performs a normal toggle on release.
- Sensor Track mode text sits directly beneath its road name beside the badge
  and image, with smaller text and tight spacing. Directional modes use Sound
  Horn and Begin/End labels; the inactive mode displays No Action. Summaries
  wrap to fit their text area. Sensor tiles open their shared controls and Info.
- Motor Control separates Motors and Lights, using vertical sliders and labeled
  green On/red Off icons. Single On/Off preserves the remembered level. Double
  Off turns off and sets zero; double On turns on and sets 100. Tap pairs are
  grouped by the same control within 400 ms, using the existing PyCab gesture code.
  Synchronize appears beside the Motors/Lights tabs and raises the slower running
  motor to the faster speed while retaining its direction. Off motors count as
  zero; matching speeds disable Synchronize.
  An off motor starts at the running motor's speed, even if its saved speed was
  higher. Two off motors leave Synchronize disabled.
  Narrow panes split Lights into Lights 1–2 and Lights 3–4; wider panes show all
  four outputs together. The pinned Options tab offers only the Text Scaling spinner.
  Raising a motor slider above zero sends the speed, channel selection, and On
  commands; the display reconciles the requested state with hardware feedback.
  Tab scrollbars reserve space only when the strip overflows.
- Operating accessories reuse PyCab's control view, configured operation artwork,
  labels, command bindings, and analog ranges. Where the panel is wide enough,
  the main roster illustration sits beside the controls in either orientation;
  narrow panels keep PyCab's image above them when space permits. Operation images,
  such as the milk loader's Eject image, stay on their action buttons. Standard On/Off images are replaced by the shared Qt icons.
  Held outputs are released when leaving their page.
- Administration retains three-second hold guards and the shared network meter.
- Launch Pad preserves its Launch/Abort artwork, beacon images, communications,
  countdown font, and command mappings. On/Off controls use the Qt power icons.
  The launch sequence is submitted from a worker; external pad commands update
  its countdown and operating state. The original static beacon artwork alternates
  while active: siren for 11 seconds, klaxon until toggled, with the original
  four-second klaxon indication during gantry retraction.

Buttons inside scrolling panels allow a 180-millisecond settling interval before
starting a held command. A flick cancels that pending press; a completed short tap
acts immediately on release. Settled holds retain their repeats and paired release
commands, including cancellation or navigation away. Buttons outside scrolling
panels retain their immediate press behavior.

Accessory names and road numbers in PyControls Info pages are read-only, with no
Clear or Save actions. Edit identity information in PyCab. Back sits at the upper
left of the main header, and the accessory title is centered below the selector.

Unsaved relay edits use Discard Changes when changing tabs or panels.
Keep Editing and Escape retain the current view. StateInfo never scrolls. All
fields, configuration, board information, and the footer remain visible in a fixed
layout, with compact spacing and content sizing for short panes. Device
configuration opens the existing LCS Device Manager.

## Launch from buttons.py

```python
from pytrain_ui.qt import QtControlsGui

layout = QtControlsGui(
    first_screen="Routes",
    screen_components=[
        ["Track Power", "Switches", "Routes"],
        ["Motor Control", "Operating Accessories", "Manage PyTrain"],
    ],
    width=1600,
    height=480,
)
```

This registers the existing main-thread startup hook; it does not create another
PyTrain instance. The `first_screen` keyword also works for a single-pane
`QtControlsGui` without `screen_components`. The inherited `selection`, `active_state`, `subscribe`, and
`wait_for_selection_change` APIs expose the focused pane's selected scope and ID.

## Validation

Run the fast checks and the real-window Qt tests separately:

```sh
tox -p
tox -e qt-gui
```

Native regression coverage includes single- and two-pane 800 × 480 layouts,
header spacing, power filters, motor single/double taps, metadata artwork, Info
navigation, and Launch Pad controls. Physical Pi touch, installed Mac display,
and real-device operation should also be exercised before retiring legacy GUIs.

Route tiles flash using PyCab's pending-route feedback while an alignment request
is outstanding. They stay green after authoritative state reports the route aligned;
expiration or a failed request does not manufacture a successful alignment.

Qt display names identify PyCab, PyControls, PyRoutes, or PyLCS. Existing saved
Qt settings remain in the PyTrain namespace. When launched through Python on
macOS, the Dock tooltip may show Python.
