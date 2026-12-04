import QtQuick
import QtQuick.Layouts

// Theme (context property) and bridge supply all values; no hard-coded colors/durations here.
Rectangle {
    id: root
    property bool expanded: false
    implicitWidth: expanded ? 360 : row.implicitWidth + Theme.spaceL * 2
    implicitHeight: expanded ? 96 : 32
    radius: Math.min(height / 2, 24 * Theme.radiusScale)
    color: Theme.surface

    Behavior on implicitWidth {
        NumberAnimation { duration: Theme.spatialDefault; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.curveSpatialDefault }
    }
    Behavior on implicitHeight {
        NumberAnimation { duration: Theme.spatialDefault; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.curveSpatialDefault }
    }
    Behavior on color { ColorAnimation { duration: Theme.effectsDefault } }

    RowLayout {
        id: row
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        height: 32
        spacing: Theme.spaceM
        Text {
            objectName: "clockText"
            text: bridge.clock
            color: Theme.textColor
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSize
            font.weight: Font.Medium
        }
        Text {
            objectName: "batteryText"
            visible: bridge.showBattery && bridge.batteryPercent >= 0
            text: (bridge.batteryCharging ? "+" : "") + bridge.batteryPercent + "%"
            color: bridge.batteryPercent <= 15 && !bridge.batteryCharging ? Theme.danger : Theme.textColor
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSize
        }
        Text {
            objectName: "safeText"
            visible: bridge.safeMode
            text: bridge.safeText
            color: Theme.accent
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSize - 2
            font.weight: Font.Bold
        }
    }

    Text {
        objectName: "dateText"
        anchors.horizontalCenter: parent.horizontalCenter
        y: 44
        opacity: root.expanded ? 1 : 0
        text: bridge.dateText
        color: Theme.textColor
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontSize
        Behavior on opacity { NumberAnimation { duration: Theme.effectsDefault } }
    }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: (mouse) => {
            if (mouse.button === Qt.RightButton) bridge.showMenu()
            else root.expanded = !root.expanded
        }
    }
}
