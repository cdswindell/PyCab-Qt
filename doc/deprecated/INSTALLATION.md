<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Install and start PyCab-Qt

> **Archived user documentation.** Superseded by the [current guide set](../../README.md). This copy preserves historical instructions.

PyCab-Qt provides a touchscreen cab, layout controls, a Routes utility, and an LCS
configuration utility. It communicates through PyTrain, either as a client of an
existing PyTrain server or as the server connected to your Lionel hardware.

Choose one of two installations:

1. **PyPI package in a virtual environment — preferred for normal use.** Install
   the package and use its installed commands.
2. **GitHub source checkout — for development or customization.** Install the
   checkout's requirements and use its Python scripts in `cli/`.

Python 3.11–3.14 is supported. A graphical desktop and display are needed to run
the GUIs. Steam Deck Flatpak installation is covered separately at the end of
this guide.

## Install a Python package

Create a virtual environment using a supported Python interpreter. These examples
use Linux/macOS shell syntax and put the environment beside the application
working directory; those directories do not have to be together.

```sh
python3 -m venv "$HOME/PyCabEnv"
. "$HOME/PyCabEnv/bin/activate"
mkdir -p "$HOME/PyCab"
cd "$HOME/PyCab"
```

On a Raspberry Pi using GPIO:

```sh
python -m pip install pycab-qt
```

On macOS or another device without GPIO, use this package instead:

```sh
python -m pip install pycab-qt-nogpio
```

`pycab-qt` installs its `pytrain-ogr` dependency. `pycab-qt-nogpio` installs
`pytrain-ogr-nogpio`. Do not install both PyCab variants or both PyTrain variants
in the same environment: they provide the same modules and command names.
No separate PyTrain installation is needed.

The package installs these commands from `pyproject.toml`:

| Command | Opens |
| --- | --- |
| `pycab-qt` | The cab |
| `pycontrols` | Layout control panels |
| `pyroutes-qt` | Routes roster and Route Builder |
| `pylcs-qt` | LCS configuration and My Modules |
| `make_pycab` | Launcher configuration; accepts terminal options too |

For example, connect to a discovered PyTrain server:

```sh
pycab-qt -client
```

Run the other interfaces similarly:

```sh
pycontrols -client
pyroutes-qt -client
pylcs-qt -client
```

Activate this environment again in a new terminal before using these command
names. Alternatively, use the full path to an installed command, such as
`"$HOME/PyCabEnv/bin/pycab-qt" -client`; shell activation is convenient, not a
requirement when the environment's executable is invoked directly.

## Install from GitHub

Create and activate an environment, then clone the repository into it or another
location you choose. This example follows a parent-environment layout:

```sh
mkdir -p "$HOME/dev"
python3 -m venv "$HOME/dev/PyCab-QtEnv"
. "$HOME/dev/PyCab-QtEnv/bin/activate"
git clone https://github.com/cdswindell/PyCab-Qt.git "$HOME/dev/PyCab-QtEnv/PyCab-Qt"
cd "$HOME/dev/PyCab-QtEnv/PyCab-Qt"
```

On a Raspberry Pi using GPIO, install:

```sh
python -m pip install -r requirements.txt
```

On macOS or another system without GPIO, install this file instead:

```sh
python -m pip install -r requirements-nogpio.txt
```

Each requirements file includes the matching PyTrain core package and shared GUI
dependencies. Install only the variant appropriate for the device. You do not need
to install PyCab itself, including as an editable package.

Run the source launchers from the checkout root:

```sh
python cli/pycab-qt.py -client
python cli/pycontrols.py -client
python cli/pyroutes-qt.py -client
python cli/pylcs-qt.py -client
python cli/make_pycab.py
```

These launch the checked-out code using the Python interpreter you invoke. Use
these `cli/` scripts for a source installation; installed command names belong
to a package installation and may otherwise run a different copy.

## Choose the working directory and environment

For a package installation, first `cd` to your chosen application directory, such
as `/home/davids/PyCab`. For a source installation, `cd` to the checkout root.
Run PyCab and `make_pycab` there so PyTrain's cache directory, logs, and history
stay in that location. This is an application data directory, not the package's
`site-packages` directory. The virtual environment can be elsewhere.

`make_pycab` captures its current working directory and uses its own Python
interpreter by default. To change the working directory, close the tool, change
directories, and run it again. A saved profile does not replace this invocation's
directory or interpreter. Qt's remembered interface preferences use the operating
system's user settings separately from these runtime files.

You can activate the virtual environment before running the tool, or invoke that
environment's command/Python by absolute path. Its dependencies must be installed
in the selected environment. The generated launcher invokes the selected Python
directly, so it needs no shell activation when run manually or at desktop login.

## Configure a launcher with make_pycab

From the working directory, open the configuration GUI:

| Installation | Command |
| --- | --- |
| Python package | `make_pycab` |
| GitHub checkout | `python cli/make_pycab.py` |

If `~/launch_pycab.bash` exists, the GUI reads its settings without executing it.
Readable launcher settings take precedence over saved choices, including its
Python interpreter and working directory. Startup checkboxes reflect the existing
desktop and autostart entries. Unrecognized or malformed parts appear as notes in
Preview; the GUI still opens with the settings it can recover. Without a home
launcher, it loads `.pycab-launch.json` from the current directory when present.
CLI mode continues to use the current directory and active Python interpreter.
Review the tabs in this order:

1. **Setup:** choose **PyCab** or **PyControls** under Application. Under
   Connection, choose **PyTrain Client** to connect to an existing PyTrain Server,
   or **PyTrain Server** to connect directly to Base 3. Leave the IP blank for
   auto-discovery. Server setup always includes Base 3; optionally enable LCS SER2
   and choose its serial port and baud rate. Under Startup, choose the desktop
   shortcut and desktop-login autostart options. Both default to checked on Linux;
   the status message distinguishes installed autostart from a requested change.
2. **Options:** only settings for the selected program appear. PyCab offers the
   initial scope (Accessory, Engine, Route, Switch, or Train), startup behavior,
   initial Engine/Train ID (1–9999), and roster row height. Engine and Train remember
   separate selections; an explicit ID overrides remembering for that launch.
   An unavailable target opens the roster. PyControls first asks for the number of
   side-by-side panels (up to four), then shows **Panel 1**, **Panel 2**, and so
   on as tabs, each with screen checkboxes and an initial-screen choice. It also
   offers tile columns and Launch Pad addresses. Width and height fields appear
   beneath **Windowed**. Their gray values show this device’s
   automatic dimensions; leave them blank to keep automatic sizing, or enter
   dimensions to use a fixed window size. **Full Screen** uses the entire display
   and disables those fields. Full Screen is unavailable on macOS and Windows;
   Windowed is selected there. macOS keeps its default window dimensions.
3. **Advanced:** **Interface scale** is available for both programs and defaults
   to **1**. Values above 1 enlarge controls; values below 1 fit more on the
   display. The tool detects a source checkout from its working directory;
   otherwise it configures an installed Python package. **Execution environment**
   in Preview shows the detected environment. The Python interpreter comes from
   the home launcher when readable, or from the interpreter running the tool;
   use **Browse** when another environment is intended. This tab also holds command echo, debugging, additional environment variables, and optional custom `buttons.py`
   integration. Enable **Echo received commands** before enabling **Debug logging**
   in the GUI.
   Normal Qt launches do not need `buttons.py`; GPIO customization can use one.
   The Linux `DISPLAY` fallback defaults to `:0` and is applied only when neither
   `DISPLAY` nor `WAYLAND_DISPLAY` is set.
4. **Configuration preview:** review the application, Client/Server role, IP or
   auto-discovery selection, working directory, and launcher script path. The
   working directory comes from the home launcher when readable, or from where
   you ran the tool otherwise; cache, logs, history, and the saved profile stay there. Press **Preview** for the full launch details.

Tap an editable field on a Pi to use its numeric keypad, IP keypad, or text
keyboard. **Done** applies the entry; **Cancel** leaves the value unchanged.

Use **Preview** to inspect the command and paths without writing files.
**Test launcher** runs the proposed configuration without installing startup files.
It is disabled while the selected application is already running; close that
application to test the launcher. **Preview** remains available.
Close that test GUI before starting another copy. When satisfied, press
**Install launcher**. That button writes the launcher and applies the selected
startup options. Check the result for **Desktop autostart ENABLED** if you selected
it. Merely selecting the checkbox or closing the tool does not install it.

The tool writes:

| File | Purpose |
| --- | --- |
| `~/launch_pycab.bash` | One executable script for manual use and desktop autostart |
| `<working directory>/.pycab-launch.json` | Saved launcher choices |
| `~/.local/share/applications/pycab-qt.desktop` | Optional Linux application shortcut |
| `~/.config/autostart/pycab-qt.desktop` | Optional Linux desktop-login autostart |

The desktop paths honor `XDG_DATA_HOME` and `XDG_CONFIG_HOME` when set. Existing
files generated by the tool receive dated backups when replaced. **Remove
launcher** removes this tool's launcher/configuration and desktop integration;
it preserves runtime data, custom Python files, and backups.

Run the installed launcher manually with:

```sh
~/launch_pycab.bash
```

It changes to the saved working directory, sets the configured environment, and
starts the selected interface using the saved Python executable. It passes any
extra arguments through and leaves messages on stdout and stderr. One generated
home-directory launcher is shared by these installation choices; installing a new
configuration replaces the previous generated launcher.

### Start automatically when a Raspberry Pi boots

Run the GUI setup on the Pi's graphical desktop, or use the terminal mode below.
On **Startup**, enable **Start when I sign in to the Linux desktop**, then press
**Install launcher** and confirm **Desktop autostart ENABLED**.

This integration runs at **desktop sign-in**, not as a system service. To make it
run unattended after boot, configure Raspberry Pi OS to boot into the graphical
desktop and automatically log in as the same user who installed the launcher.
Use Raspberry Pi OS's desktop/login settings or `sudo raspi-config` to select
that behavior. Without desktop automatic login, PyCab starts after that user signs
in manually. Reboot to confirm the desktop opens and PyCab starts with the saved
connection and interface settings.

The generated script already selects the Python environment and working directory.
It does not need an activated terminal at boot. Use **Install launcher** again to
apply changed launch choices; disabling the autostart checkbox takes effect when
you press that button again.

### Configure from a terminal

Run without arguments for the GUI. Any terminal options select command-line mode,
which uses the invoking interpreter and current working directory. The examples
below are for a package installation:

```sh
make_pycab -cli
make_pycab -test-launch -connection client
make_pycab -install -connection client -autostart
make_pycab -install -connection client -address 192.168.1.20 -autostart
make_pycab -install -connection server -address 192.168.1.30 -autostart
make_pycab -install -scope train -tmcc-id 41 -autostart
make_pycab -remove
make_pycab -help
```

For a source installation, replace `make_pycab` with `python cli/make_pycab.py`.
`-cli` previews without writing files. `-install` validates the environment and
writes the same files as **Install launcher**. `-autostart` enables Linux desktop
sign-in startup; `-no-autostart` disables it. Options use a single leading `-`.
Saved choices are reused unless overridden; add `-defaults` to start fresh.
`-interface controls` selects PyControls, and `-scope engine -tmcc-id 41` selects
an initial engine. Use `-help` for all current options.

## Connection and launch examples

Use the same connection arguments with the cab, PyControls, Routes, and LCS:

| Operation | Package example | Source example |
| --- | --- | --- |
| Discover a PyTrain server | `pycab-qt -client` | `python cli/pycab-qt.py -client` |
| Connect to a known server | `pycab-qt -server 192.168.1.20` | `python cli/pycab-qt.py -server 192.168.1.20` |
| Run as a server, discovering Base 3 | `pycab-qt -base` | `python cli/pycab-qt.py -base` |
| Run as a server with a known Base 3 | `pycab-qt -base 192.168.1.30` | `python cli/pycab-qt.py -base 192.168.1.30` |

`-server` supplies the remote PyTrain server address while remaining a client;
`-base` selects direct Base 3/server operation. Client discovery is the default
when no server-mode arguments are supplied, so `-client` may be omitted.
`-ser2 -port /dev/ttyUSB0 -baudrate 9600` adds the direct serial connection.

For an initial Train target:

```sh
pycab-qt 41 -scope train -startup target
```

Use `-full-screen` or `-windowed` to choose a display mode explicitly. Without
either option, the normal platform default applies.

Use `-scale-by 1.25` to enlarge the PyCab interface, including popups, while keeping
the same window or fullscreen display dimensions. The default is `1`; smaller
values fit more controls on the screen. The same option is available in PyControls.
From `buttons.py`, use `QtCabGui(scale_by=1.25)` or `QtControlsGui(scale_by=1.25)`.

Use `-startup remember` to restore the last target in the chosen Engine/Train
scope, or `-startup roster` to open its roster. `-echo` prints received commands;
`-debug` enables debug logging. `-help` lists the complete options. Replace the
command with its source-script form for a GitHub installation.

No `buttons.py` is needed for these standalone GUIs. See the
[Cab manual](pycab-qt/README.md) and [PyControls guide](qt-layout-controller.md)
for operating the interfaces.

## Custom selection-aware buttons

To attach custom GPIO or other code to a directly launched cab, add
`-buttons_file buttons.py` to the package command or the source launcher. Your
script can import `cab_selection` from `pytrain_ui`, poll its `.current` snapshot,
and register several callbacks with separate unsubscribe functions. See
[selection polling and callbacks](../SELECTION_API.md) for working examples and
startup/threading rules.

## Update an installation

For a package installation, activate its environment and upgrade the same variant:

```sh
python -m pip install --upgrade pycab-qt
```

Use `pycab-qt-nogpio` instead for a no-GPIO installation. For a source checkout,
run `git pull --ff-only`, then reinstall its selected requirements file with the
same environment's Python. Exit and relaunch the application to load updated
code. The in-app **Update PyCab** action can perform these installation-specific
updates; see [maintenance](PROJECT_README.md#maintenance) for Local/All behavior.

## Steam Deck and Flatpak

The released Flatpak includes PyCab-Qt, its matching no-GPIO PyTrain dependency,
and the required Python and Qt libraries. You do not need a Python virtual
environment, a GitHub checkout, or `make_pycab` on the Deck.

### First installation

1. Switch the Deck to **Desktop Mode** and exit Steam completely.
2. Open the [latest stable PyCab Flatpak release](https://github.com/cdswindell/PyCab-Flatpak/releases/latest).
3. Download **PyCab-Installer.zip** and extract it.
4. Open a terminal in the extracted directory containing `install-bundle.sh`.
5. Ensure the Flathub runtime source is available, then run the installer:

   ```sh
   flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
   bash ./install-bundle.sh
   ```

   The installer verifies the bundle checksum, installs PyCab, and creates or
   preserves the Steam shortcut and its artwork. Existing application data is
   retained. If Steam was still running, follow the installer's instruction to
   exit Steam and run the shortcut helper.
6. Restart Steam. Under **Library → Non-Steam**, open PyCab's **Properties →
   Controller** and select **Disable Steam Input**. PyCab reads the physical
   controller directly.
7. Return to **Gaming Mode** and launch **PyCab** from the library. With no
   connection override, it discovers a PyTrain server on the local network.

Keep the generated Steam shortcut: its host launcher handles Restart and
verified Flatpak updates. Launching the Flatpak directly bypasses that host
update/relaunch loop. The initial released Qt bundle is `v2.17.7`.

### Update an existing Qt installation

From PyCab's Admin screen, select **Local** to update only the Deck. Press
**Update Available** when a newer Flatpak is detected. Older Qt installations
label this button **Update PyCab**; it uses the same host update path.

PyCab closes, the host launcher downloads the latest stable bundle and checksum,
verifies and installs the bundle, then relaunches with the same arguments.
Application data is preserved. A failed download or checksum check leaves the
existing installation in place and relaunches it. No installer download is
required for a normal in-program update. **All** scope also requests updates on
other connected nodes; use it only when that layout-wide operation is intended.

Updates are published by
[PyCab-Flatpak](https://github.com/cdswindell/PyCab-Flatpak), separately from
`make_pycab`. If the application or host launcher cannot start, download the
latest installer again and use the first-installation steps to repair it.

## For Developers

Qt is a framework for building graphical applications across desktop and embedded
platforms. Its [official introduction](https://doc.qt.io/qt-6/qt-intro.html)
explains the framework, its tools, and its user-interface technologies.
[Qt for Python](https://doc.qt.io/qtforpython-6/) provides PySide6, the bindings
that let Python code use Qt 6.

PyCab uses Python/PySide6 controllers with Qt Quick interfaces written in QML.
QML describes the visible controls and their interaction; the controllers connect
them to the PyTrain runtime. The [PyCab and PyControls architecture guide](../pycab-qt/QT_ARCHITECTURE.md)
describes the package boundaries, entry points, event loop, threads, state updates,
shared components, and testing approach. Start there before changing GUI behavior.
