<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# make_pycab: set up your PyCab or PyControls launcher

`make_pycab` remembers how you want **PyCab** or **PyControls** to start. You
choose the program, railroad connection, and display arrangement, review the
result, then install a launcher. On a Pi it can also add a desktop shortcut and
start the chosen program when you sign in to the desktop.

Install the software first using the [installation guide](INSTALLATION.md).
For operating the finished screen, use the [PyCab guide](PYCAB.md) or
[PyControls guide](PYCONTROLS.md).

## Contents

1. [Open the setup tool](#open-the-setup-tool)
2. [Understand the starting values](#understand-the-starting-values)
3. [Setup: program and connection](#setup-program-and-connection)
4. [Configure PyCab](#configure-pycab)
5. [Configure PyControls](#configure-pycontrols)
6. [Choose the window or full screen](#choose-the-window-or-full-screen)
7. [Advanced choices](#advanced-choices)
8. [Preview, test, and install](#preview-test-and-install)
9. [Desktop shortcut and automatic startup](#desktop-shortcut-and-automatic-startup)
10. [Files, changes, and removal](#files-changes-and-removal)
11. [Terminal alternatives](#terminal-alternatives)
12. [Glossary](#glossary)
13. [Index](#index)

## Open the setup tool

On the Pi's desktop, open Terminal, activate the environment, and change to the
folder that should hold this program's runtime files. For the package example:

```sh
. "$HOME/Railroad/venvs/pycab/bin/activate"
cd "$HOME/Railroad/layouts/main/pycab"
make_pycab
```

For a source installation, activate its environment, change to the checkout root,
and use `python cli/make_pycab.py` instead.

The three tabs are **Setup**, **Options**, and **Advanced**. On a short landscape
Pi screen, the form is compact and scrolls. **Configuration preview** can be
expanded when you need it, leaving more room for the form. A tall portrait screen
has larger touch controls and a visible preview area.

![Compact make_pycab Setup screen with sample application and connection choices](images/make-pycab-setup.png)

*Sample-data capture of the real compact setup form at 800 × 480. Scroll to reach
the fields below it; desktop styling can differ on your Pi.*

## Understand the starting values

If `~/launch_pycab.bash` exists, the tool **reads it without running it**. Settings
it can recover become the starting values, including the program, connection,
Python interpreter, working directory, and launch arguments. Existing desktop
shortcut/autostart files inform their checkboxes.

If part of the file cannot be understood, the tool still opens. It keeps the
settings it can recover and puts a warning in Preview. Read that warning and
check the affected choices before installing a replacement.

Without a home launcher, the tool uses the saved `.pycab-launch.json` in the
current working directory when available, then ordinary defaults. A new Linux
setup initially selects both desktop startup checkboxes.

The working directory appears in Preview rather than as a folder chooser. With
no imported launcher it is the folder where you opened the tool. To choose a
different one, close the tool and start it there. If an existing home launcher
keeps supplying its old directory, first preserve that launcher as a backup and
move it aside before starting a genuinely new setup. Do not confuse this data
folder with the Python environment folder.

## Setup: program and connection

Under **Application**, choose **PyCab** or **PyControls** in **Program**.
The Options tab immediately changes to show choices for that program.

On Mac with **PyCab** selected, the first Setup screen also offers
**Enable local voice (Mac)**. Install the optional voice dependencies in the
launcher's Python environment, then select this checkbox to save `-voice` in the
launcher. The [voice guide](VOICE_COMMANDS.md) covers the first model download,
microphone permission, F8, and command examples. Ordinary Pi setup is unchanged.

Under **Connection**, select **Run As**:

| Choice | Use it when… | IP field refers to… |
| --- | --- | --- |
| **PyTrain Client** | Another device already provides the railroad's PyTrain connection | That **PyTrain Server**, not the Lionel Base 3 |
| **PyTrain Server** | This device will connect directly to the railroad | The **Lionel Base 3** |

Leave the IP field blank for **Auto-discover**, or enter the correct address.
The italic note beneath the field reminds you which device will be discovered.

Server setup always includes the **Lionel Base 3** connection. If you also use a
**Lionel LCS SER2 module**, enable **Connect to LCS SER2** and select its serial
port and baud rate. Those controls are disabled for a Client. Use the actual
USB/serial device on this Pi; `/dev/ttyUSB0` and `9600` are defaults, not a test
that the cable is connected.

The [installation guide's connection examples](INSTALLATION.md#choose-the-railroad-connection)
explain the same choices for Terminal launches.

## Configure PyCab

Choose **Program → PyCab**, then open **Options**.

1. Choose the **Initial scope**: Accessory, Engine, Route, Switch, or Train.
2. For Engine or Train, choose **Startup behavior**:
   **Remember last selection**, **Open roster**, or **Open a specified ID**.
   Engine and Train remember their selections separately.
3. If using a specified ID, enter its **Initial TMCC ID**. Engine/Train IDs are
   checked in the range **1–9999**. An unavailable target opens the roster.
   The other scopes open their rosters instead of restoring an Engine/Train operating screen.
4. Choose **Roster row height**: **Small** for more entries or **Large** for
   larger text and controls in Switch, Route, Accessory, and My LCS Modules.
   Engine/Train rosters retain their own layout.
5. Choose the [display mode](#choose-the-window-or-full-screen).

The separate [PyCab guide](PYCAB.md) explains how to select a different engine or
scope once PyCab is running. The launch setting chooses where you begin; it
does not lock you to that equipment.

## Configure PyControls

Choose **Program → PyControls**, then open **Options**.

1. Set **Number of panels**, from **1 to 4**. These are side-by-side areas of one
   application window, not separate monitors or separate Pi computers.
2. Open **Panel 1**, **Panel 2**, and the other numbered tabs you selected.
3. Check the screens that should be available in each panel. Each panel needs at
   least one screen. For example, put Switches/Routes in Panel 1 and Track Power
   in Panel 2.
4. Choose **Initially show** for each panel. The panel's selector can switch to
   any of its other checked screens while operating.
5. Set **Tile columns** as a preference. The live interface limits the count to
   what fits; narrow panes can show fewer columns.
6. Choose whether **Display Filter Tabs** starts on. Operators can change it in
   the live Options panel. Hiding tabs returns a selected subfilter to **All**.
7. If using Launch Pad, check its addresses: **Launch Pad address** is the
   pad's Engine address, **39** by default; **Track address** is the additional
   accessory address when used. These setup entries are checked from **1–99**.
8. Choose the [display mode](#choose-the-window-or-full-screen).

![Compact PyControls setup with panel count and numbered panel configuration tabs](images/make-pycab-panels.png)

*Sample-data capture of Options for PyControls. Each numbered tab controls a
side-by-side panel. Scroll for the remaining screen choices, Initially show, and
the display settings.*

The available screen names are **Accessories**, **Launch Pad**, **Manage
PyTrain**, **Motor Control**, **Operating Accessories**, **Routes**, **Switches**,
and **Track Power**. The [PyControls guide](PYCONTROLS.md) describes each screen.
One panel is a useful starting point on an 800 × 480 display; add panels only
when your text size and available width leave usable controls.

PyControls always uses compact rows. There is no Small/Large row selector or
row-height command-line override. Use **Interface scale** in Advanced for the
initial size and **Text Scaling** in the running program for adjustments.

## Choose the window or full screen

On **Options**, choose:

- **Full Screen:** use the display. On the Pi this is usually the intended
  operating mode. Width/Height fields are disabled.
- **Windowed:** use a window; enter **Width** and **Height** beneath it if you
  need fixed dimensions. Leave them blank for automatic sizing. The gray values
  and note show the current device's automatic dimensions.

On macOS and Windows, Full Screen is disabled in this tool and Windowed is
selected. A different size does not change the physical display resolution.
Likewise, scale changes control/text size, not the number of physical pixels in
the display.

## Advanced choices

Most layouts can leave these alone:

| Setting | Meaning |
| --- | --- |
| **Python interpreter** | The Python installation to use. Normally keep the imported launcher value or the environment running this tool. **Browse** selects a different executable; it does not install packages into it. |
| **Interface scale** | Initial size for either program; default **1**. A smaller value fits more content; a larger value enlarges it. |
| **Run at launch** | PyCab only: a Python file to run at startup, typically for custom GPIO integrations. Normal operation needs no file. |
| **Echo received commands** | Display received railroad commands in the program's terminal output. |
| **Debug logging** | More detailed diagnostic logging; enabled in the GUI only when Echo is enabled. |
| **Linux DISPLAY fallback** | Used only if neither `DISPLAY` nor `WAYLAND_DISPLAY` is already set. It does not create a desktop session. |
| **Additional Environment Variables** | One literal `NAME=value` per line, for a specific troubleshooting/integration need. These are not shell commands or expressions. |

The setup tool detects a source checkout from the working directory. Otherwise
it configures the installed package. **Execution environment** in Preview tells
you what was detected; this choice is not a normal form field.

## Preview, test, and install

The summary begins with **Application**, **Run as** (including the IP or
**Auto-discover**), and **Working directory**. It also identifies the execution
environment and launcher path. The italic working-directory note explains where
cache, logs, history, and the saved profile will stay.

Use the buttons in this order:

1. **Preview** shows the proposed settings, command, and generated script. It
   does not install them. Resolve any import/parsing warning here.
2. **Test launcher** starts the chosen application with the proposed settings
   without installing startup files. It is disabled while that application is
   already running on this device. Close the test application before another test.
3. **Install launcher** writes the launcher and applies the startup checkboxes.
   Check the result message, including whether desktop autostart is enabled.
4. **Close** leaves the tool. Closing alone does not install edited choices.

The test is a real operating program connected to your railroad, not a simulator.
Use it when the layout is ready for normal operation.

## Desktop shortcut and automatic startup

The **Startup** section is on **Setup**:

- **Install desktop shortcut** makes a Linux application entry.
- **Start when I sign in to the Linux desktop** makes a desktop-login autostart
  entry.

The checkboxes request what **Install launcher** will apply. Changing a checkbox
does not immediately change desktop startup. After installing, the status must
confirm the intended result.

If an older Tk setup left `pytrain.desktop` in your autostart folder and that
entry runs `~/launch_pytrain.bash`, **Install launcher** disables the old startup
entry after installing the new launcher. This prevents both interfaces from
starting at the next sign-in. Preview announces the change; the installation
result gives the dated backup's location. The old script is preserved for manual
use. Entries for other commands are left alone.

For startup after a Pi reboot without intervention, the Pi must also boot to the
graphical desktop and automatically sign in as this account. Configure that in
Raspberry Pi OS; the setup tool does not alter the Pi's login policy. See
[automatic startup](INSTALLATION.md#create-a-launcher) in the installation guide.

## Files, changes, and removal

| File | Purpose |
| --- | --- |
| `~/launch_pycab.bash` | Generated executable launcher for the selected program |
| `<working directory>/.pycab-launch.json` | Saved launcher configuration |
| `~/.local/share/applications/pycab-qt.desktop` | Optional Linux application shortcut |
| `~/.config/autostart/pycab-qt.desktop` | Optional Linux desktop-login entry |

Desktop locations follow `XDG_DATA_HOME`/`XDG_CONFIG_HOME` when those are set.
Replacing generated files creates dated backups. For `.pycab-launch.json`, only
the most recent generated backup is retained; older generated configuration
backups are removed after the new configuration is saved successfully. There is
one default launcher,
even when the selected program is PyControls; do not expect a separate
`launch_pycontrols.bash` to be created.

Run the installed launcher manually with:

```sh
"$HOME/launch_pycab.bash"
```

To change it, reopen the tool, review the imported values, edit, preview, and
install again. **Remove launcher** removes this tool's generated launcher,
profile, and desktop integration. It preserves runtime data, custom Python files,
and backups. Removal is not a package uninstall.

## Terminal alternatives

Run without arguments for the GUI. Terminal options use the current working
directory and the Python interpreter running the command. For example:

```sh
make_pycab -cli
make_pycab -install -connection client -autostart
make_pycab -install -connection client -address 192.168.1.20 -autostart
make_pycab -install -connection server -address 192.168.1.30 -autostart
make_pycab -install -interface controls -panels switches,routes,power -scale 1
make_pycab -help
```

For Mac voice startup, `make_pycab -cli -voice` previews that choice; add
`-install` when saving it.

`-cli` previews; `-install` writes files. Options override saved choices;
`-defaults` starts from ordinary defaults. Source users substitute
`python cli/make_pycab.py` for `make_pycab`.

Notice the different spelling: setup uses **`-scale`**; the programs themselves
use **`-scale-by`**. Use the tool's `-help` for its complete current option list.

## Glossary

- **Auto-discover:** find the PyTrain Server or Lionel Base 3 without typing its address.
- **Execution environment:** an installed package or a GitHub source checkout.
- **Interpreter:** the Python executable that runs this installation.
- **Launcher:** the saved script that starts your chosen program.
- **Panel:** one side-by-side PyControls area; its screen selector chooses its contents.
- **Preview:** a review of proposed settings and script, before installation.
- **Scope:** the kind of equipment selected in PyCab, such as Engine or Switch.
- **Startup:** when and how the saved launcher is opened.
- **Working directory:** the folder holding runtime data and the saved profile.

## Index

[Automatic startup](#desktop-shortcut-and-automatic-startup) · [Connection](#setup-program-and-connection) ·
[Existing launcher](#understand-the-starting-values) · [Files](#files-changes-and-removal) ·
[Full Screen](#choose-the-window-or-full-screen) · [Panels](#configure-pycontrols) ·
[Preview](#preview-test-and-install) · [PyCab](#configure-pycab) ·
[PyControls](#configure-pycontrols) · [Python](#advanced-choices) ·
[Scaling](#advanced-choices) · [Test launcher](#preview-test-and-install) ·
[Working directory](#understand-the-starting-values)
