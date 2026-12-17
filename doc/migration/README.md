<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# PyCab-Qt extraction ledger

Source Qt merge: `497bf9f9d9395e149d3588382d55a36a1ce617d1`.
Destination master: `78325d1fea705b90029324aeffab45c0262b3fdd`.
The original `qt-ui-rearchitecture` branch is retained. PR #27 is merged into master at ce63989200d3de7f194c753884f2649b2063e5d9.

`file-dispositions.json` records each original delta and its source. The core PR
includes all shared runtime/protocol/state fixes, registry definitions, matching retained Tk
consumers, shared domain models, and corresponding regressions. Qt source,
Qt tests and presentation documentation are extracted to PyCab-Qt. The checkout
`cli/pytrain.py` sys.path workaround is omitted. Tk make_gui retains the Pi launch forms; its retired Deck aliases are rejected.
PyCab-Qt owns handheld input, Qt configuration, and Qt launch generation.

Shared APIs now live under `pytrain.accessories` and `pytrain.controls`. Legacy accessory/model
imports remain compatible. Qt resolves accessory configuration from registry
metadata without loading Tk classes. Shared images/fonts remain packaged by core.

The no-GPIO distribution is renamed to `pytrain-ogr-nogpio`, with hardware and
GuiZero dependencies excluded. Install only one core variant in an environment.
Core tag releases no longer dispatch Flatpak releases; PyCab-Qt owns that trigger.

Run `tox -p` or `pytest` for the default suite. Run `tox -e tk-gui` or
`pytest --tk-gui tests/gui` for Tk tests. Shared models remain in the default suite
under `tests/controls`. Qt tests are owned by the new repository.

Python 3.11–3.14 is the compatibility target. Local verification does not substitute
for hardware/platform acceptance. Preserve accessory configuration and custom
engine images in the cache; no destructive cache/settings migration is performed.

Tk-specific CLI tests also require --tk-gui. The original Qt implementation
remains on qt-ui-rearchitecture; this PR adds no pytrain_ui namespace.
The GUI host can preserve its exact interpreter/module launch through
set_gui_restart_command. Local native GUI Update targets the GUI package;
Flatpak Update remains owned by the host launcher.

Current validation results and test-file hashes are recorded in validation.json.

Both core variants built and published as 2.17.0, tagged with the annotation
Pre Qt build prep. The hold condition for the initial PyCab-Qt source push is
satisfied. Qt requires its matching released core variant at >=2.17.0,<3.
The Qt unit suite passes against the published no-GPIO core. Earlier prospective
2.16.8/0.1.0 artifact results remain historical validation records.
The GUI release version is still undecided; source publication does not release
GUI or Flatpak packages. See RELEASE_DECISIONS.md and validation.json.

The Tk Steam Deck interface and Controls help panel are retired. Controller input,
profiles, bindings, help labels, their four regression modules, and deckinfo.py move
to PyCab-Qt. The retained Tk accessory keypad and Qt mappings share only five
neutral panel identifiers in pytrain.controls.panel_types. PyTrain no longer
requires pygame. Its generic no-GPIO builder and packaging regressions remain in
core as scripts/build_nogpio.py and tests/test_nogpio_packaging.py.

Before merging, master was archived at tag archive/pre-pycab-qt (78325d1).
The release workflow was disabled during that push and then restored.
The root cli/pytrain.py remains byte-for-byte identical to master.
