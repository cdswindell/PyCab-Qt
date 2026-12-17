<!--
PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.

Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>

SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
SPDX-License-Identifier: LGPL-3.0-only
-->

# Guide figures and screen examples

## Contents

- [Captures](#captures)
- [Illustrative mockups](#illustrative-mockups)
- [Glossary](#glossary)
- [Index](#index)

## Captures

`pycab-controls.png` and `pycab-roster.png` are real 720 × 1280 Qt captures
from source `1db2c8d`, showing the same example railroad. Canadian National
ET44AC (ID 1) is moving forward at speed 45, Acela (ID 5) is in reverse at 32,
and the Strasburg switcher (ID 31) is moving forward at 18. Those three roster
rows have the application's active green background and speed/direction text.
The operating screen selects ID 1 and shows IDs 31 and 5 in Active Engines,
with matching speeds and directions. Other roster engines are stopped.

The operating screen uses the bundled generic diesel illustration, rather than
a verified photograph of the example locomotive. Capture verifies actual
controller state, image readiness, and stable painted geometry. Railroad sends
and saved-selection writes are intercepted; preferences and sample records are
isolated. No locomotive command is delivered.

The Engine roster has no Options tab; the guide describes row-height Options
only for the applicable Switch, Route, Accessory, and My LCS Modules screens.

`make-pycab-setup.png` and `make-pycab-panels.png` were captured from the current
setup widgets at 800 × 480 with sample defaults and touch mode selected. The
capture used an offscreen renderer and Fusion widget style, with launcher
loading and running-application detection replaced by inert sample values.
No launcher was installed, program launched, or railroad command sent. The form
and its scrolling behavior are real; system styling can differ on the Pi.

`pycontrols-screenshot.png`, `pycontrols-switches-screenshot.png`,
`pycontrols-routes-screenshot.png`, `pycab-accessory-screenshot.png`,
`pylcs-screenshot.png`, and `pyroutes-screenshot.png` are captures of the real application windows from
source `403e838`, with isolated example records and preferences. PyControls
shows its Track Power, Switches, and Routes panels at 800 × 480, with
50-pixel tiles, four-pixel gaps, and two columns. The PyCab operating-accessory
capture uses a 720 × 1280 window and a registry-configured milk loader.
PyLCS and PyRoutes use 960 × 720 windows. The captures use
the current QML and production controllers with an offscreen software renderer.
Command delivery is blocked, and no railroad equipment or server is contacted.
System fonts and window decorations can differ on the Pi, Mac, and Windows.

`pyroutes-builder-screenshot.png` is a 960 × 720 capture of the real standalone
Route Builder from source `151b168`, using the same isolated capture setup.
Its four elements are three switches (1 Thru, 2 Out Left, and 4 Thru), followed
by subroute 6, Roundhouse to Service Track. All four elements, editing controls,
Save/Cancel, and the application's All Stop header are visible. No route is
saved or sent to the railroad during capture.

`pylcs-sensor-screenshot.png` and `pylcs-asc2-screenshot.png` are real
720 × 1280 configuration-window captures from source `1aba195`. The SensorTrack
example selects Begin Run/End Run at ID 50; the ASC2 example selects switch
pulse mode at IDs 21–24. Bundled module photographs are resolved directly from
the installed PyTrain resources. Preferences and layout records are isolated,
and configuration command delivery is blocked. No physical module is programmed.

The SensorTrack configuration capture waits for settled, painted layout after
its module image loads. A real wheel event activates the Qt style's auto-hiding
scrollbar before capture, so its overflow thumb is visible. The scrollbar is
part of the application rendering; it is not drawn onto the saved image.

The README's thumbnails open [screenshot pages](../screenshots/pycab-engine-controls.md)
with return links to the README and the relevant operating guide.

The portrait PyCab engine and operating-accessory captures use the Pi
presentation. A temporary copy of production QML selects its Linux platform
predicates, following the [screenshot reference](../pycab-qt/SCREENSHOTS.md).
The Mac-only developer preview footer is absent. Production QML and image
pixels are not edited, and no image is cropped to hide interface controls.

## Illustrative mockups

The SVG files are original schematic illustrations of current controls, labels,
and demonstrated arrangements. They use fictional railroad data and identify
themselves as **ILLUSTRATIVE MOCKUP**. They are static pictures, not operating
controls, measured screenshots, or physical-display acceptance results.

PyControls' 800 × 480 Track Power mockup illustrates compact tiles in two
columns with filters hidden. The Route Builder figure shows the editor
panel alone; the application's emergency header is outside that detail view.

## Glossary

- **Capture:** an image drawn by the application with sample data.
- **Mockup:** an explanatory drawing, rather than an exact rendering measurement.
- **Offscreen renderer:** a software drawing path used to create an image without operating a physical display.

## Index

[Capture provenance](#captures) · [Mockups](#illustrative-mockups) ·
[Physical-display limits](#illustrative-mockups)
