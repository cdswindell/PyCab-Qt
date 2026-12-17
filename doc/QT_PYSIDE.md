<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Qt and PySide: what makes the screens work

You do not need to learn Qt or Python to operate PyCab. This short reference is
for readers who want to understand the names used in the technical documents.

## Contents

- [The pieces](#the-pieces)
- [What installation provides](#what-installation-provides)
- [Where to read more](#where-to-read-more)
- [Glossary](#glossary)
- [Index](#index)

## The pieces

**Qt** is a toolkit for building graphical applications on desktop computers and
small systems such as the Raspberry Pi. **PySide6**, also called **Qt for Python**,
lets Python programs use Qt 6. **Qt Quick** draws the touchscreen interface;
**QML** describes its controls and arrangement. The official
[Qt introduction](https://doc.qt.io/qt-6/qt-intro.html) and
[Qt for Python introduction](https://doc.qt.io/qtforpython-6/)
explain these technologies.

In this project, QML supplies the visible cab and layout controls. Python
controllers connect those controls to **PyTrain**, which handles the railroad's
equipment and communicates with the **Lionel Base 3** and supported **Lionel LCS
modules**. `make_pycab` uses Qt's desktop-style widgets for its setup forms.

## What installation provides

The PyCab package declares its PySide6 dependency, so the installation command
installs it. The PySide6 wheels include their matching Qt libraries; installing
Qt's development tools is not a normal operating step.
[Qt's installation guide](https://doc.qt.io/qtforpython-6/gettingstarted.html)
describes this packaging.

The operating system still supplies display and graphics libraries. Follow the
[Raspberry Pi installation guide](INSTALLATION.md#prepare-the-pi) for those
packages. Do not combine unrelated system Python and private-environment
installations to solve a display problem.

## Where to read more

- [Architecture](pycab-qt/QT_ARCHITECTURE.md): how the programs are organized,
  including threads, state updates, and shared controls.
- [Installation](INSTALLATION.md): the practical setup instructions.
- [PyCab](PYCAB.md) and [PyControls](PYCONTROLS.md): operating instructions.

## Glossary

- **Controller:** Python code that connects a screen action to application behavior.
- **QML:** the language used to describe the Qt Quick screens.
- **Qt Quick:** Qt's technology for drawing these interactive screens.
- **PySide6:** the Python bindings for Qt 6.
- **Wheel:** a ready-to-install Python package, usually including compiled parts.

## Index

[Architecture](#where-to-read-more) · [Controllers](#the-pieces) ·
[Installation](#what-installation-provides) · [PySide6](#the-pieces) ·
[QML](#the-pieces) · [Qt Quick](#the-pieces)
