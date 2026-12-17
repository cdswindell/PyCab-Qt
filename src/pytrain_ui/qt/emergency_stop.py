#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Application-wide cancellation of queued delivery and active GUI gestures."""

from PySide6.QtCore import QObject, Signal

from .command_sender import CommandDeliveryGroup


class EmergencyStopController(QObject):
    stopped = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.delivery_group = CommandDeliveryGroup(on_halt=self.stopped.emit)
