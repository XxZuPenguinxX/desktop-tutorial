pragma Singleton
import QtQuick

// Design tokens. No hard-coded colors/durations/radii elsewhere (see docs: UI checklist).
QtObject {
    // Colors (dark default; real palette arrives in 4B)
    readonly property color surface: "#CC15161A"
    readonly property color textColor: "#E6E1E5"
    readonly property color accent: "#D0BCFF"
    readonly property color danger: "#F2B8B5"

    // Shape and spacing
    readonly property int radiusFull: 999
    readonly property int spaceS: 8
    readonly property int spaceM: 12
    readonly property int spaceL: 16
    readonly property int fontSize: 13
    readonly property string fontFamily: "Segoe UI"

    // Motion: Material 3 Expressive (spatial may overshoot, effects must not)
    readonly property int spatialFast: 350
    readonly property int spatialDefault: 500
    readonly property int spatialSlow: 650
    readonly property int effectsFast: 150
    readonly property int effectsDefault: 200
    readonly property int effectsSlow: 300
    readonly property var curveSpatialDefault: [0.38, 1.21, 0.22, 1.0, 1.0, 1.0]
    readonly property var curveEffectsDefault: [0.34, 0.8, 0.34, 1.0, 1.0, 1.0]
}
