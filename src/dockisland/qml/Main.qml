import QtQuick
import QtQuick.Window

// Frameless overlay window. Python (IslandPlacer) decides the screen and position; the AppBar (if enabled)
// is owned by the watchdog process. Hidden while an app is fullscreen (bridge.fullscreen).
Window {
    id: win
    objectName: "mainWindow"
    visible: !bridge.fullscreen
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    width: 420
    height: 120

    Island {
        objectName: "island"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
    }
}
