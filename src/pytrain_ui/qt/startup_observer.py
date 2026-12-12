"""Bridge committed workspace selections to the buttons-file cab handle."""

from PySide6.QtCore import QObject, Slot

from ..selection import cab_selection


class StartupSelectionObserver(QObject):
    def __init__(self, window, interface=None, parent=None) -> None:
        super().__init__(parent)
        cab_selection._begin_session()
        self._window = window
        self._interface = interface
        window.activeTargetChanged.connect(self.publish)

    @Slot()
    def publish(self) -> None:
        target = self._window.property("activeTarget")
        if hasattr(target, "toVariant"):
            target = target.toVariant()
        cab_selection.report_selection(target["scope"], target["tmccId"])
        if self._interface is not None and self._interface is not cab_selection:
            self._interface.report_selection(target["scope"], target["tmccId"])

    def close(self) -> None:
        try:
            self._window.activeTargetChanged.disconnect(self.publish)
        finally:
            cab_selection._finish_session()
