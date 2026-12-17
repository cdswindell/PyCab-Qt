<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# PyControls: a control panel for your railroad

PyControls is for seeing the layout and reaching its controls quickly. Use it for
switches, routes, track-power districts, accessories, motors, and the railroad's
PyTrain connection. PyCab is the better choice when your main job is driving a
locomotive; [its guide is here](PYCAB.md).

Start with the [installation guide](INSTALLATION.md), then use
[make_pycab's PyControls setup](MAKE_PYCAB.md#configure-pycontrols) to save your
panel arrangement and startup choices.

## Contents

1. [Start PyControls](#start-pycontrols)
2. [Find your way around](#find-your-way-around)
3. [Make the display fit](#make-the-display-fit)
4. [Track power and power districts](#track-power-and-power-districts)
5. [Switches](#switches)
6. [Routes](#routes)
7. [Accessories](#accessories)
8. [Motor Control](#motor-control)
9. [Operating Accessories](#operating-accessories)
10. [Launch Pad](#launch-pad)
11. [Manage PyTrain and exit](#manage-pytrain-and-exit)
12. [Useful startup options](#useful-startup-options)
13. [Glossary](#glossary)
14. [Index](#index)

## Start PyControls

Use the launcher you installed with [make_pycab](MAKE_PYCAB.md). To start from
Terminal instead, activate your environment, change to the intended working
directory, and run:

```sh
pycontrols -client
```

For a source installation, use `python cli/pycontrols.py -client` from the
checkout root. `-client` finds an existing PyTrain Server. Use `-server
192.168.1.20` for a known server, or `-base` when this device is to connect
directly to the **Lionel Base 3**. See
[connection choices](INSTALLATION.md#choose-the-railroad-connection).

On the Pi, leave width and height unset to use the detected display. A windowed
preview on another computer can use `-windowed -width 800 -height 480`.

## Find your way around

The railroad's name appears above the **screen selector**. Open that selector to
choose a screen available in this panel. A colored border identifies its job:

| Screen | Border | Job |
| --- | --- | --- |
| Track Power | Purple | Switch named power districts on or off |
| Switches | Silver | Select straight or diverging turnout paths |
| Routes | Red | Align a saved route |
| Accessories | Amber | Operate supported Lionel LCS relay and sensor entries |
| Motor Control | Light teal | Set Lionel LCS AMC2 motor speeds and light levels |
| Operating Accessories | Ochre | Open a configured accessory's own controls |
| Manage PyTrain | Azure | Check the connection and perform maintenance |
| Launch Pad | Lavender | Operate the configured launch-pad functions |

The **ALL STOP** key remains at the top. It sends the layout-wide halt command;
it is not the same action as turning a power district off. It remains available
when Options or another overlay dims the roster.

With several panels configured, each side-by-side area has its own selector and
selected equipment. They share the same PyTrain connection. Use
[make_pycab](MAKE_PYCAB.md#configure-pycontrols) to choose up to four panels and
which screens each offers.

![Illustrative 800 by 480 PyControls Track Power screen with two columns and compact rows](images/pycontrols-track-power.svg)

*Illustrative 800 × 480 mockup with filter tabs hidden. Names and addresses are
examples, not a live railroad. Compact rows aim to fit six rows in two columns at
scale 1; the real fit depends on the selected screen, text, and available area.*

Roster screens have **TMCC ID**, **Name**, and **Road #** sort buttons. Sorting
changes the order, not the equipment's address. The large number in a badge is
the TMCC ID. The smaller `#0142` line is its road number, including leading zeros;
it is omitted when absent. There is no separate road-number display switch.

Swipe the roster to reach more tiles. State and identity updates normally keep
your scroll position. A long road name uses the available row space; choose fewer
columns or smaller text when you need more width for it.

## Make the display fit

Open **Options** on the tab strip, or the **Options** button beside **Road #**
when the strip is hidden or has no filter tabs. Options previews its changes
immediately, with the roster dimmed and its operating actions disabled. Press
**Close** to operate the tiles again.

![Illustrative Options panel with filter tabs, unnamed items, columns, and Text Scaling controls](images/pycontrols-options.svg)

| Choice | Effect |
| --- | --- |
| **Display Filter Tabs** | Show or hide the screen's filters. Hiding them returns the current subfilter to **All**. |
| **Show Unnamed** | Include entries without user-supplied identity information; offered where relevant, including Track Power, Switches, and Accessories. |
| **Columns** | Set the preferred number of tile columns. The displayed choice follows the number currently fitting on screen. |
| **Text Scaling** | Use the large **− / +** keys to change the scale in **0.1** steps. Text, badges, rows, and controls resize together. |

PyControls always uses compact rows. There is no Small/Large row option.
Reducing Text Scaling makes the rows shorter so more can fit; increasing it makes
the display easier to read from farther away. The adjustment applies across the
panels for the current session. Save the starting value with **make_pycab →
Advanced → Interface scale** for future launches; its default is **1**.

Column choices are limited by width and content. A narrow panel offers at most
two; wider panels can offer up to four. If you shrink a window, the display can
temporarily use fewer columns, then return to the preferred count when room
returns. Columns is a saved local preference; it does not split motor controls or
Admin into a tile grid.

For an 800 × 480 panel, try one panel, two columns, filter tabs hidden, and scale
1 first. Then adjust Text Scaling and column count while looking at your own
longest names. Physical touch comfort matters as much as the number of visible rows.

## Track power and power districts

A **power district** is a named section of track whose supply you switch
separately. **Track Power** is PyControls' screen for that task. A **Lionel LCS
BPC2 module** is one way to provide the switching hardware. Thus a BPC2 entry, a
track-power control, and a power-district control can refer to the same part of
your railroad, viewed from hardware, screen, and operating perspectives.

The Track Power screen can include both Accessory-addressed and Train-addressed
power controls reported by the layout. A tile sends commands in that entry's
actual address scope.

- Tap a tile to toggle its power.
- Green indicates reported **On**, amber indicates **Off**, and a neutral fill
  means the state is not known.
- **All / On / Off** filters limit the visible list when filter tabs are shown.
- The badge's color follows the same state; the compact badge does not add a
  second On/Off text line.

Powering a district and sending a train a speed command are separate operations.
The panel reports the state PyTrain knows; a still picture of a tile is not a
confirmation that a particular train or physical relay has responded.

## Switches

Tap a switch tile to toggle **Thru / Out**. These are Lionel's straight/diverging
route terms. Green indicates Thru, amber indicates Out, and neutral indicates an
unknown position. Use **All / Thru / Out** to filter the list.

The compact PyControls tile is a direct operating control. PyCab's fuller switch
roster instead provides separate Thru/Out actions and editing; see
[PyCab switches](PYCAB.md#switches).

## Routes

Tap a route tile to request alignment. The tile flashes while alignment is
pending and remains green when the route is reported aligned. A timeout or an
unknown result is not shown as successful alignment. Route tiles set a route;
they do not supply an invented “unalign” command.

Use **All / Aligned / Unset** to filter when available. To create or edit a
route, use [PyRoutes](PYROUTES.md) or PyCab's Route Builder.

## Accessories

This screen contains **only** entries associated with the **Lionel LCS BPC2
module**, **Lionel LCS ASC2 module**, or **Lionel IR Sensor Track**. Operating
accessories and motors have their own screens. Generic TMCC accessories belong
in [PyCab](PYCAB.md#accessories).

The populated hardware filters are **Track Power / BPC2**, **Accessory / ASC2**,
and **Sensor / IRDA**, plus **All**. Types not configured on the layout do not
have tabs. The type sublabels and tile outlines use their category colors, while
tile fills continue to show operating state.

- **Lionel LCS BPC2:** tap a relay-backed tile to toggle its power.
- **Lionel LCS ASC2 relay outputs:** tap the body for the normal toggle.
  The separate **Hold** key at the right, marked with the repeat arrow, sends
  **On when pressed** and **Off when released**. Cancellation or leaving the
  page releases it too. Holding the tile body still performs a normal toggle on
  release; it is not the Hold key. Special uncoupling-track modes open their
  appropriate controls rather than becoming an ordinary latched relay toggle.
- **Lionel IR Sensor Track:** tap to open its Action/Info controls. The smaller
  line directly under its road name summarizes the selected mode. **Sound Horn**,
  **Begin/End**, and **No Action** use the same names as the options. Directional
  summaries distinguish **R → L** from **L → R**.

Info identity fields in PyControls are read-only. Use PyCab for supported name
and number edits, and [PyLCS](PYLCS.md) for module configuration.

## Motor Control

Select the **Lionel LCS AMC2 module** to control. Its title sits above the
**Motors / Lights** tabs. **Synchronize** shares the tab area so the sliders have
more room. **Options** offers Text Scaling only on this screen.

![Illustrative AMC2 motor screen with two vertical sliders, power controls, tabs, and Synchronize](images/pycontrols-motors.svg)

For each motor or lamp channel:

- Drag the slider to a level and release to send it. Raising an off motor above
  zero also requests On; the display reconciles the request with hardware feedback.
- A single **Off** preserves its remembered level. **On** returns to that level.
- Double-tap **Off** to turn off and set zero; double-tap **On** to turn on and
  set 100%. The two taps must be within 400 ms on the same control.
- Green/amber channel backgrounds show On/Off state.

**Synchronize** raises the slower motor to the faster motor's running speed
without changing its direction. An off motor counts as zero even if it remembers
a higher setting. Thus, with one motor running, Synchronize can start the other
at that speed. It is disabled when the running speeds match, including both off.

Wider panels show four light outputs together; narrower panels can split them
into **Lights 1–2** and **Lights 3–4**. Sliders use the available height; changing
the window or text scale can change how much slider travel is visible.

## Operating Accessories

Choose a configured accessory from its illustrated roster. These entries come
from PyTrain's accessory registry and your layout's accessory configuration.
They are not automatically inferred from every accessory address.
To add one, follow [Set up an operating accessory](PYCAB.md#set-up-an-operating-accessory):
run the guided `configure` command from this program's working directory, save
the assignments, then use **Manage PyTrain → Reload Accessories**.

The operating screen reuses PyCab's artwork, operation names, and controls.
The main accessory picture sits beside the controls when there is room; on a
narrow panel it can sit above them. Operation-specific artwork stays on its
action key—for example the milk loader's Eject image. The shared green/red
power icons represent On and Off.

- Tap a latching operation to change it to the action shown.
- A disabled operation may depend on its Power operation first being on.
- A repeat-arrow key follows its defined hold behavior; release or leaving the
  page ends held outputs.
- **ACC**, when offered, opens the address's standard command controls.
- **Info** shows the configured operations and assignments.
- **Back** returns to the roster.

The actual set of operations depends on the accessory, including its variant.
Do not treat one accessory's picture or labels as the wiring instructions for
another. Configuration and wiring still follow that Lionel accessory's own manual.

## Launch Pad

Launch Pad has its custom **Launch / Abort** artwork, countdown, beacon images,
and assigned controls for power, lights, sounds, communications, and gantry
operation. The standard On/Off operations use the shared Qt power icons.

The standalone screen uses **Engine address 39** by default; `-launch-id` changes
it. `-track-id` supplies an additional track-power Accessory address if required.
Set the same values in [make_pycab](MAKE_PYCAB.md#configure-pycontrols).

Configured Launch Pad operating accessories can also appear in the Operating
Accessories roster, each with its own assignments. Use the configured pad that
matches your railroad; a demonstration countdown is not a substitute for checking
the address and accessory's physical setup. The screen follows both local
requests and reported external pad commands.

## Manage PyTrain and exit

Choose **Manage PyTrain** from the screen selector. This screen shows versions,
network information, database status, reload controls, logging, and maintenance.
Short screens scroll instead of shrinking all its keys.

Hold **Reload Database** for one second to request synchronization with the
Lionel Base 3. **Reloading…** flashes while a synchronization is active, including
one requested from another device. Reload remains disabled until it finishes.

For maintenance, choose **Local** or **All** carefully. In Client operation,
Local targets this device's PyTrain instances and All reaches the server and
connected clients. In Server operation, layout-wide maintenance uses All.
Restart, Quit, and other guarded maintenance actions require a **three-second
hold**; the progress bar shows the hold. Use **Quit** to close the program, or
the desktop window close action when windowed. Stop normal train operation
before maintenance that interrupts the connection.

For more detail, see [PyCab maintenance](PYCAB.md#manage-pytrain-and-exit).

## Useful startup options

The [installation guide](INSTALLATION.md) explains environments and connection
addresses. Examples below assume the package environment is active:

```sh
pycontrols -client -hide-tabs -columns 2
pycontrols -client -scale-by 0.8
pycontrols -client -windowed -width 800 -height 480
pycontrols -client -panels switches,routes,power -first-screen switches
pycontrols -help
```

Repeat `-panels` for additional side-by-side panels:

```sh
pycontrols -client -windowed -width 1600 -height 480 \
  -panels switches,routes \
  -panels power,accessories,admin
```

The first screen must belong to the first panel's choices. Keys such as `power`,
`motors`, and `operating` correspond to Track Power, Motor Control, and Operating
Accessories. The full display names are accepted too when quoted as needed.
There is no `-row-height` option for PyControls. Set startup size with
`-scale-by`, or use [make_pycab](MAKE_PYCAB.md).

## Glossary

- **Client / Server:** the PyTrain device using a shared connection / the device connected to the Lionel Base 3.
- **Accessory:** here, an entry controlled through a supported Lionel LCS module or Lionel IR Sensor Track.
- **Column:** one vertical group of roster tiles within a panel.
- **Filter:** a choice that limits the visible list without changing the equipment.
- **LCS:** Lionel's Layout Control System.
- **Panel:** a side-by-side area with its own screen selector.
- **Power district:** a separately controlled section of track power.
- **Road number:** the smaller number beneath the TMCC ID; it is not necessarily the command address.
- **Text Scaling:** the live size adjustment that changes text and row/control dimensions.
- **Thru / Out:** straight/diverging turnout positions.
- **TMCC:** Lionel's TrainMaster Command Control; a **TMCC ID** is the equipment's command address.

## Index

[Accessories](#accessories) · [Columns](#make-the-display-fit) · [Filter tabs](#make-the-display-fit) ·
[Hold](#accessories) · [Launch Pad](#launch-pad) · [Lionel LCS AMC2](#motor-control) ·
[Maintenance](#manage-pytrain-and-exit) · [Motors](#motor-control) ·
[Operating accessories](#operating-accessories) · [Power districts](#track-power-and-power-districts) ·
[Road numbers](#find-your-way-around) · [Routes](#routes) · [Sensor Track](#accessories) ·
[Switches](#switches) · [Synchronize](#motor-control) · [Text size](#make-the-display-fit)
