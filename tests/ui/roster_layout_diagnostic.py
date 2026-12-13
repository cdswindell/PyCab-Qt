"""Diagnostic-only instrumentation; never merge as a layout repair."""

from tests.ui.native_deck_support import run_native_program
from tests.ui.test_qt_roster_badges import BADGE_CHILD


# Embedded framework identifiers retain their public API spelling.
# noinspection SpellCheckingInspection
_GEOMETRY_PROBE = r"""

                if profile == "pi" and scope == "SWITCH" and size == "small" and item.objectName() == "operationsRosterAction":
                    def details(target):
                        attached = next((child for child in target.children()
                                         if child.metaObject().className().startswith("QQuickLayoutAttached")), None)
                        scene = target.mapRectToScene(target.boundingRect())
                        return {"type": target.metaObject().className(), "name": target.objectName(),
                                "local": [target.x(), target.y(), target.width(), target.height()],
                                "scene": [scene.x(), scene.y(), scene.width(), scene.height()],
                                "visible": target.isVisible(), "text": target.property("text"),
                                "props": {key: target.property(key) for key in ("rosterRowHeight", "rowSize", "rowSizeIndex", "narrowRows", "largeOperationRows", "rowActionWidth", "rowActionHeight", "columns", "rows", "columnSpacing", "rowSpacing", "spacing", "isRoute")},
                                "implicit": [target.implicitWidth(), target.implicitHeight()],
                                "layout": {key: None if attached is None else attached.property(key) for key in ("minimumWidth", "preferredWidth", "maximumWidth", "fillWidth", "row", "column", "rowSpan", "columnSpan")},
                                "children": ([details(child) for child in target.childItems()]
                                             if "GridLayout" in target.metaObject().className() or "RowLayout" in target.metaObject().className() else [])}
                    chain = []
                    ancestor = item
                    while ancestor is not None:
                        chain.append(ancestor)
                        if ancestor.property("rosterRowHeight") is not None:
                            break
                        ancestor = ancestor.parentItem()
                    data = parent.property("rowData")
                    if hasattr(data, "toVariant"): data = data.toVariant()
                    bad = bottom.x() > parent.width()-1 or bottom.y() > parent.height()-1
                    if row_index == 6 or bad:
                        print("ROW_LAYOUT_BEFORE", diagnostic_frames[0], row_index, "sampled", [top.x(), top.y(), bottom.x(), bottom.y(), *sampled_parent_size], data, [details(node) for node in chain], flush=True)
                    if bad:
                        print("ROW_LAYOUT_AFTER_HINT_READS", diagnostic_frames[0], row_index,
                              item.mapToItem(parent, QPointF(item.width(), item.height())), flush=True)
                        for node in reversed(chain):
                            node.ensurePolished()
                        print("ROW_LAYOUT_AFTER_ENSURE_BOUND", diagnostic_frames[0], row_index,
                              item.mapToItem(parent, QPointF(item.width(), item.height())), flush=True)
                        print("ROW_LAYOUT_AFTER_ENSURE", diagnostic_frames[0], row_index, [details(node) for node in chain], flush=True)
                        try:
                            wait_for_native_layout(window, lambda: [parent, item])
                            print("ROW_LAYOUT_AFTER_PAINTS", diagnostic_frames[0], row_index, [details(node) for node in chain], flush=True)
                        except Exception as error:
                            print("ROW_LAYOUT_AFTER_PAINTS_FAILED", type(error).__name__, flush=True)
                        # Preserve the original sampled bound assertion below.

"""


def run_layout_diagnostic():
    """Run the unchanged scenario prefix with bound-preserving geometry probes."""
    source = BADGE_CHILD.replace(
        "                assert top.x() >= 1", _GEOMETRY_PROBE + "\n                assert top.x() >= 1"
    )
    source = source.replace(
        "                bottom = item.mapToItem(parent,QPointF(item.width(),item.height()))",
        "                bottom = item.mapToItem(parent,QPointF(item.width(),item.height()))\n"
        "                sampled_parent_size = (parent.width(), parent.height())",
    )
    source = source.replace(
        "assert bottom.x() <= parent.width()-1 and bottom.y() <= parent.height()-1",
        "assert bottom.x() <= sampled_parent_size[0]-1 and bottom.y() <= sampled_parent_size[1]-1",
    )
    source = source.replace(
        '            preferences = context.engine().rootContext().contextProperty("rowHeightPreferences")',
        '            preferences = context.engine().rootContext().contextProperty("rowHeightPreferences")\n'
        "            diagnostic_frames = [0]\n"
        "            def diagnostic_painted():\n"
        "                diagnostic_frames[0] += 1\n"
        "            window.frameSwapped.connect(diagnostic_painted)",
    )
    source = source.replace(
        '                                inside(edit,row)\n                                if scope=="ROUTE":',
        "                                inside(edit,row)\n"
        '                                if profile=="pi" and scope=="SWITCH" and size=="small" and row_index==6:\n'
        '                                    print("ROW6_PREFIX_COMPLETE", flush=True)\n'
        "                                    return\n"
        '                                if scope=="ROUTE":',
    )
    # Keep CPython's documented environment key exact for the failing hash seed.
    # noinspection SpellCheckingInspection
    return run_native_program(source, environment={"PYTHONHASHSEED": "12102"}, timeout=180)
