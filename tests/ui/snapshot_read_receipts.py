"""Plain per-submission receipts for real snapshot reads and GUI publication."""

from dataclasses import dataclass, field
from threading import Event, local


@dataclass(eq=False)
class SnapshotReadReceipt:
    component_entered: Event = field(default_factory=Event)
    component_finished: Event = field(default_factory=Event)
    read_finished: Event = field(default_factory=Event)
    worker_finished: Event = field(default_factory=Event)
    result: object = None
    error: str | None = None


class SnapshotReadReceipts:
    def __init__(self, read, submit, closed):
        # Operating reads and submit are plain callables, not bound QObjects.
        self._read = read
        self._submit = submit
        self._closed = closed
        self._current = local()
        self.requests = []
        self.publications = []

    @property
    def current(self):
        return getattr(self._current, "request", None)

    def read(self):
        request = self.current
        assert request is not None, "A snapshot read must belong to its submitted worker"
        try:
            result = self._read()
        except BaseException as error:
            request.error = type(error).__name__
            raise
        request.result = result
        request.read_finished.set()
        return result

    def submit(self, work):
        request = SnapshotReadReceipt()
        self.requests.append(request)

        def execute():
            self._current.request = request
            try:
                work()
            except BaseException as worker_error:
                request.error = type(worker_error).__name__
                raise
            finally:
                del self._current.request
                request.worker_finished.set()

        try:
            self._submit(execute)
        except BaseException as error:
            request.error = type(error).__name__
            raise

    def published(self, snapshot):
        self.publications.append((snapshot, self._closed.is_set()))

    @staticmethod
    def worker_complete(request):
        assert request.error is None, f"Observed snapshot request failed: {request.error}"
        return request.read_finished.is_set() and request.worker_finished.is_set()

    def delivered(self, request):
        return request.read_finished.is_set() and any(snapshot is request.result for snapshot, _ in self.publications)

    def assert_discarded(self, request):
        assert self._closed.is_set(), "Discard requires the observed loader to be closed"
        assert self.worker_complete(request), "Discard cannot acknowledge an unfinished worker"
        assert not any(snapshot is request.result and closed for snapshot, closed in self.publications), (
            "A closed loader must not publish the selected snapshot"
        )
