<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Release decisions

PR #27 was merged into PyLegacy master at
`ce63989200d3de7f194c753884f2649b2063e5d9`. The pre-migration master remains
archived at `archive/pre-pycab-qt`.

The user selected core **2.17.0**, with the annotated tag message
**Pre Qt build prep**. Both core variants must build successfully and be available
before the initial PyCab-Qt push. PyCab-Qt requires the matching core variant at
`>=2.17.0,<3`; CI installs the released package through the GUI wheel dependency.

The first GUI release version remains undecided. Its SCM fallback of 0.1.0 is a
development build value, not authorization for a GUI release tag or publication.
The earlier 2.16.8 core / 0.1.0 GUI artifacts remain historical validation fixtures.

Before GUI publication, configure trusted publishing for both GUI distributions,
complete platform acceptance, and reconcile the Flatpak release gate and locks.
The initial source push does not tag or publish GUI or Flatpak packages.
