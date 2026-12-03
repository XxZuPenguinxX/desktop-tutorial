import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    property bool expanded: false
    implicitWidth: expanded ? 360 : row.implicitWidth + Theme.spaceL * 2
    implicitHeight: expanded ? 96 : 32
    radius: Math.min(height / 2, 24)
    color: Theme.surface

    Behavior on implicitWidth {
        NumberAnimation { duration: Theme.spatialDefault; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.curveSpatialDefault }
    }
    Behavior on implicitHeight {
        NumberAnimation { duration: Theme.spatialDefault; easing.type: Easing.BezierSpline; easing.bezierCurve: Theme.curveSpatialDefault }
    }

    RowLayout {
        id: row
        anchors.centerIn: parent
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
            visible: bridge.batteryPercent >= 0
            text: (bridge.batteryCharging ? "+" : "") + bridge.batteryPercent + "%"
            color: bridge.batteryPercent <= 15 && !bridge.batteryCharging ? Theme.danger : Theme.textColor
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontSize
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        onClicked: root.expanded = !root.expanded
    }
}
