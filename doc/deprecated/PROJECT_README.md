<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# PyCab-Qt

> **Archived user documentation.** Superseded by the [current guide set](../../README.md). This copy preserves historical instructions.

Touchscreen Qt cab and layout controls for Lionel TMCC and Legacy trains, powered
by PyTrain. Start with the [installation and launcher guide](INSTALLATION.md),
then see the [Cab user manual](pycab-qt/README.md) or
[PyControls guide](qt-layout-controller.md).

## Installation

The preferred installation is a **PyPI package in a Python virtual environment**.
Python 3.11–3.14 is supported. Choose one package per environment:

| Device | Package | PyTrain dependency |
| --- | --- | --- |
| Raspberry Pi with GPIO | `pycab-qt` | `pytrain-ogr` |
| macOS or another device without GPIO | `pycab-qt-nogpio` | `pytrain-ogr-nogpio` |

PyCab installs its matching PyTrain dependency automatically. The two variants
provide the same Python modules and commands; install only one variant and its
matching core in an environment.

For a Raspberry Pi, create and activate an environment, then install:

```sh
python3 -m venv "$HOME/PyCabEnv"
. "$HOME/PyCabEnv/bin/activate"
python -m pip install pycab-qt
mkdir -p "$HOME/PyCab"
cd "$HOME/PyCab"
pycab-qt -client
```

Keep using the chosen application directory for launches and configuration so
PyTrain's cache, logs, and history stay together. The environment can live in that
directory or elsewhere. For development or source customization, clone
[`cdswindell/PyCab-Qt`](https://github.com/cdswindell/PyCab-Qt) and use the Python
scripts in `cli/` from the checkout root; installing the PyCab package is unnecessary.
The [installation guide](INSTALLATION.md) gives both complete procedures and
explains how to start the GUI automatically on a Pi.

For Steam Deck, use the released Flatpak installer rather than a Python virtual
environment. Follow the [Steam Deck installation and update steps](INSTALLATION.md#steam-deck-and-flatpak).
Bundles and installers are published by
[PyCab-Flatpak](https://github.com/cdswindell/PyCab-Flatpak/releases/latest).

## Launch

`pycab-qt` starts the cab; `pycontrols` starts layout controls. Use `-help` for
options, `-deck` for two cabs, `-client` for discovery, `-server IP` for a specific
PyTrain server, or `-base [IP]` for direct Base3 operation. `pycab` remains Tk.

`pyroutes-qt` opens the existing Qt Routes roster and Route Builder in its own
window; `pylcs-qt` opens the Qt LCS module configuration and My Modules interface.
These commands retain the PyTrain Tk commands `pyroutes`, `lcs`, and `pylcs`.
Both Qt utilities accept the same connection, logging, and serial options as the
Cab, including `-client`, `-server IP`, `-base [IP]`, `-ser2`, `-port`,
`-baudrate`, `-debug`, and `-echo`. Display dimensions are automatic, with
optional `-width`, `-height`, `-scale-by`, `-row-height small|large`,
`-full-screen`, and `-windowed` overrides. They use the current working directory
for runtime files and the same synchronization, restart, and shutdown lifecycle.
They do not require a `buttons.py` file. Use `-help` for all utility options.

In a PyTrain buttons.py file, import `QtCabGui` from `pytrain_ui.qt.gui`, or
`QtControlsGui` from `pytrain_ui.qt.controls_gui`, and construct one GUI against
the existing runtime. PyTrain runs its event loop on the main thread after the
buttons script loads. Do not call a standalone CLI launcher from buttons.py.

Custom `buttons.py` code can also observe a directly launched cab with
`pycab-qt -buttons_file buttons.py`. The shared `from pytrain_ui import
cab_selection` object provides atomic polling and independent callback
subscriptions. See [selection polling and callbacks](../SELECTION_API.md).

`make_pycab` opens the launcher configuration GUI. Run it from the application
working directory, or run `python cli/make_pycab.py` from a source checkout.
Choose the connection and interface, enable desktop autostart on the **Startup**
tab if desired, then press **Install launcher**. See the
[step-by-step setup guide](INSTALLATION.md#configure-a-launcher-with-make_pycab)
for all choices, command-line configuration, generated files, and Pi boot setup.

## Maintenance

In server mode, Maintenance Scope selects **All** and disables both scope selectors:
server maintenance applies to the entire layout. In client mode, **Local** targets
all instances on that device; **All** targets the server and connected clients.
Restart retains the original application and arguments, with the current Logging
and Debugging settings.

**Update PyCab** displays a background availability check labeled **This device**.
The check uses the source checkout's configured upstream, the installed package
variant on PyPI, or the Flatpak host release. Results are cached for five minutes
and refreshed while the management panel is visible. Offline checks report that
availability is unknown. Native source/package installations keep their update
button available regardless of this local indication.

Inside Flatpak, the button reads **Update Available**. With **Local** scope it is
enabled only after GitHub reports a newer complete Flatpak release; checking,
current, and unavailable states leave it disabled. **All** scope remains available
because this device cannot determine whether other nodes need updates. Flatpak
updates request a verified installation through the host launcher, then relaunch
PyCab; they do not run pip inside the sandbox.

Source updates pull the PyCab checkout with `--ff-only`, then install its matching
`requirements.txt` or `requirements-nogpio.txt` using the running Python interpreter.
Package updates upgrade the installed PyCab variant. Both install a newer core
PyTrain when the declared dependency requires it. OS upgrade behavior is unchanged.

## Development and release

For a source installation, follow the [GitHub checkout procedure](INSTALLATION.md#install-from-github).
Install `tests/requirements.txt` in the development environment to run the checks.
Source launches use the Python scripts in `cli/` from the checkout root; package
installations use the commands installed by `pyproject.toml`.

CI builds and installs the no-GPIO GUI wheel against the released core dependency declared in `pyproject.toml`.
`tox -p` and routine GitHub checks run the same selection: unit tests on Python
3.11–3.14, Ruff, and eleven representative native GUI smoke scenarios on Python 3.13.
The smoke scenarios cover startup, shared button input, Pi-sized layout controls,
and server/client maintenance scope. Local and GitHub smoke checks use four
pytest workers, with tests from each file kept together. Both use the no-GPIO
wheel and offscreen software rendering for GUI checks. Tox requires all four
interpreters so a missing version cannot silently skip a required check. Initial environment setup takes
longer than subsequent runs.

`pytest` alone runs unit tests. `tox -e qt-smoke` runs just the routine GUI checks;
`tox -e qt-gui` runs the complete functional native GUI suite with twelve workers.
Use `tox -e qt-gui -- -n 4` to choose another worker count, or `-n 0` for a
sequential run. GitHub runs the same functional GUI selection with four workers.
Performance measurements run separately: use `tox -e qt-performance` locally or
the manual **Qt responsiveness diagnostics** workflow on GitHub. The workflow
accepts a source branch, tag, or commit and preserves its log and JUnit report,
including failed measurements. These diagnostics do not block package or Flatpak
publication. The existing composite benchmark is retained while its measurement
is redesigned; its loop interval is not a direct measure of an uninterrupted UI
freeze. Release checks require all unit tests and the complete functional GUI suite. To request it on GitHub without publishing anything, run the **Qt package
checks** workflow manually with **full_gui** enabled, or use
`gh workflow run test.yml -f full_gui=true`. The optional **gui_filter** input
accepts the same test-name expression as `tox -e qt-gui -- -k EXPRESSION` for
targeted diagnostics on Python 3.13; release checks leave it empty and run the
complete functional suite with the full Python matrix. Manual runs can also set **qt_version**
to compare a specific PySide6 release; ordinary and release checks use the package's
declared dependencies without that override.
The complete suite contains real hold
and double-tap timing checks and takes substantially longer than the smoke suite.

Version tags build both GUI distributions; publishing uses the protected `pypi`
environment and PyPI trusted publishers for both project names. After successful
publication, stable GUI releases dispatch the Flatpak rebuild. Hardware acceptance remains required for supported devices.

Controller input, profiles, help labels, mappings, and their unit tests live here
under pytrain_ui.controls and tests/controls. scripts/deckinfo.py diagnoses SDL
controller events using the installed package. The Tk Steam Deck UI is retired.

## For Developers

Start with the [PyCab and PyControls architecture guide](../pycab-qt/QT_ARCHITECTURE.md)
for package boundaries, entry points, Qt's event loop, threads, shared interface
components, and testing. PyCab uses Python/PySide6 controllers and Qt Quick
interfaces written in QML, backed by the PyTrain runtime.

Qt is a framework for graphical applications across desktop and embedded
platforms. The [official Qt introduction](https://doc.qt.io/qt-6/qt-intro.html)
explains its concepts and tools; [Qt for Python](https://doc.qt.io/qtforpython-6/)
describes PySide6, the Python bindings for Qt 6. The
[installation guide's developer appendix](INSTALLATION.md#for-developers)
connects these technologies to this project.
