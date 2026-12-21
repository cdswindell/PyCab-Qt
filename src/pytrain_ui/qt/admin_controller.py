#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Connect the Qt management panel to the PyTrain runtime."""

from functools import partial
from importlib.metadata import PackageNotFoundError, version as distribution_version
from ipaddress import ip_address
from socket import AF_INET
from threading import Thread
from time import monotonic

import psutil

from PySide6.QtCore import QObject, Property, Signal, Slot

from pytrain import get_version as get_pytrain_version
from pytrain.cli.pytrain import PyTrain
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync
from pytrain.utils.flatpak_updates import check_flatpak_update, installed_flatpak_tag, request_flatpak_update
from pytrain.utils.host_info import HostInfo, is_linux, is_steam_deck
from pytrain.utils.update_policy import self_update_disabled


from ..updates import check_gui_update
from ..version import get_display_version
from .background_tasks import BackgroundTasks
from .network_monitor import NetworkMonitor
from .snapshot_loader import SnapshotLoader
from .state_change_bridge import QtStateChangeBridge


class AdminController(QObject):
    changed = Signal()
    finished = Signal(str)
    exitRequested = Signal()

    def __init__(
        self, network: NetworkMonitor | None = None, *, state_bridge: QtStateChangeBridge | None = None
    ) -> None:
        super().__init__()
        self._network = network if network is not None else NetworkMonitor(self)
        self._owns_network = network is None
        self._runtime = PyTrain.current(raise_exception=False)
        self._flatpak_tag = installed_flatpak_tag()
        self._gui_version = f"PyCab-Qt {get_display_version()}"
        self._core_version = get_pytrain_version()
        self._mcp_version = ""
        self._deck = is_steam_deck()
        self._pi = is_linux() and HostInfo().is_pi
        self._updates_disabled = self_update_disabled()
        self._closed = False
        self._reading = ("", "", False, False)
        self._loader = SnapshotLoader(self._read_status, self, publish_intermediate=True)
        self._loader.ready.connect(self._apply_status)
        self._owns_state_bridge = state_bridge is None
        self._state_bridge = state_bridge or QtStateChangeBridge({CommandScope.BASE, CommandScope.SYNC}, self)
        self._state_bridge.changesReady.connect(self._state_changed)
        self._busy = False
        self._status = ""
        self._update_status = "This device: update not checked"
        self._next_update_check = 0.0
        self._update_visible = False
        self._update_pending = False
        self._flatpak_update_available = False
        self._update_tasks = BackgroundTasks(self)
        self._update_check = partial(check_flatpak_update, self._flatpak_tag) if self._flatpak_tag else check_gui_update
        self.finished.connect(self._finish)
        self.refresh()

    @Property(QObject, constant=True)
    def network(self) -> NetworkMonitor:
        return self._network

    @Slot(bool)
    def setNetworkVisible(self, visible: bool) -> None:
        self._network.set_active(self, visible)
        self._update_visible = visible
        self._check_updates()

    def _check_updates(self) -> None:
        if self._closed or not self._update_visible or self._update_pending or monotonic() < self._next_update_check:
            return
        self._next_update_check = monotonic() + 300
        self._update_pending = True
        self._flatpak_update_available = False
        self._update_status = "This device: checking for PyCab updates…"
        self.changed.emit()
        self._update_tasks.submit(self._update_check, self._apply_update_status)

    def close(self) -> None:
        self._closed = True
        self._loader.close()
        self._update_tasks.close()
        if self._owns_state_bridge:
            self._state_bridge.close()
        else:
            self._state_bridge.changesReady.disconnect(self._state_changed)
        self._network.set_active(self, False)
        if self._owns_network:
            self._network.close()

    @Property(bool, constant=True)
    def isServer(self) -> bool:
        return bool(self._runtime and self._runtime.is_server)

    @Property(str, notify=changed)
    def updateStatus(self) -> str:
        return self._update_status

    @Property(str, constant=True)
    def updateLabel(self) -> str:
        return "Update Available" if self._flatpak_tag else "Update PyCab"

    @Slot(object, object)
    def _apply_update_status(self, result, error) -> None:
        if self._closed:
            return
        self._update_pending = False
        if error is not None:
            self._flatpak_update_available = False
            self._update_status = "This device: unable to check for PyCab updates"
            self._next_update_check = monotonic() + 30
        elif self._flatpak_tag:
            self._flatpak_update_available = bool(result.available)
            if self._flatpak_update_available:
                self._update_status = f"This device: Flatpak update available — {result.available_tag}"
            else:
                self._update_status = f"This device: PyCab is current ({self._flatpak_tag})"
        else:
            self._update_status = str(result)
        self.changed.emit()

    @Property(str, constant=True)
    def guiVersion(self) -> str:
        return self._gui_version

    @Property(str, constant=True)
    def version(self) -> str:
        role = "Server" if self.isServer else "Client"
        return f"PyTrain {role} {self._core_version}"

    @Property(str, notify=changed)
    def serverVersion(self) -> str:
        if self.isServer:
            return self.version
        return self._reading[0] or "PyTrain Server version unavailable"

    @Property(str, notify=changed)
    def versionSummary(self) -> str:
        first_line = self.guiVersion
        if not self.isServer:
            first_line = self.version + " · " + first_line
        server_line = self.serverVersion
        if self._mcp_version:
            if self.isServer:
                first_line += " · " + self._mcp_version
            else:
                server_line += " · " + self._mcp_version
        return first_line + "\n" + server_line

    @Slot(bool)
    def setVoiceEnabled(self, enabled: bool) -> None:
        mcp_version = ""
        if enabled:
            try:
                mcp_version = "PyTrain-MCP " + distribution_version("pytrain-mcp")
            except PackageNotFoundError:
                mcp_version = "PyTrain-MCP version unavailable"
        if mcp_version != self._mcp_version:
            self._mcp_version = mcp_version
            self.changed.emit()

    @Property(str, notify=changed)
    def layoutName(self) -> str:
        return self._reading[1]

    @Property(str, notify=changed)
    def addresses(self) -> str:
        # Calling this getter on Qt's GUI thread, including through a QML binding,
        # can delay input and painting while the synchronous OS interface query runs.
        # The current Admin GUI reads the cached NetworkMonitor reading instead.
        try:
            interfaces = psutil.net_if_addrs()
        except OSError:
            return "Unavailable"
        addresses = [
            address.address
            for entries in interfaces.values()
            for address in entries
            if address.family == AF_INET and not ip_address(address.address).is_loopback
        ]
        return ", ".join(dict.fromkeys(addresses)) or "Unavailable"

    @Property(bool, notify=changed)
    def synchronized(self) -> bool:
        return self._reading[2]

    @Property(bool, notify=changed)
    def databaseLoading(self) -> bool:
        return self._reading[3]

    def _read_status(self) -> tuple[str, str, bool, bool]:
        version = self._runtime.server_version if self._runtime is not None else None
        server = "PyTrain Server v" + ".".join(map(str, version)) if version else ""
        base = ComponentStateStore.get_state(CommandScope.BASE, 0, create=False)
        sync = ComponentStateStore.get_state(CommandScope.SYNC, 99, create=False)
        return (
            server,
            str(getattr(base, "base_name", None) or ""),
            bool(self._runtime and self._runtime.is_synchronized()),
            bool(sync is not None and sync.is_synchronizing()),
        )

    @Slot(object)
    def _apply_status(self, reading: tuple) -> None:
        if not self._closed and reading != self._reading:
            self._reading = reading
            self.changed.emit()

    @Slot(object)
    def _state_changed(self, changes) -> None:
        if any(
            (change.scope, change.address) in {(CommandScope.BASE, 0), (CommandScope.SYNC, 99)} for change in changes
        ):
            self.refresh()

    @Property(str, notify=changed)
    def databaseStatus(self) -> str:
        if self.databaseLoading:
            return "Reloading…"
        return "Loaded" if self.synchronized else "Unavailable"

    @Property(bool, notify=changed)
    def logging(self) -> bool:
        return bool(self._runtime and self._runtime.echo)

    @Property(bool, notify=changed)
    def debugging(self) -> bool:
        return bool(self._runtime and self._runtime.debug)

    @Property(str, notify=changed)
    def status(self) -> str:
        return self._status

    @Slot()
    def refresh(self) -> None:
        self._loader.refresh()
        self._check_updates()

    @Slot(bool)
    def setLogging(self, enabled: bool) -> None:
        if self._runtime is not None:
            self._runtime.echo = enabled
            if not enabled:
                self._runtime.debug = False
            self.changed.emit()

    @Slot(bool)
    def setDebugging(self, enabled: bool) -> None:
        if self._runtime is not None and self.logging:
            self._runtime.debug = enabled
            self.changed.emit()

    @Slot(str, bool, result=bool)
    def canRun(self, name: str, all_nodes: bool) -> bool:
        if self._closed or self._runtime is None or self._busy:
            return False
        all_nodes = all_nodes or self.isServer
        if name == "RESYNC":
            return self.synchronized and not self.databaseLoading
        if name in {"REBOOT", "SHUTDOWN"} and self._flatpak_tag and not all_nodes:
            return False
        if name == "UPGRADE":
            return not self._deck and not self._updates_disabled and (self._pi or all_nodes)
        if name == "UPDATE":
            if self._flatpak_tag:
                return all_nodes or self._flatpak_update_available
            return not self._updates_disabled
        return name in {"RESTART", "REBOOT", "SHUTDOWN", "QUIT"}

    @Slot(str, bool)
    def run(self, name: str, all_nodes: bool) -> None:
        all_nodes = all_nodes or self.isServer
        if not self.canRun(name, all_nodes):
            return
        self._busy = True
        self._status = ""
        self.changed.emit()
        Thread(target=self._dispatch, args=(Sync[name], all_nodes), daemon=True).start()

    def _dispatch(self, command: Sync, all_nodes: bool) -> None:
        runtime = self._runtime
        message = ""
        try:
            if command == Sync.QUIT:
                if runtime.is_server:
                    runtime.request_gui_server_action(command, broadcast=all_nodes)
                    self.exitRequested.emit()
                elif all_nodes:
                    CommandReq.build(command).send()
                else:
                    runtime.request_local_quit()
                    self.exitRequested.emit()
            elif command == Sync.RESYNC:
                CommandReq.build(command).send()
            elif self._flatpak_tag and command == Sync.UPDATE:
                if all_nodes:
                    runtime.broadcast_update_to_other_nodes()
                if check_flatpak_update(self._flatpak_tag).available:
                    marker = request_flatpak_update()
                    try:
                        runtime.request_local_restart()
                    except Exception:
                        marker.unlink(missing_ok=True)
                        raise
                elif all_nodes and runtime.is_client:
                    runtime.request_local_restart()
                else:
                    message = "PyCab is up to date"
            elif self._flatpak_tag and command == Sync.RESTART and not all_nodes:
                runtime.request_local_restart()
            elif runtime.is_server and (not self._flatpak_tag or command == Sync.QUIT):
                runtime.request_gui_server_action(command, broadcast=True)
                self.exitRequested.emit()
            elif all_nodes:
                CommandReq.build(command).send()
            else:
                runtime.do_admin_cmd(command, ["me"])
        except KeyboardInterrupt:
            self.exitRequested.emit()
        except Exception as exc:
            message = str(exc) or "Unable to complete the request"
        self.finished.emit(message)

    @Slot(str)
    def _finish(self, message: str) -> None:
        if self._closed:
            return
        self.refresh()
        self._status = message
        self._busy = False
        self.changed.emit()
