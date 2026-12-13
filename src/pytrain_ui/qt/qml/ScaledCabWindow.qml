import QtQuick
import QtQuick.Controls

CabWindow {
    id: host
    // Keep physical display dimensions while laying out controls in logical units.
    property real interfaceScale: typeof cabScaleBy !== "undefined" ? cabScaleBy : 1.0
    default property alias scaledContent: surface.data
    data: [
        Item {
            id: surface
            objectName: "cabScaledSurface"
            width: host.width / host.interfaceScale
            height: host.height / host.interfaceScale
            scale: host.interfaceScale
            transformOrigin: Item.TopLeft
        },
        Scale {
            id: popupScale
            xScale: host.interfaceScale
            yScale: host.interfaceScale
        }
    ]
    // Popup items live in the window overlay, outside the scaled content tree.
    Overlay.overlay.transform: popupScale
    // Anchors also retain the logical bounds when Qt resizes its overlay.
    Overlay.overlay.anchors.fill: surface
}
