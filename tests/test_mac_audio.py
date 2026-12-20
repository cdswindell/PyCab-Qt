"""Mac capture rejects corrupt input and preserves delivered PortAudio tail bytes."""

import pytest

from pytrain_ui.qt.mac_audio import MacAudioCapture


class Buffer:
    def __init__(self):
        self.data = bytearray()

    def append(self, raw):
        self.data.extend(raw)
        return len(raw)


class Stream:
    def __init__(self, **options):
        self.callback = options["callback"]
        self.options = options
        self.samplerate, self.channels, self.dtype = 16000, 1, "int16"
        self.active = False
        self.closed = False
        self.tail_status = None

    def start(self):
        self.active = True

    def stop(self):
        self.callback(b"\2\0", 1, None, self.tail_status)
        self.active = False

    def close(self):
        self.closed = True
        self.active = False


def create():
    buffer = Buffer()
    streams = []

    def factory(**options):
        stream = Stream(**options)
        streams.append(stream)
        return stream

    capture = MacAudioCapture(buffer, stream_factory=factory)
    return capture, streams[0], buffer


def test_readiness_and_delivered_tail():
    capture, stream, buffer = create()
    assert not capture.ready
    stream.callback(b"\1\0", 1, None, None)
    assert capture.ready
    assert stream.options["blocksize"] == 0
    capture.stop()
    assert buffer.data == b"\1\0\2\0"
    assert stream.closed
    capture.stop()


@pytest.mark.parametrize("raw,frames,status", [(b"x", 1, None), (b"\0\0", 2, None), (b"\0\0", 1, "overflow")])
def test_invalid_callback_discards_take(raw, frames, status):
    capture, stream, _ = create()
    stream.callback(raw, frames, None, status)
    with pytest.raises(RuntimeError):
        capture.stop()
    assert stream.closed


def test_late_callback_status_is_checked_after_stream_stops():
    capture, stream, _ = create()
    stream.tail_status = "overflow"
    with pytest.raises(RuntimeError):
        capture.stop()
    assert stream.closed


def test_inactive_stream_is_rejected():
    capture, stream, _ = create()
    stream.active = False
    with pytest.raises(RuntimeError):
        capture.check()
    with pytest.raises(RuntimeError):
        capture.stop()
    assert stream.closed


def test_mismatched_actual_format_is_closed():
    stream = Stream(callback=lambda *_: None)
    stream.samplerate = 48000
    with pytest.raises(RuntimeError, match="unexpected PCM"):
        MacAudioCapture(Buffer(), stream_factory=lambda **_: stream)
    assert stream.closed


def test_capture_can_be_owned_before_any_microphone_start():
    stream = Stream(callback=lambda *_: None)
    capture = MacAudioCapture(Buffer(), stream_factory=lambda **_: stream, start=False)
    assert not stream.active and not capture.ready
    capture.start_capture()
    assert stream.active
    capture.stop()


def test_closed_capture_never_appends_a_late_callback():
    capture, stream, buffer = create()
    capture.stop()
    before = bytes(buffer.data)
    stream.callback(b"\3\0", 1, None, None)
    assert bytes(buffer.data) == before


def test_keyboard_interrupt_is_preserved_when_close_also_fails():
    stream = Stream(callback=lambda *_: None)

    def stop():
        raise KeyboardInterrupt

    def close():
        raise RuntimeError("Native close failed")

    capture = MacAudioCapture(Buffer(), stream_factory=lambda **_: stream)
    stream.stop = stop
    stream.close = close
    with pytest.raises(KeyboardInterrupt):
        capture.stop()


# These injected boundary checks deliberately inspect private capture ownership
# and trigger its polling slot without opening an input device.
# noinspection SpellCheckingInspection
CONTROLLER_BOUNDARY_CHECK = r"""
import io
import wave
from PySide6.QtCore import QCoreApplication, QObject
from PySide6.QtGui import QGuiApplication
from pytrain_ui.qt.local_voice import LocalVoiceController

app = QGuiApplication([])
workers, captures = [], []
class Worker:
    def __init__(self, _config, _runtime, _monitor, publish):
        self.publish = publish
        self.submitted = []
        workers.append(self)
    def start(self):
        self.publish(dict(kind="state", ready=True, message="Hold to talk"))
    def begin(self):
        return "ticket"
    def submit(self, ticket, audio):
        self.submitted.append((ticket, audio))
    def cancel(self):
        self.publish(dict(kind="state", ready=True, message="Hold to talk"))
    def close(self):
        pass
class Capture(QObject):
    def __init__(self, buffer):
        super().__init__()
        self.buffer = buffer
        self.ready = False
        self.error = False
        self.fail_stop = False
        self.closed = False
        self.stops = 0
        captures.append(self)
    def start_capture(self):
        pass
    def check(self):
        if self.error:
            raise RuntimeError("Input failed")
    def stop(self):
        self.stops += 1
        if self.fail_stop:
            raise RuntimeError("Close failed")
        was_closed = self.closed
        self.closed = True
        if self.error and not was_closed:
            raise RuntimeError("Input error after successful close")
    def feed(self):
        self.buffer.append(b"\x01\x00" * 100)
        self.ready = True

voice = LocalVoiceController("test", worker_factory=Worker, capture_factory=Capture)
QCoreApplication.processEvents()
voice.press()
assert voice.recording and "Opening microphone" in voice.status
worker, capture = workers[-1], captures[-1]
scenario = "__SCENARIO__"
if scenario == "early":
    # Frames arriving before a GUI readiness cue must not authorize submission.
    capture.feed()
    voice.release()
    assert not worker.submitted and not voice.recording
    assert "before microphone was ready" in voice.status
elif scenario == "ready":
    capture.feed()
    # noinspection PyProtectedMember
    voice._check_capture()
    assert "Listening" in voice.status
    voice.release()
    assert len(worker.submitted) == 1
    ticket, data = worker.submitted[0]
    assert ticket == "ticket"
    with wave.open(io.BytesIO(data), "rb") as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
        assert wav.readframes(100) == b"\x01\x00" * 100
elif scenario == "health":
    capture.feed()
    capture.error = True
    # noinspection PyProtectedMember
    voice._check_capture()
    assert not voice.recording and not worker.submitted
    assert "discarded" in voice.status and capture.stops == 1
    # noinspection PyProtectedMember
    assert voice._capture is capture, "A closed error owner is retained for retry"
    QCoreApplication.processEvents()
    assert voice.ready
    voice.press()
    assert len(captures) == 2 and captures[-1] is not capture
    assert voice.recording, "A new explicit press recovers after successful cleanup"
elif scenario == "cleanup":
    capture.feed()
    # noinspection PyProtectedMember
    voice._check_capture()
    capture.fail_stop = True
    voice.release()
    assert not worker.submitted and not voice.recording
    # noinspection PyProtectedMember
    assert voice._capture is capture and voice._buffer is capture.buffer
    QCoreApplication.processEvents()
    assert voice.ready
    voice.press()
    assert len(captures) == 1, "A failed cleanup owner must not be overwritten"
    assert capture.stops == 2, "The explicit press must attempt retained cleanup"
    capture.fail_stop = False
    voice.press()
    assert len(captures) == 2 and voice.recording
    assert capture.stops == 3
    voice.cancel()
    # noinspection PyProtectedMember
    assert voice._capture is None and voice._buffer is None
else:
    raise AssertionError(scenario)
voice.close()
print("MAC_CONTROLLER_BOUNDARY_OK")
"""


@pytest.mark.parametrize("scenario", ["early", "ready", "health", "cleanup"])
def test_controller_mac_readiness_and_cleanup_boundaries(scenario):
    from tests.ui.native_deck_support import run_native_program

    result = run_native_program(CONTROLLER_BOUNDARY_CHECK.replace("__SCENARIO__", scenario))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MAC_CONTROLLER_BOUNDARY_OK" in result.stdout
