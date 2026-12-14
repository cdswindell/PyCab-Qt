# PyCab-Qt: a touchscreen throttle and control panels for your railroad

PyCab-Qt puts train operation and layout controls on a Raspberry Pi touchscreen.
It uses PyTrain to communicate with your **Lionel Base 3** and supported
**Lionel Layout Control System (LCS) modules**. With Python installed, these
programs also run on Macs and Windows PCs, including desktops, laptops, and
Windows tablets, for layout control and monitoring.

For Mac and Windows installation, see [Other computers](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md#other-computers).

## Contents

- [Choose a program](#choose-a-program)
- [Get running on a Raspberry Pi](#get-running-on-a-raspberry-pi)
- [Documentation](#documentation)
- [For contributors](#for-contributors)
- [Glossary](#glossary)
- [Index](#index)

## Choose a program

| I want to… | Use | Read and do this |
| --- | --- | --- |
| Operate engines, trains, switches, accessories, and routes from one screen | **PyCab** (`pycab-qt`) | [Install](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md), [configure its launcher](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/MAKE_PYCAB.md#configure-pycab), then follow the [PyCab guide](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCAB.md). |
| Watch layout status and reach switches, track power, and other controls quickly | **PyControls** (`pycontrols`) | [Install](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md), [choose your control panels](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/MAKE_PYCAB.md#configure-pycontrols), then follow the [PyControls guide](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCONTROLS.md). |
| Set up supported Lionel LCS modules and inspect the modules found on my layout | **PyLCS** (`pylcs-qt`) | [Install](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md), then follow the [PyLCS guide](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYLCS.md). |
| Build, edit, and align routes without opening PyCab | **PyRoutes** (`pyroutes-qt`) | [Install](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md), then follow the [PyRoutes guide](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYROUTES.md). |

## Get running on a Raspberry Pi

A [Raspberry Pi](https://www.raspberrypi.com/products/raspberry-pi-5/) is a small,
**single-board computer**: a computer built on one circuit board. Connected to a
screen, it can serve as a dedicated controller for your railroad.

<a href="https://www.raspberrypi.com/products/raspberry-pi-5/">
  <img src="https://assets.raspberrypi.com/static/c671804c05a51efc4e3c2a1bdcbafbcf/e58b5/raspberry-pi-5.png" alt="Raspberry Pi 5 single-board computer, showing its circuit board and connectors" width="360">
</a>

*Raspberry Pi 5. Product photograph from [Raspberry Pi](https://www.raspberrypi.com/products/raspberry-pi-5/).*

Use a Raspberry Pi 5 running **Raspberry Pi OS Trixie (64-bit) with Desktop** and
a working network connection. An **operating system** is the main software that
runs a computer or mobile device, such as Windows, macOS, or iOS. **Trixie** is
the release name of the Raspberry Pi operating system used in this guide;
**64-bit** identifies the operating-system version to choose.

**With Desktop** means it includes a familiar screen with windows, menus, and
icons. These programs use that desktop to display their controls. Choose this
edition from the [official Raspberry Pi OS downloads](https://www.raspberrypi.com/software/operating-systems/).

The preferred installation is the released PyPI package in its own Python
virtual environment. The
[installation guide](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md) explains those terms, lists the packages
needed on the Pi, and gives copyable commands. It also documents installation
from GitHub for people who want to work with the source.

Keep the software, its Python environment, and your railroad's saved data in
organized folders under `~/Railroad`. After installation, run `make_pycab` from
the intended data folder. It creates a launcher for **either PyCab or
PyControls**, with an optional desktop shortcut and automatic start at desktop
sign-in. The [make_pycab guide](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/MAKE_PYCAB.md) walks through the choices.
PyLCS and PyRoutes use their own commands; they do not require a launcher made
by that tool.

## Documentation

| Guide | What you will find |
| --- | --- |
| [Installation](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md) | Prepare the Pi, install a package or source checkout, connect to a PyTrain Server or directly to your Lionel equipment, update, and troubleshoot startup. |
| [PyCab](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCAB.md) | Select equipment, drive, use sound and lighting controls, operate accessories, and manage the connection. |
| [PyControls](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCONTROLS.md) | Choose panels, operate compact tiles, adjust text size, and use motors, operating accessories, and Launch Pad. |
| [PyLCS](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYLCS.md) | Find Lionel LCS modules, choose modes and addresses, review assignments, and configure a module. |
| [PyRoutes](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYROUTES.md) | Find and align routes, build a route, and save or discard edits. |
| [Make Pycab](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/MAKE_PYCAB.md) | Set up PyCab or PyControls to launch automatically when you power up your Raspberry Pi. |

Each guide has a table of contents, a glossary, and a topic index. Screen examples
use demonstration names and addresses. The [older user documents](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/deprecated/README.md)
are retained for reference; use the guides above for current instructions.

## For contributors

Start with [Qt and PySide explained](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/QT_PYSIDE.md), then the
[PyCab and PyControls architecture](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/pycab-qt/QT_ARCHITECTURE.md).
The architecture describes the Python controllers, QML screens, PyTrain boundary,
event loop, and testing. [Linux soak testing](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/ci/LINUX_SOAK.md),
[controller input](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/pycab-qt/WORKSPACE_INPUT.md), and the
[selection API](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/SELECTION_API.md) remain active technical references.

The installed commands are `pycab-qt`, `pycontrols`, `pylcs-qt`, `pyroutes-qt`, and
`make_pycab`. The older `pycab`, `pylcs`, `lcs`, and `pyroutes` commands belong to
the separate legacy Tk interfaces. Use the Qt command names when following these guides.

## Glossary

- **Controller:** a device or screen used to operate equipment on your railroad.
- **LCS:** Lionel's Layout Control System; its modules connect layout devices to commands.
- **Power district:** a separately switched section of track; see [Track Power and the Lionel LCS BPC2 module](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCONTROLS.md#track-power-and-power-districts).
- **PyTrain Client:** a device that operates through an existing PyTrain Server.
- **PyTrain Server:** the device connected to the Lionel Base 3 and, where used, the Lionel LCS SER2 module.
- **Virtual environment:** a private collection of Python software for this installation.

## Index

[Accessories](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCAB.md#accessories) · [Automatic startup](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/MAKE_PYCAB.md#desktop-shortcut-and-automatic-startup) ·
[Installation](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md) · [Launchers](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/MAKE_PYCAB.md) ·
[Lionel LCS modules](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYLCS.md) · [Power districts](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCONTROLS.md#track-power-and-power-districts) ·
[Routes](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYROUTES.md) · [Text size](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/PYCONTROLS.md#make-the-display-fit) ·
[Troubleshooting](https://github.com/cdswindell/PyCab-Qt/blob/master/doc/INSTALLATION.md#troubleshooting)
