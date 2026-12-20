"""Mac-only PortAudio input; callbacks retain bounded PCM in memory."""

import logging
from threading import Event, Lock

from PySide6.QtCore import QObject

log = logging.getLogger(__name__)


class MacAudioCapture(QObject):
    def __init__(self, buffer, parent=None, *, stream_factory=None, start=True):
        super().__init__(parent)
        self._buffer = buffer
        self._lock = Lock()
        self._first_frame = Event()
        self._error = None
        self._stopped = False
        self._closed = False
        settings = None
        if stream_factory is None:
            import sounddevice

            stream_factory = sounddevice.RawInputStream
            settings = sounddevice.CoreAudioSettings(change_device_parameters=False)
        self._stream = stream_factory(
            samplerate=16000,
            channels=1,
            dtype="int16",
            blocksize=0,
            extra_settings=settings,
            callback=self._collect,
        )
        if start:
            self.start_capture()

    def start_capture(self):
        try:
            self._stream.start()
            if (self._stream.samplerate, self._stream.channels, self._stream.dtype) != (16000, 1, "int16"):
                raise RuntimeError("Mac microphone returned an unexpected PCM format")
        except BaseException:
            try:
                self._stream.close()
            except Exception:
                log.exception("Mac microphone startup cleanup failed")
            else:
                self._closed = True
                self.deleteLater()
            raise

    def _collect(self, data, frames, _timing, status):
        try:
            raw = bytes(data)
            if status or len(raw) != frames * 2:
                raise RuntimeError("Mac microphone reported incomplete or overflowed audio")
            with self._lock:
                if self._closed or self._error is not None:
                    return
                if self._buffer.append(raw) < 0:
                    raise RuntimeError("Mac microphone exceeded the recording limit")
                if raw:
                    self._first_frame.set()
        except Exception:
            with self._lock:
                self._error = "Mac microphone capture failed; audio discarded"

    @property
    def ready(self):
        return self._first_frame.is_set()

    def check(self):
        with self._lock:
            error = self._error
        if error is not None:
            raise RuntimeError(error)
        if not self._stopped and not self._stream.active:
            raise RuntimeError("Mac microphone stopped unexpectedly")

    def stop(self):
        if self._closed:
            return
        error = None
        try:
            self.check()
        except Exception as failure:
            error = failure
        primary = None
        try:
            if not self._stopped:
                self._stream.stop()
                self._stopped = True
        except BaseException as failure:
            primary = failure
        try:
            self._stream.close()
            self._closed = True
        except Exception:
            if primary is None:
                raise
            log.exception("Mac microphone close failed after stop failure")
        if primary is not None:
            raise primary
        with self._lock:
            callback_error = self._error
        if callback_error is not None:
            raise RuntimeError(callback_error)
        if error is not None:
            raise error
