"""Failure-preserving roster probes for one isolated diagnostic campaign only."""

from collections.abc import Callable
import inspect
import json
from textwrap import dedent
from typing import Any


def replace_once(source: str, old: str, new: str) -> str:
    """Reject a changed source seam instead of silently omitting instrumentation."""
    if source.count(old) != 1:
        raise AssertionError(f"Diagnostic source seam expected once: {old!r}")
    return source.replace(old, new, 1)


def observed_wait_source(source: str) -> str:
    """Add only plain assignments and a receipt at the original accepted return."""
    source = replace_once(
        source,
        "    deadline = monotonic() + timeout",
        "    deadline = monotonic() + timeout\n    diagnostic_request = "
        "dict(_diagnostic_request)\n    diagnostic_samples = []",
    )
    source = replace_once(
        source,
        "            pending = ready and polish_pending(window)",
        "            pending = ready and polish_pending(window)\n            diagnostic_pending_before = pending",
    )
    source = replace_once(
        source,
        "                elif frames[0] > 0 and frames[0] != sampled_frame:\n   "
        "                 sampled_frame = frames[0]",
        "                elif frames[0] > 0 and frames[0] != sampled_frame:\n"
        '                    diagnostic_sample_before = {"sampled_frame": '
        'sampled_frame, "stable_frames": stable_frames, "previous": previous}\n'
        "                    sampled_frame = frames[0]",
    )
    source = replace_once(
        source,
        "                    previous = geometry\n                    if stable_frames >= 2:",
        "                    previous = geometry\n"
        '                    diagnostic_samples = (diagnostic_samples + [{"before": diagnostic_sample_before,\n'
        '                        "geometry": geometry, "frame": frames[0], "sampled_frame": sampled_frame,\n'
        '                        "stable_frames": stable_frames, "previous": previous,\n'
        '                        "pending_before": diagnostic_pending_before, "pending_after": pending}])[-2:]\n'
        "                    if stable_frames >= 2:",
    )
    return replace_once(
        source,
        "                        return tuple(items)",
        "                        _diagnostic_accept({\n"
        '                            "request": diagnostic_request, "geometry": geometry,\n'
        '                            "pending_before": diagnostic_pending_before, "pending_after": pending,\n'
        '                            "frames": frames[0], "sampled_frame": sampled_frame,\n'
        '                            "stable_frames": stable_frames, "samples": diagnostic_samples})\n'
        "                        return tuple(items)",
    )


def copy_plain(value: Any) -> Any:
    if type(value) in (str, bool, int, float, type(None)):
        return value
    if isinstance(value, dict):
        return {copy_plain(key): copy_plain(entry) for key, entry in value.items()}
    if isinstance(value, (tuple, list)):
        return [copy_plain(entry) for entry in value]
    raise TypeError("Diagnostic receipts must contain only plain values")


def observed_wait(original: Callable, receipts: list[dict], request: dict) -> Callable:
    """Copy the exact helper without adding any Qt reads or acceptance conditions."""
    namespace = dict(original.__globals__)

    def accepted(value: dict) -> None:
        # Validate/copy primitives now: later QObject retirement cannot alter evidence.
        copied = copy_plain(value)
        receipts.append(copied)
        del receipts[:-20]

    namespace.update(_diagnostic_accept=accepted, _diagnostic_request=request)
    source = observed_wait_source(dedent(inspect.getsource(original)))
    exec(compile(source, "<observed unchanged layout helper>", "exec"), namespace)
    return namespace[original.__name__]


def _primitive(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, (tuple, list)):
        return [_primitive(entry) for entry in value]
    if isinstance(value, dict):
        return {str(key): _primitive(entry) for key, entry in value.items()}
    return {"unconverted_type": type(value).__name__}


def observe_passive_frames(window, observe, emit, *, count=8, timeout=2.0, pump=None, clock=None):
    """Record newly synchronized renders without requesting layout or desired bounds."""
    from time import monotonic

    from PySide6.QtCore import QCoreApplication, Qt

    from tests.ui.paint_receipts import PaintReceipts

    pump = QCoreApplication.processEvents if pump is None else pump
    clock = monotonic if clock is None else clock
    deadline = clock() + timeout
    receipts = PaintReceipts()
    connected = []
    try:
        for signal, callback in (
            (window.afterSynchronizing, receipts.synchronized),
            (window.frameSwapped, receipts.swapped),
        ):
            signal.connect(callback, Qt.ConnectionType.DirectConnection)
            connected.append((signal, callback))
        for index in range(1, count + 1):
            generation = receipts.commit()
            window.update()
            while not receipts.complete(generation):
                if clock() >= deadline:
                    emit("PASSIVE_FRAMES_INCOMPLETE", completed=index - 1, requested=count)
                    raise TimeoutError("Additional passive frames did not complete within the diagnostic budget")
                pump()
            emit("PASSIVE_PAINTED_FRAME", index=index, generation=generation, observed=observe())
    finally:
        for signal, callback in reversed(connected):
            try:
                signal.disconnect(callback)
            except (RuntimeError, TypeError) as error:
                print("ROSTER_PASSIVE_DISCONNECT_ERROR", type(error).__name__, flush=True)


def inspect_bad_bound(window, item, parent, frozen, receipts, request, store, assertion_data) -> None:
    """Observe only a saved bad bound; never let a probe repair its assertion."""
    top_x, top_y, bottom_x, bottom_y, width, height = frozen
    if top_x >= 1 and top_y >= 1 and bottom_x <= width - 1 and bottom_y <= height - 1:
        return

    from PySide6.QtCore import QPointF
    from PySide6.QtQml import QQmlEngine
    from shiboken6 import getCppPointer

    from tests.ui.native_deck_support import wait_for_native_layout
    from tests.ui.native_polish_support import polish_pending

    # This must be the first diagnostic Qt query, before names, contexts or hints.
    original_pending = polish_pending(window)
    assertion_data["pending"] = original_pending
    try:
        name = item.objectName()
    except RuntimeError:
        pass  # Keep the caller's primitive fallback if this wrapper is already retired.
    else:
        if isinstance(name, str):
            assertion_data["name"] = name
    original_item = getCppPointer(item)[0]
    original_parent = getCppPointer(parent)[0]
    accepted = [receipt for receipt in receipts if receipt["request"] == request]

    def emit(phase, **values):
        print("ROSTER_BAD_STATE " + json.dumps({"phase": phase, "request": request, **values}), flush=True)

    emit(
        "FROZEN_BEFORE_HINTS",
        frozen=list(frozen),
        pending=original_pending,
        item_name=assertion_data["name"],
        item=original_item,
        parent=original_parent,
        accepted=accepted,
        accepted_item_geometry=[
            entry for receipt in accepted for entry in receipt["geometry"] if entry[0] == original_item
        ],
        accepted_parent_geometry=[
            entry for receipt in accepted for entry in receipt["geometry"] if entry[0] == original_parent
        ],
    )

    def current():
        top = item.mapToItem(parent, QPointF(0, 0))
        bottom = item.mapToItem(parent, QPointF(item.width(), item.height()))
        return {
            "bounds": [top.x(), top.y(), bottom.x(), bottom.y(), parent.width(), parent.height()],
            "pending": polish_pending(window),
        }

    # Observe actual additional renders before any size hint or context inspection.
    # Render requests alone do not dirty a layout or ask for successful containment.
    row_actions = item.parentItem()

    def passive_observation():
        before = polish_pending(window)
        nodes = []
        for node in (item, row_actions, parent):
            scene = node.mapRectToScene(node.boundingRect())
            nodes.append(
                {
                    "pointer": getCppPointer(node)[0],
                    "local": [node.x(), node.y(), node.width(), node.height()],
                    "scene": [scene.x(), scene.y(), scene.width(), scene.height()],
                }
            )
        return {"pending_before": before, "nodes": nodes, "after": current()}

    observe_passive_frames(window, passive_observation, emit)

    def basic(node):
        scene = node.mapRectToScene(node.boundingRect())
        context = QQmlEngine.contextForObject(node)
        return {
            "pointer": getCppPointer(node)[0],
            "type": node.metaObject().className(),
            "name": node.objectName(),
            "local": [node.x(), node.y(), node.width(), node.height()],
            "scene": [scene.x(), scene.y(), scene.width(), scene.height()],
            "visible": node.isVisible(),
            "context_valid": context is not None and context.isValid(),
        }

    chain = []
    ancestor = item
    while ancestor is not None:
        chain.append(ancestor)
        if ancestor.metaObject().indexOfProperty("rosterRowHeight") >= 0:
            break
        ancestor = ancestor.parentItem()
    targets = list(chain)
    # Include invisible cells and their nested layouts, without traversing the scene.
    for target in targets:
        name = target.metaObject().className()
        if ("Layout" in name and any(kind in name for kind in ("Grid", "Row", "Column"))) or (
            target.metaObject().indexOfProperty("contentHeight") >= 0
        ):
            for child in target.childItems():
                if all(getCppPointer(child)[0] != getCppPointer(existing)[0] for existing in targets):
                    targets.append(child)
        if len(targets) > 100:
            raise AssertionError("Diagnostic ancestor/sibling graph exceeded its explicit bound")
    emit(
        "ANCESTOR_AND_SIBLING_PRIMITIVES",
        chain=[getCppPointer(target)[0] for target in chain],
        nodes=[basic(target) for target in targets],
        after=current(),
    )

    emit("WINDOW_DIMENSIONS", size=[window.width(), window.height()], after=current())
    data = parent.property("rowData")
    if hasattr(data, "toVariant"):
        data = data.toVariant()
    data = _primitive(data)
    live = None
    if isinstance(data, dict) and isinstance(data.get("tmccId"), int):
        from pytrain.protocol.constants import CommandScope

        state = store.get_state(
            CommandScope["ACC" if request["scope"] == "ACCESSORY" else request["scope"]], data["tmccId"], create=False
        )
        live = None if state is None else id(state)
    emit("MODEL_READ", row_data=data, live_identity=live, after=current())
    owner = chain[-1].property("controller") if chain[-1].metaObject().indexOfProperty("controller") >= 0 else None
    snapshot = getattr(owner, "_read_snapshot", None)
    logical_rows = getattr(owner, "_rows", ())
    matching_rows = [
        entry for entry in logical_rows if isinstance(data, dict) and entry.get("tmccId") == data.get("tmccId")
    ]
    emit(
        "CONTROLLER_MODEL_READ",
        controller_identity=None if owner is None else getCppPointer(owner)[0],
        snapshot_identity=None if snapshot is None else id(snapshot),
        matching_rows=_primitive(matching_rows),
        after=current(),
    )

    # Each read may cause lazy evaluation. Keep its immediate observer effect separate.
    properties = (
        "text",
        "rosterRowHeight",
        "rowSize",
        "rowSizeIndex",
        "narrowRows",
        "largeOperationRows",
        "rowActionWidth",
        "rowActionHeight",
        "columns",
        "rows",
        "columnSpacing",
        "rowSpacing",
        "spacing",
        "isRoute",
        "contentHeight",
        "contentWidth",
        "contentX",
        "contentY",
        "count",
        "currentIndex",
        "cacheBuffer",
        "gutterWidth",
        "gutterGap",
        "hideWhenNotNeeded",
        "needed",
        "size",
        "policy",
    )
    attached_properties = (
        "minimumWidth",
        "preferredWidth",
        "maximumWidth",
        "fillWidth",
        "minimumHeight",
        "preferredHeight",
        "maximumHeight",
        "fillHeight",
        "alignment",
        "row",
        "column",
        "rowSpan",
        "columnSpan",
    )
    for target in targets:
        pointer = getCppPointer(target)[0]
        for property_name, read in (("implicitWidth", target.implicitWidth), ("implicitHeight", target.implicitHeight)):
            value = read()
            emit("HINT_READ", node=pointer, property=property_name, value=_primitive(value), after=current())
        for property_name in properties:
            if target.metaObject().indexOfProperty(property_name) >= 0:
                try:
                    value = target.property(property_name)
                except Exception as error:
                    emit(
                        "PROPERTY_READ_FAILED",
                        node=pointer,
                        property=property_name,
                        error_type=type(error).__name__,
                        after=current(),
                    )
                else:
                    emit(
                        "PROPERTY_READ", node=pointer, property=property_name, value=_primitive(value), after=current()
                    )
        attached = next(
            (child for child in target.children() if child.metaObject().className().startswith("QQuickLayoutAttached")),
            None,
        )
        emit("ATTACHED_LOOKUP", node=pointer, exists=attached is not None, after=current())
        if attached is not None:
            for property_name in attached_properties:
                try:
                    value = attached.property(property_name)
                except Exception as error:
                    emit(
                        "ATTACHED_READ_FAILED",
                        node=pointer,
                        property=property_name,
                        error_type=type(error).__name__,
                        after=current(),
                    )
                else:
                    emit(
                        "ATTACHED_READ", node=pointer, property=property_name, value=_primitive(value), after=current()
                    )

    for target in reversed(chain):
        target.ensurePolished()
        emit("PROBE_ENSURE", node=getCppPointer(target)[0], after=current())
    try:
        wait_for_native_layout(window, lambda: [parent, item])
        emit("PROBE_PAINTED", nodes=[basic(target) for target in chain], after=current())
    except Exception as error:
        emit("PROBE_PAINT_FAILED", error_type=type(error).__name__, after=current())


def instrument_layout_source(source: str) -> str:
    """Preserve the original saved assertion even if diagnostic reads repair layout."""
    source = replace_once(
        source,
        "            def inside(item, parent):",
        "            diagnostic_receipts, diagnostic_request = [], {}\n"
        "            diagnostic_wait = observed_wait(wait_for_native_layout, diagnostic_receipts, diagnostic_request)\n"
        "            def inside(item, parent):",
    )
    source = replace_once(
        source,
        "                bottom = item.mapToItem(parent,QPointF(item.width(),item.height()))",
        "                bottom = item.mapToItem(parent,QPointF(item.width(),item.height()))\n"
        "                sampled_parent_size = (parent.width(), parent.height())\n"
        "                frozen = (top.x(), top.y(), bottom.x(), bottom.y(), *sampled_parent_size)\n"
        '                assertion_data = {"name": "<unavailable-item-name>", "pending": None}\n'
        "                try:\n"
        "                    inspect_bad_bound(window, item, parent, frozen, "
        "diagnostic_receipts, diagnostic_request, store, assertion_data)\n"
        "                except Exception as diagnostic_error:\n"
        '                    print("ROSTER_DIAGNOSTIC_ERROR", type(diagnostic_error).__name__, flush=True)',
    )
    source = replace_once(
        source,
        "assert bottom.x() <= parent.width()-1 and bottom.y() <= parent.height()-1",
        "assert bottom.x() <= sampled_parent_size[0]-1 and bottom.y() <= sampled_parent_size[1]-1",
    )
    source = replace_once(
        source,
        "profile,scope,size,row_index,item.objectName(),bottom,parent.width(),parent.height())",
        'profile,scope,size,row_index,assertion_data["name"],bottom,*sampled_parent_size)',
    )
    source = replace_once(
        source,
        "profile,scope,size,row_index,item.objectName(),top)",
        'profile,scope,size,row_index,assertion_data["name"],top)',
    )
    source = replace_once(
        source,
        "                            return wait_for_native_layout(window, layout_items)[0]",
        "                            diagnostic_request.update(profile=profile,"
        " scope=scope, size=size, row_index=row_index,\n"
        "                                                      requested_width=width, requested_height=height,\n"
        '                                                      call=diagnostic_request.get("call", 0) + 1)\n'
        "                            diagnostic_result = diagnostic_wait(window, layout_items)\n"
        '                            if profile == "pi" and scope == "SWITCH" and size == "small" and row_index == 6:\n'
        '                                print("ROSTER_ACCEPTED_RECEIPT " + '
        "json.dumps(diagnostic_receipts[-1]), flush=True)\n"
        "                            return diagnostic_result[0]",
    )
    return "from tests.ui.roster_accepted_state_diagnostic import observed_wait, inspect_bad_bound\n" + source
