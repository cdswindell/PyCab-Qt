# Qt layout controller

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

For short landscape displays such as an 800 × 480 Pi, use small rows:

```sh
pycontrols -client -row-height small
```

With two columns and filter tabs hidden, Small rows target six rows (12 entries)
on an 800 × 480 display at interface scale 1.0. Names use one line and the ID badge
contains only the TMCC ID. Small rows reduce tile text, badges, and spacing, and use a shorter layout header,
sort controls, and filters so more entries fit on screen. All Stop stays visible.
Use `-row-height large` for the original larger presentation. If omitted, direct
PyControls launches keep the original presentation. In **make_pycab → Options**,
choose **Control row size**; the generated launcher records that choice. Buttons
files can use `QtControlsGui(row_height="small")`. This is independent of the
Advanced interface scale setting.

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

The pinned **Options** tab opens **Show Unnamed** and **Columns** above the roster.
Changes preview immediately while roster actions are disabled and dimmed. All Stop
remains usable. **Show filter tabs** hides or restores the filter strip. When hidden,
**Options** moves beside the **Road #** sort button so settings stay accessible.
Use `-hide-tabs` or `-show-tabs` to set the initial state, or select **Show filter
tabs** in **make_pycab → Options**. A buttons file can use
`QtControlsGui(show_tabs=False)`. Close Options to return to the roster. Columns starts with
one column and larger road names, and remembers the selected count locally
across restarts and all five roster panels. This preference is shared across
layout panes; it does not resize Motors, accessory operating controls, or Admin.
An optional `-columns 1` through `-columns 4` selects the initial preference;
`QtControlsGui(columns=2)` provides the same behavior in a buttons file. Omit it
to use the saved local choice. The chosen preference is still limited by available
space and can be changed at runtime.

The maximum is calculated from panel width, font measurements, road names up to
31 characters plus ` #9999`, ID badges, thumbnails, and padding. Small panels
offer at most two columns; wider panels can offer up to four. Resizing temporarily
reduces the displayed count when necessary and restores the preferred count when
space returns. Fewer columns enlarge road names up to approximately 75% over the
base size, enlarge status text, and provide two-line names in taller tiles. The
scrollbar and its gutter appear only when the tiles overflow. State feedback
updates tiles in place, retaining the active tile and scroll position. Show
Unnamed appears only on Track Power, Switches, and Accessories. Operating
Accessories always shows the Columns selector. ID badges show only the TMCC ID and widen to fit four-digit IDs. Tile and badge
colors show the current state; the state remains available to accessibility tools. Launch Pad status messages use a 60-pixel base font
and wrap within a reserved status area.

The roster retains larger touch targets and separated sort and filter rows. Its
`scale_by` default is `1.0`, matching the Qt configuration tool [make_pycab.py](../cli/make_pycab.py).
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
- Accessories reuse the catalog and ASC2/BPC2 command adapters. Holding an ASC2
  tile activates it until release or cancellation. Device-specific and operating
  accessories open their controls, with ACC and fixed-layout Info pages.
  Sensor Track tiles show the same directional action summary as PyCab, without
  an Unknown power label. Summaries wrap to fit the available tile width.
- Motor Control separates Motors and Lights, using vertical sliders and labeled
  green On/red Off icons. Single On/Off preserves the remembered level. Double
  Off turns off and sets zero; double On turns on and sets 100. Tap pairs are
  grouped by the same control within 400 ms, using the existing PyCab gesture code.
  Synchronize appears below the two motors only and raises the slower running
  motor to the faster speed while retaining its direction. Off motors count as
  zero; matching speeds disable Synchronize.
  An off motor starts at the running motor's speed, even if its saved speed was
  higher. Two off motors leave Synchronize disabled.
  Narrow panes split Lights into Lights 1–2 and Lights 3–4; wider panes show all
  four outputs together. Tab scrollbars reserve space only when the strip overflows.
- Operating accessories use configured button artwork, labels, command bindings,
  and analog ranges. Standard On/Off images are replaced by the shared Qt icons.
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
