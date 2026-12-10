# PyCab-Qt

Qt cab and layout controls extracted from cdswindell/PyLegacy at
`497bf9f9d9395e149d3588382d55a36a1ce617d1`. See [migration ledger](doc/migration/file-dispositions.json)
and the [GUI manual](doc/pycab-qt/README.md). Source and assets retain their LGPL
notices and documented provenance.

## Installation

Python 3.11–3.14 is the supported target. On a Raspberry Pi with GPIO, install
`pycab-qt`, which requires `pytrain-ogr`. On a Steam Deck or another device without
GPIO, install `pycab-qt-nogpio`, which requires `pytrain-ogr-nogpio`. Install only
one GUI variant and one matching core variant per environment; they supply the
same Python namespaces and executable names.

The first release requires the accepted core migration release; older published
core versions are insufficient. PyTrain and PyCab-Qt 3.0.0 are under consideration.
The current 2.16.8/0.1.0 build values are local fixtures and must be reconciled with
the dependency range before any release. This repository push is held until
PR #27 is merged and the first new PyTrain package builds from that merge are complete.

## Launch

`pycab-qt` starts the cab; `pycontrols` starts layout controls. Use `-help` for
options, `-deck` for two cabs, `-client` for discovery, `-server IP` for a specific
PyTrain server, or `-base [IP]` for direct Base3 operation. `pycab` remains Tk.

In a PyTrain buttons.py file, import `QtCabGui` from `pytrain_ui.qt.gui`, or
`QtControlsGui` from `pytrain_ui.qt.controls_gui`, and construct one GUI against
the existing runtime. PyTrain runs its event loop on the main thread after the
buttons script loads. Do not call a standalone CLI launcher from buttons.py.

`make_pycab` opens the connection/layout and desktop/autostart configuration tool.
It previews a quoted launcher, installs backups before replacing its own files,
and removes only its own generated files. Configuration and custom engine images
remain in the PyTrain cache. No user cache is deleted during installation.

## Development and release

Install the matching core PR wheel first, then `pip install --no-deps -e .` and
install requirements.txt and tests/requirements.txt. `pytest` runs Qt unit tests;
`pytest -o addopts= -m qt_gui` runs native scenarios. CI targets Python 3.11–3.14.

Version tags build both GUI distributions; publishing uses the protected `pypi`
environment and PyPI trusted publishers for both project names. After successful
publication, stable GUI releases dispatch the Flatpak rebuild. No release is
published as part of extracting this source. Hardware acceptance remains required.

Controller input, profiles, help labels, mappings, and their unit tests live here
under pytrain_ui.controls and tests/controls. scripts/deckinfo.py diagnoses SDL
controller events using the installed package. The Tk Steam Deck UI is retired.
