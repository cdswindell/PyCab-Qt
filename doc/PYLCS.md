<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# PyLCS: find and configure Lionel LCS modules

PyLCS opens the module inventory and setup screens in their own window. Use it
to review the **Lionel LCS modules** reported on your railroad, choose a supported
module's mode and starting address, and send its configuration sequence.
It does not require PyCab to be open.

Install the program using the [installation guide](INSTALLATION.md). If you also
operate PyCab or PyControls, their launcher setup is covered separately in
[make_pycab](MAKE_PYCAB.md). PyLCS itself starts with `pylcs-qt`.

## Contents

1. [Start PyLCS](#start-pylcs)
2. [What the module names mean](#what-the-module-names-mean)
3. [Inspect My Modules](#inspect-my-modules)
4. [Plan the change](#plan-the-change)
5. [Configure a module](#configure-a-module)
6. [Address ranges and overlaps](#address-ranges-and-overlaps)
7. [Module-specific operating notes](#module-specific-operating-notes)
8. [Leave or discard a draft](#leave-or-discard-a-draft)
9. [When something is missing](#when-something-is-missing)
10. [Display and startup options](#display-and-startup-options)
11. [Glossary](#glossary)
12. [Index](#index)

## Start PyLCS

Activate the installed environment and change to your chosen working directory,
then run:

```sh
pylcs-qt -client
```

This discovers an existing PyTrain Server. Use `-server 192.168.1.20` for a known
server or `-base` when this device is the server connected directly to the
**Lionel Base 3**. Source users run `python cli/pylcs-qt.py -client` from the
checkout root. See the [connection examples](INSTALLATION.md#choose-the-railroad-connection).

PyLCS uses the same synchronized PyTrain information and connection lifecycle as
the other Qt programs. A custom `buttons.py` file is not needed. The standalone
heading is a heading, not PyCab's pull-down title menu.

## What the module names mean

The chooser currently supports these types:

| Screen label | Lionel hardware and its job |
| --- | --- |
| **AMC2** | **Lionel LCS AMC2 Accessory Motor Controller**: accessory motors and supported incandescent-lamp outputs |
| **ASC2** | **Lionel LCS ASC2 Accessory Switch Controller**: turnouts, relay accessories, or uncoupling tracks according to its mode |
| **BPC2** | **Lionel LCS BPC2 Block Power Controller**: separately switched track-power blocks |
| **IR Sensor Track** | **Lionel LCS SensorTrack**: reports compatible passing locomotives and provides configured actions |
| **STM2** | **Lionel LCS STM2 Switch Throw Monitor**: reports connected turnout positions |

These are different jobs; changing the mode is more than changing a screen label.
Lionel's [LCS product overview](https://control.lionel.com/lcs/products/) explains
the hardware. The **Lionel LCS SER2 module** is selected as an additional serial
connection at program startup; it is not one of the configuration-wizard types
listed above.

## Inspect My Modules

Choose **My Modules** to list modules that have reported themselves. The list
shows the module type, TMCC/base ID, address scope, and available mode or action
information. It is received inventory, not a complete wiring diagram.

![Illustrative My LCS Modules screen with sorting and row-height selection](images/pylcs-modules.svg)

*Illustrative mockup with demonstration modules. This is not a scan of your layout.*

- Sort with **TMCC ID**, **Module Type**, or **Scope**.
- Change **Row Height** beside **My LCS Modules** to choose Small or Large.
  This is the shared saved roster-size preference used by PyCab.
- Select a module to open its known configuration rather than starting with an
  unrelated module type and guessed values.

When opened from a PyCab accessory/switch entry, the manager can identify the
owning module and port. The displayed context explains that the resulting
configuration applies to the **whole module**. If more than one module serves
the entry, choose the intended one.

## Plan the change

Have the correct Lionel module manual and your address list nearby. Confirm the
physical module, its wiring, and which trains or accessories could be affected.
Make the change when ordinary train operation is stopped.

In particular, configuring a **Lionel LCS BPC2 module** switches its track-block
relays off. Plan to restore only the desired blocks afterward. This is expected
hardware behavior, documented in
[Lionel's BPC2 manual](https://www.lionelsupport.com/Support%20Service%20Documents/78-1640-250%20BPC2_web.pdf#page=12).

PyLCS helps assemble and send the command sequence. It does not replace the
module's electrical installation or programming-button instructions.

## Configure a module

1. **Choose the module type.** Select it on the first page and read its note or
   warning. Press **Next**. You can instead enter from My Modules to start with
   the selected module's information.
2. **Set its Base TMCC ID and Mode.** The shown valid range follows the chosen
   module and mode. Check any **Current Device Configuration** information.
3. **Review the addresses.** Read **Currently Assigned** and **Overlaps**. A
   multi-output module can occupy several command addresses from one base ID.
4. **Choose Options.** Only options applicable to the selected module appear.
   Some types have no additional options.
5. **Review and Configure.** Check the full address/mode/options summary and the
   displayed programming instructions. Put the physical module into the required
   programming state exactly as instructed.
6. Press **Configure** once and watch the status. The screen sends the displayed
   sequence and reports the result. Do not interpret an absent response as a
   successful reconfiguration.
7. Finish the physical programming procedure and verify normal operation at the
   intended addresses. For the Lionel LCS BPC2 module, restore the appropriate
   track-power blocks.

These example screens show a **Lionel LCS SensorTrack** at TMCC ID 50 with
Begin Run/End Run selected, and a **Lionel LCS ASC2** in switch pulse mode using
IDs 21–24. Select a picture to see it at full size.

| Lionel LCS SensorTrack | Lionel LCS ASC2 |
| --- | --- |
| <a href="screenshots/pylcs-sensortrack.md"><img src="images/pylcs-sensor-screenshot.png" alt="Lionel LCS SensorTrack configuration at TMCC ID 50 with Begin Run and End Run selected" width="240"></a> | <a href="screenshots/pylcs-asc2.md"><img src="images/pylcs-asc2-screenshot.png" alt="Lionel LCS ASC2 configuration in switch pulse mode with TMCC IDs 21 through 24" width="240"></a> |

![Illustrative Review and Configure screen with assignment review and programming instructions](images/pylcs-review.svg)

*Illustrative review mockup. Follow the instructions generated for your selected
module and mode, not the example values in this figure.*

Use **Back** to revise earlier choices. Changing an address recalculates the
assignment/overlap information. If discovery supplies a late configuration, the
screen can fill untouched values while retaining your deliberate edits; always
review the final summary before Configure.

Long configuration or inventory pages scroll when necessary; the footer actions
remain available. A scrollbar or More Above/Below hint indicates additional
content. The emergency halt header stays outside the editor.

## Address ranges and overlaps

A **base ID** is the first or shared address used by the selected mode. It is not
automatically the same as the address of every output. The permitted maximum can
be lower when subsequent outputs need room at the following IDs.

An **address scope** distinguishes Engine, Train, Switch, and Accessory commands.
Compare both scope and ID when planning assignments. Use PyLCS's calculated
range and overlap list; do not simply assume that choosing a high unused number
is valid for every module.

The overlap list is based on information currently known to PyTrain. Keep your
own layout address record too, especially for disconnected or unreported hardware.

## Module-specific operating notes

### Lionel LCS BPC2: track-power blocks

The **Lionel LCS BPC2 module** can provide separately switched track-power blocks.
Its chosen address mode determines how they are commanded. The screen's address
assignment shows the output range; configuring it turns the block relays off.
See [Lionel's BPC2 reference](https://control.lionel.com/lcs/products/bpc2/).
For daily operation, use [PyControls Track Power](PYCONTROLS.md#track-power-and-power-districts)
or PyCab's accessory controls.

### Lionel LCS ASC2: switches, relays, and uncoupling

The **Lionel LCS ASC2 module** has distinct turnout and accessory modes. In the
single-address uncoupling mode, one address selects a numbered output, with a
timed pulse. A latched relay output is a different operation. Do not leave an
uncoupling track latched on; use the appropriate pulse controls and Lionel's
instructions. [Lionel ASC2 modes](https://control.lionel.com/lcs/products/asc2/).

### Lionel LCS AMC2: motors and lamps

Use the mode/options that match the connected motors and supported lamps.
The **Lionel LCS AMC2 module** controls accessory motors and incandescent lamps;
Lionel does not recommend its lamp outputs for LED lighting.
[Lionel AMC2 reference](https://control.lionel.com/lcs/products/amc2/).
Use [PyControls Motor Control](PYCONTROLS.md#motor-control) for everyday levels.

### Lionel SensorTrack and Lionel LCS STM2

The **Lionel LCS SensorTrack** reads compatible passing locomotives; its
available actions and reported direction are shown in the operating screens.
The **Lionel LCS STM2 module** monitors switch position rather than replacing a
switch-motor controller. Follow their own wiring and capability instructions:
[Lionel SensorTrack](https://control.lionel.com/docs/sensortrack/) and
[Lionel LCS STM2](https://control.lionel.com/docs/stm2/).

## Leave or discard a draft

**Cancel**, **Close**, and the window close action leave the indicated page or
the standalone program. When a configuration draft has changed, the program asks
whether to discard it. **Keep Editing** retains it; **Discard** permits the exit.
An edit on screen is not a configured module until you perform Configure.

In the standalone utility, closing the manager exits PyLCS. In PyCab or
PyControls, closing the embedded manager returns to the screen that opened it.

## When something is missing

If My Modules is empty, confirm the PyTrain connection, the **Lionel Base 3**, and
the module's power/network/PDI connection using its Lionel manual. An unreported
module is not proof that the chosen configuration is wrong. Check the actual
hardware before sending speculative configuration changes.

For a connection problem, return to
[installation troubleshooting](INSTALLATION.md#troubleshooting). For an explicit
configuration error, retain the displayed status and check its address, mode,
physical programming state, and manual before repeating the operation.

## Display and startup options

```sh
pylcs-qt -client
pylcs-qt -server 192.168.1.20 -row-height large
pylcs-qt -client -windowed -width 720 -height 1280 -scale-by 1
pylcs-qt -help
```

The utility accepts `-width`, `-height`, `-scale-by`, `-row-height small|large`,
`-windowed`, and `-full-screen`, plus the common connection, serial, and logging
options. A source installation uses `python cli/pylcs-qt.py` instead.
For automatic PyCab/PyControls startup rather than this utility, use
[make_pycab](MAKE_PYCAB.md).

## Glossary

- **Client / Server:** the PyTrain device using a shared connection / the device connected to the Lionel Base 3.
- **Assignment:** the scope and ID or ID range allotted to module outputs.
- **Base ID:** the starting or common TMCC address for the selected module mode.
- **Configuration:** a module's address, mode, and applicable options.
- **LCS:** Lionel's Layout Control System.
- **Mode:** the module's chosen job or addressing scheme, not merely a display preference.
- **My Modules:** the inventory of modules that have reported to PyTrain.
- **Overlap:** a possible collision with another known assignment.
- **PDI:** the Lionel LCS communications connection/protocol used by the modules.
- **Scope:** the command-address category, such as Switch or Accessory.
- **TMCC:** Lionel's TrainMaster Command Control; a TMCC ID is a command address.

## Index

[Address ranges](#address-ranges-and-overlaps) · [AMC2](#lionel-lcs-amc2-motors-and-lamps) ·
[ASC2](#lionel-lcs-asc2-switches-relays-and-uncoupling) · [BPC2](#lionel-lcs-bpc2-track-power-blocks) ·
[Configure](#configure-a-module) · [Inventory](#inspect-my-modules) ·
[Modes](#what-the-module-names-mean) · [Overlaps](#address-ranges-and-overlaps) ·
[Programming](#configure-a-module) · [SensorTrack](#lionel-sensortrack-and-lionel-lcs-stm2) ·
[STM2](#lionel-sensortrack-and-lionel-lcs-stm2) · [Troubleshooting](#when-something-is-missing)
