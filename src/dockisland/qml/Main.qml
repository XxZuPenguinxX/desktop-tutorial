import QtQuick
import QtQuick.Window

// Phase 1A: an ordinary frameless window (not an AppBar yet). Real placement arrives in 2A/2B.
Window {
    id: win
    objectName: "mainWindow"
    visible: !bridge.fullscreen
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    width: 420
    height: 120
    x: (Screen.width - width) / 2
    y: 8

    Island {
        objectName: "island"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
    }
}
