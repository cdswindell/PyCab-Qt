#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Observe individual queue admissions and their actual completion callbacks."""

from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Event


@dataclass
class RecordedDelivery:
    request: object
    completed: Event = field(default_factory=Event)
    completion_count: int = 0
    error_type: str | None = None
    callback_error_type: str | None = None


class DeliveryRecorder:
    """Wrap a sender without replacing its worker, ordering, or error behavior."""

    def __init__(self, submit: Callable[..., None]):
        self._submit = submit
        self.admitted: list[RecordedDelivery] = []

    def submit(self, request, *, on_complete=None, **kwargs):
        record = RecordedDelivery(request)
        self.admitted.append(record)

        def completed(error):
            record.completion_count += 1
            record.error_type = None if error is None else type(error).__name__
            try:
                if on_complete is not None:
                    on_complete(error)
            except BaseException as callback_error:
                # Record primitive diagnostics; never retain a traceback owning Qt objects.
                record.callback_error_type = type(callback_error).__name__
                raise
            finally:
                record.completed.set()

        self._submit(request, on_complete=completed, **kwargs)
