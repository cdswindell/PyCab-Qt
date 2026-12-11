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
`pytrain-ogr>=2.17.2,<=3`; the no-GPIO GUI requires `pytrain-ogr-nogpio>=2.17.2,<=3`.
The GUI release version remains undecided; its 0.1.0 fallback is for development
builds, and pushing this repository does not publish a GUI release. The initial
push follows successful builds and availability of both core 2.17.0 packages.


## Launch

`pycab-qt` starts the cab; `pycontrols` starts layout controls. Use `-help` for
options, `-deck` for two cabs, `-client` for discovery, `-server IP` for a specific
PyTrain server, or `-base [IP]` for direct Base3 operation. `pycab` remains Tk.

`pyroutes-qt` opens the existing Qt Routes roster and Route Builder in its own
window; `lcs-qt` opens the Qt LCS module configuration and My Modules interface.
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

`make_pycab` opens the connection/layout and desktop/autostart configuration tool.
Run it from the directory that should own the cache, logs, history, and other runtime
files. This is the repository root for source use, or your chosen application directory
for a PyPI installation. The virtual environment may live elsewhere. The tool captures
the current directory and defaults to the Python interpreter running it.

Choose **PyTrain Client** (optional server IP) or **PyTrain Server** (optional Base 3
IP and LCS SER2 connection). Blank IP addresses select discovery. For Cab, select an
initial scope: Route, Accessory, Switch, Engine, or Train. For Engine/Train, choose
a startup behavior: **Remember last selection**, **Open roster**, or
**Open a specified ID**. Engine and Train remember their last targets separately;
remembering uses the selected scope. A missing or deleted target opens that scope's
roster. Other scopes always open their roster. The generated command uses `-scope NAME`,
`-startup remember|roster|target`, and a positional ID only for specified-ID startup.
Cab and Layout controls use automatic display sizing, with optional width/height overrides.
macOS retains its existing default sizes. Advanced options include a custom buttons.py,
logging, environment overrides, and a Linux DISPLAY fallback that preserves existing
X11/Wayland session settings.

Preview or test the launch before installation. **Install launcher** writes `~/launch_pycab.bash` and
`.pycab-launch.json` in the captured working directory. The same home-directory script
runs manually or through optional Linux desktop-login autostart. Select that option
on the **Startup** tab before pressing **Install launcher**; the result explicitly
reports whether desktop autostart is enabled. It invokes the selected
Python directly, without activation, and keeps output on stdout and stderr. Generated files receive dated backups. Removal preserves
runtime data, custom Python files, and backups. Steam Deck installation is handled by
PyCab-Flatpak, outside this tool.

On Raspberry Pi, the configuration tool opens maximized with larger text, touch-sized
controls, and scrollable forms. Tap an editable field to open a numeric keypad, IP
keypad, or text keyboard. Done validates and applies the entry; Cancel preserves it.
**Remove launcher** removes generated launcher integration while preserving runtime data.
Ctrl+C closes it, including during an environment check,
without saving a pending launcher or leaving the diagnostic process running.

## Maintenance

In server mode, Maintenance Scope selects **All** and disables both scope selectors:
server maintenance applies to the entire layout. In client mode, **Local** targets
all instances on that device; **All** targets the server and connected clients.
Restart retains the original application and arguments, with the current Logging
and Debugging settings.

**Update PyCab** displays a background availability check labeled **This device**.
The check uses the source checkout's configured upstream, the installed package
variant on PyPI, or the Flatpak host release. Results are cached for five minutes
and refreshed when the management panel is opened again. Offline checks report
that availability is unknown. This local indication never disables the update
button or claims that other nodes are current.

Source updates pull the PyCab checkout with `--ff-only`, then install its matching
`requirements.txt` or `requirements-nogpio.txt` using the running Python interpreter.
Package updates upgrade the installed PyCab variant. Both install a newer core
PyTrain when the declared dependency requires it. OS upgrade behavior is unchanged.

## Development and release

The source launchers do not require a PyCab package installation. From the
checkout on macOS, Steam Deck, or another system without GPIO:

```sh
../bin/python -m pip install -r requirements-nogpio.txt -r tests/requirements.txt
../bin/python cli/pycab-qt.py -client
../bin/python cli/pycontrols.py -client
../bin/python cli/pyroutes-qt.py -client
../bin/python cli/lcs-qt.py -client
../bin/python cli/make_pycab.py
```

On a Raspberry Pi with GPIO, use `requirements.txt` instead. Each requirements
file includes its matching core package; install only one variant per environment.
Both include `requirements-common.txt` for the shared Qt, controller, image, and
packaging dependencies. Each variant adds exactly one core package; including one
variant file from the other would install both core distributions.

These Python entry points follow PyTrain's `cli/pytrain.py` form and use the
interpreter you invoke. With your environment activated, `python cli/pycab-qt.py`
and `python cli/pycontrols.py` also work. `python cli/make_pycab.py` opens the Qt
configuration tool available as `make_pycab` in an installed package. Run these source
launchers from the checkout root. They import through `src.pytrain_ui` without patching
`sys.path` or requiring a PyCab package/editable installation. Direct script invocation
restarts the same interpreter in module mode to establish the normal checkout import
context; application arguments and exit status are preserved. You can also use
`python -m cli.pycab-qt`, `python -m cli.pycontrols`, or `python -m cli.make_pycab`.

The launcher configuration tool also supports terminal operation, without opening
a GUI. It always uses the invoking Python interpreter and current working directory,
even when reusing a saved launch profile. Run without arguments for the GUI, or use:

```sh
python cli/make_pycab.py -cli                 # Preview without writing files
python cli/make_pycab.py -install -connection client
python cli/make_pycab.py -install -connection server -address 192.168.1.100
python cli/make_pycab.py -remove
python cli/make_pycab.py -help
```

On Linux, add `-autostart` when installing to enable desktop startup. Other useful
options include `-interface controls`, `-scope train -tmcc-id 41`, and `-defaults`
to ignore saved choices. Installed packages provide the same options through
`make_pycab` without the source-script prefix. Preview, install, and removal share
the GUI's validation and generated files; runtime data is preserved on removal.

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
`tox -e qt-gui` runs the complete native GUI suite with twelve workers.
Use `tox -e qt-gui -- -n 4` to choose another worker count, or `-n 0` for a
sequential run. GitHub runs functional GUI scenarios with four workers, then
runs the latency measurement alone so other GUI processes cannot distort its
250 ms event-loop limit. The complete selection is the same locally and on GitHub.
Use `tox -e qt-gui -- -m qt_performance -n 0` for that isolated measurement locally.
Release checks always require the complete suite. To request it on GitHub without publishing anything, run the **Qt package
checks** workflow manually with **full_gui** enabled, or use
`gh workflow run test.yml -f full_gui=true`. The optional **gui_filter** input
accepts the same test-name expression as `tox -e qt-gui -- -k EXPRESSION` for
targeted diagnostics on Python 3.13; release checks leave it empty and run the
complete suite with the full Python matrix. Manual runs can also set **qt_version**
to compare a specific PySide6 release; ordinary and release checks use the package's
declared dependencies without that override.
The complete suite contains real hold
and double-tap timing checks and takes substantially longer than the smoke suite.

Version tags build both GUI distributions; publishing uses the protected `pypi`
environment and PyPI trusted publishers for both project names. After successful
publication, stable GUI releases dispatch the Flatpak rebuild. No release is
published as part of extracting this source. Hardware acceptance remains required.

Controller input, profiles, help labels, mappings, and their unit tests live here
under pytrain_ui.controls and tests/controls. scripts/deckinfo.py diagnoses SDL
controller events using the installed package. The Tk Steam Deck UI is retired.
