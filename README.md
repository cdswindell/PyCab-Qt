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

PyTrain 2.17.0 is the minimum supported core release. The Pi GUI requires
`pytrain-ogr>=2.17.0,<3`; the no-GPIO GUI requires `pytrain-ogr-nogpio>=2.17.0,<3`.
The GUI release version remains undecided; its 0.1.0 fallback is for development
builds, and pushing this repository does not publish a GUI release. The initial
push follows successful builds and availability of both core 2.17.0 packages.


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

The source launchers do not require a PyCab package installation. From the
checkout on macOS, Steam Deck, or another system without GPIO:

```sh
../bin/python -m pip install -r requirements-nogpio.txt -r tests/requirements.txt
../bin/python cli/pycab-qt.py -client
../bin/python cli/pycontrols.py -client
```

On a Raspberry Pi with GPIO, use `requirements.txt` instead. Each requirements
file includes its matching core package; install only one variant per environment.
Both include the Qt, controller, and image dependencies.

These Python entry points follow PyTrain's `cli/pytrain.py` form and use the
interpreter you invoke. With your environment activated, `python cli/pycab-qt.py`
and `python cli/pycontrols.py` also work. Both load this checkout's `src` directory,
accept the installed commands' options, and can be launched by absolute path from
another directory. No PyCab package or editable install is needed.

CI builds and installs the no-GPIO GUI wheel against released core 2.17.0.
`pytest` runs unit tests; `pytest -o addopts= -m qt_gui` runs native scenarios.
CI targets Python 3.11–3.14.

Version tags build both GUI distributions; publishing uses the protected `pypi`
environment and PyPI trusted publishers for both project names. After successful
publication, stable GUI releases dispatch the Flatpak rebuild. No release is
published as part of extracting this source. Hardware acceptance remains required.

Controller input, profiles, help labels, mappings, and their unit tests live here
under pytrain_ui.controls and tests/controls. scripts/deckinfo.py diagnoses SDL
controller events using the installed package. The Tk Steam Deck UI is retired.
