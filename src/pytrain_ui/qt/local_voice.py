#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Optional Deck push-to-talk controller; inference and commands stay off Qt."""

from __future__ import annotations

import io
import json
import logging
import sys
import wave
import weakref
import time
from threading import Lock
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QMicrophonePermission,
    QEvent,
    QObject,
    Property,
    QTimer,
    Qt,
    Signal,
    Slot,
)

log = logging.getLogger(__name__)


class AudioBuffer(QObject):
    """Bounded PCM storage, without a Python QIODevice virtual-write callback."""

    overflow = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lock = Lock()
        self._data = bytearray()
        self._failed = False

    def append(self, data):
        data = bytes(data)
        with self._lock:
            if self._failed or len(self._data) + len(data) > 20 * 16000 * 2:
                self._failed = True
                self.overflow.emit()
                return -1
            self._data.extend(data)
        return len(data)

    def take(self):
        with self._lock:
            data = bytes(self._data) if not self._failed else b""
            self._data.clear()
        return data


class AudioCapture(QObject):
    """Drain a Qt-owned input stream; preserve the final bytes before stopping."""

    def __init__(self, source, stream, buffer, parent=None):
        super().__init__(parent)
        self._source = source
        self._stream = stream
        self._buffer = buffer
        self._active = True
        source.setParent(self)
        stream.readyRead.connect(self._drain)
        self._drain()

    @Slot()
    def _drain(self):
        if self._active and self._stream.bytesAvailable() > 0:
            self._buffer.append(bytes(self._stream.readAll()))

    def stop(self):
        if not self._active:
            return
        try:
            self._drain()
        finally:
            self._active = False
            self._source.stop()


class LocalVoiceController(QObject):
    changed = Signal()
    eventReceived = Signal(object)
    focusRequested = Signal()

    def __init__(
        self, config_path=None, runtime=None, monitor=None, parent=None, *, worker_factory=None, capture_factory=None
    ):
        super().__init__(parent)
        self._enabled = config_path is not None
        self._ready = False
        self._recording = False
        self._status = "Voice disabled"
        self._message = ""
        self._active_receipt_id = None
        self._transcript = ""
        self._timing = ""
        self._approval = None
        self._ticket = None
        self._input_owner = None
        self._permission_pending = False
        self._worker = None
        self._capture = None
        self._buffer = None
        self._closed = False
        self._capture_cued = False
        self._capture_started = None
        self._capture_poll = QTimer(self)
        self._capture_poll.setInterval(20)
        self._capture_poll.timeout.connect(self._check_capture)
        self._capture_factory = capture_factory
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(20000)
        self._timer.timeout.connect(self.cancel)
        self.eventReceived.connect(self._event, Qt.ConnectionType.QueuedConnection)
        self._unsubscribe = None
        if not self._enabled:
            return
        if worker_factory is None:
            try:
                with Path(config_path).expanduser().open("rb") as stream:
                    raw = stream.read(8193)
                if len(raw) > 8192:
                    raise ValueError("Configuration is too large")
                settings = json.loads(raw)
                if not isinstance(settings, dict) or settings.get("enabled") is not True:
                    self._enabled = False
                    return
            except (OSError, UnicodeError, ValueError):
                self._status = "Voice configuration could not be read"
                return
        if monitor is not None:
            self._unsubscribe = monitor.subscribe(lambda _: self._selection_changed())
        try:
            if worker_factory is None:
                from pytrain_mcp.pycab_voice import LocalVoiceWorker

                worker_factory = LocalVoiceWorker
            self._status = "Starting local voice…"
            reference = weakref.ref(self)

            def publish(event):
                controller = reference()
                if controller is not None and not controller._closed:
                    controller.eventReceived.emit(event)

            self._worker = worker_factory(config_path, runtime, monitor, publish)
            self._worker.start()
        except Exception:
            log.exception("Unable to start optional local voice")
            self._status = "Voice unavailable; check configuration and optional dependencies"

    @Property(bool, notify=changed)
    def enabled(self):
        return self._enabled

    @Property(bool, notify=changed)
    def ready(self):
        return self._ready and not self._recording and not self._closed and not self._permission_pending

    @Property(bool, notify=changed)
    def recording(self):
        return self._recording

    @Property(str, notify=changed)
    def status(self):
        return self._status

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Property(str, notify=changed)
    def transcript(self):
        return self._transcript

    @Property(str, notify=changed)
    def timing(self):
        return self._timing

    @Property(bool, notify=changed)
    def approvalPending(self):
        return self._approval is not None

    @Slot(object)
    def _event(self, event):
        if self._closed:
            return
        kind = event.get("kind")
        if kind == "focus":
            self.focusRequested.emit()
            self._message = event.get("message", "")
        elif kind == "state":
            self._ready = event.get("ready", False)
            if self._ready:
                self._approval = None
            self._status = event.get("message", "")
            if "recognition_seconds" in event:
                phases = [f"speech {event['recognition_seconds']:.2f}s"]
                if "command_seconds" in event:
                    phases.append(f"command {event['command_seconds']:.2f}s")
                self._timing = " · ".join(phases)
        elif kind == "command_status":
            generation = event.get("command_generation")
            if generation is not None and generation != getattr(self._worker, "command_generation", None):
                return
            receipt_id = event.get("receipt_id")
            if not isinstance(receipt_id, str) or not receipt_id:
                return
            if event.get("initial") is True:
                self._active_receipt_id = receipt_id
            elif receipt_id != self._active_receipt_id:
                return
            self._message = event.get("message", "")
        elif kind == "transcript":
            self._active_receipt_id = None
            self._transcript = event.get("message", "")
            self._message = ""
        elif kind == "approval":
            self._active_receipt_id = None
            self._approval = event["request_id"]
            args = event["arguments"]
            self._message = f"Increase {args.get('scope', 'engine')} {args.get('tmcc_id')} to {args.get('speed')}?"
        else:
            self._active_receipt_id = None
            self._message = event.get("message", "")
        self.changed.emit()

    def _selection_changed(self):
        # Selection callbacks are on Qt; an in-progress capture cannot follow a new target.
        if self._recording:
            self.cancel()
        if self._approval is not None:
            self.decide(False)

    def _audio_capture(self, buffer):
        if self._capture_factory is not None:
            return self._capture_factory(buffer)
        if sys.platform == "darwin":
            from .mac_audio import MacAudioCapture

            return MacAudioCapture(buffer, self, start=False)
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices, QtAudio

        device = QMediaDevices.defaultAudioInput()
        audio_format = QAudioFormat()
        audio_format.setSampleRate(16000)
        audio_format.setChannelCount(1)
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if device.isNull() or not device.isFormatSupported(audio_format):
            raise RuntimeError("Default microphone does not support 16 kHz mono PCM")
        capture = QAudioSource(device, audio_format, self)
        # Pull mode keeps microphone writes inside Qt. Passing a Python QIODevice
        # here can crash in Shiboken's native writeData callback on macOS.
        stream = capture.start()
        if stream is None or capture.error() != QtAudio.Error.NoError:
            capture.stop()
            capture.deleteLater()
            raise RuntimeError("Could not start microphone capture")
        return AudioCapture(capture, stream, buffer, self)

    def _microphone_allowed(self):
        if self._capture_factory is not None or sys.platform != "darwin":
            return True
        app = QCoreApplication.instance()
        permission = QMicrophonePermission()
        status = app.checkPermission(permission)
        if status == Qt.PermissionStatus.Granted:
            return True
        if status == Qt.PermissionStatus.Denied:
            self._status = "Allow microphone access in macOS System Settings, then try again"
            self.changed.emit()
            return False
        self._permission_pending = True
        self._status = "Allow microphone access, then hold to talk again"
        self.changed.emit()
        reference = weakref.ref(self)

        def completed(result):
            controller = reference()
            if controller is None or controller._closed:
                return
            controller._permission_pending = False
            controller._status = (
                "Microphone allowed — hold to talk again"
                if result.status() == Qt.PermissionStatus.Granted
                else "Microphone access denied; check macOS System Settings"
            )
            controller.changed.emit()

        try:
            app.requestPermission(permission, self, completed)
        except Exception:
            self._permission_pending = False
            self._status = "Microphone permission unavailable; check macOS System Settings"
            self.changed.emit()
            log.exception("Unable to request microphone permission")
        # Never begin recording automatically after an asynchronous permission dialog.
        return False

    @Slot()
    def press(self):
        self._press("touch")

    @Slot()
    def pressGrip(self):
        self._press("grip")

    def _press(self, owner):
        # A new explicit press may retry a retained cleanup owner, but must not
        # open another stream until the previous one has stopped successfully.
        if self._capture is not None and not self._recording:
            try:
                self._discard_audio()
            except Exception:
                self._status = "Previous microphone cleanup failed; press again to retry"
                log.exception("Voice capture cleanup retry failed; retaining owner")
                self.changed.emit()
                return
        if not self.ready or self._approval is not None or self._worker is None or self._capture is not None:
            return
        if not self._microphone_allowed():
            return
        ticket = self._worker.begin()
        if ticket is None:
            return
        self._active_receipt_id = None
        self._ticket = ticket
        self._input_owner = owner
        self._buffer = AudioBuffer(self)
        self._buffer.overflow.connect(self.cancel, Qt.ConnectionType.QueuedConnection)
        try:
            self._capture = self._audio_capture(self._buffer)
            if start := getattr(self._capture, "start_capture", None):
                start()
            self._recording = True
            self._transcript = ""
            self._timing = ""
            self._message = ""
            self._capture_cued = False
            self._capture_started = time.monotonic()
            if hasattr(self._capture, "ready"):
                self._status = "Opening microphone — wait to speak"
                self._capture_poll.start()
                self._check_capture()
            else:
                self._status = "Listening — release to send"
            self._timer.start()
        except Exception:
            log.exception("Unable to open voice microphone")
            self._worker.cancel()
            try:
                self._discard_audio()
            except Exception:
                log.exception("Microphone startup cleanup failed; retaining owner for retry")
            self._status = "Microphone unavailable; check default input and permissions"
        self.changed.emit()

    def _check_capture(self):
        if self._capture is None:
            return
        previous_status = self._status
        try:
            self._capture.check()
            if self._capture.ready:
                self._capture_cued = True
                self._status = "Listening — release to send"
            elif time.monotonic() - self._capture_started >= 5:
                raise RuntimeError("Mac microphone startup timed out")
        except Exception:
            self.cancel()
            self._status = "Microphone failed; recording discarded"
        if self._status != previous_status:
            self.changed.emit()

    def _discard_audio(self):
        self._timer.stop()
        self._capture_poll.stop()
        failure = None
        if self._capture is not None:
            try:
                self._capture.stop()
            except Exception as error:
                failure = error
            else:
                self._capture.deleteLater()
                self._capture = None
        data = b""
        if self._buffer is not None and failure is None:
            data = self._buffer.take()
            self._buffer.deleteLater()
            self._buffer = None
        self._recording = False
        if failure is not None:
            raise failure
        return data

    @Slot()
    def release(self):
        self._release("touch")

    @Slot()
    def releaseGrip(self):
        self._release("grip")

    def _release(self, owner):
        if not self._recording or self._input_owner != owner:
            return
        try:
            if hasattr(self._capture, "ready") and not self._capture_cued:
                self.cancel()
                self._status = "Released before microphone was ready; recording discarded"
                self.changed.emit()
                return
            data = self._discard_audio()
            if not data:
                self._worker.cancel()
                self._status = "Empty or overflowed recording discarded"
            else:
                self._ready = False
                self._status = "Transcribing…"
                output = io.BytesIO()
                with wave.open(output, "wb") as stream:
                    stream.setnchannels(1)
                    stream.setsampwidth(2)
                    stream.setframerate(16000)
                    stream.writeframes(data)
                self._worker.submit(self._ticket, output.getvalue())
        except Exception:
            self._worker.cancel()
            self._status = "Recording failed; no automatic retry"
            log.exception("Voice capture release failed")
        self._ticket = None
        self._input_owner = None
        self.changed.emit()

    @Slot()
    def cancel(self):
        self._active_receipt_id = None
        try:
            self._discard_audio()
        except Exception:
            self._ready = False
            log.exception("Voice capture cleanup failed; retaining owner for retry")
        finally:
            self._ticket = None
            self._input_owner = None
            self._approval = None
            if self._worker is not None:
                self._worker.cancel()
            self._status = "Voice cancelled"
            self.changed.emit()

    @Slot(bool)
    def decide(self, accepted):
        if self._approval is not None and self._worker is not None:
            self._worker.approve(self._approval, accepted)
        self._approval = None
        self.changed.emit()

    def eventFilter(self, _object, event):
        if self._enabled and event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if event.key() == Qt.Key.Key_Escape and (
                self._recording or self._status in {"Transcribing…", "Sending command…", "Processing command…"}
            ):
                if event.type() == QEvent.Type.KeyPress and not event.isAutoRepeat():
                    self.cancel()
                return True
            if event.key() == Qt.Key.Key_F8:
                if not event.isAutoRepeat():
                    self._press("keyboard") if event.type() == QEvent.Type.KeyPress else self._release("keyboard")
                return True
        if event.type() == QEvent.Type.ApplicationDeactivate and self._enabled:
            self.cancel()
        return False

    def close(self):
        self._closed = True
        self._ready = False
        try:
            self.cancel()
        except Exception:
            log.exception("Voice microphone cleanup failed; continuing shutdown")
        if self._worker is not None:
            try:
                self._worker.close()
            except Exception:
                log.exception("Voice worker cleanup failed; retaining owner for retry")
        if self._unsubscribe is not None:
            try:
                self._unsubscribe()
            except Exception:
                log.exception("Voice selection cleanup failed; retained for retry")
            else:
                self._unsubscribe = None
