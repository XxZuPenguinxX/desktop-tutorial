"""Design tokens exposed to QML as context property `Theme`. Values derive from config."""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal

from .config import Config

PALETTES = {
    "dark": {"surface": "#CC15161A", "text": "#E6E1E5", "danger": "#F2B8B5"},
    "light": {"surface": "#CCFEF7FF", "text": "#1D1B20", "danger": "#B3261E"},
}

# Material 3 Expressive base durations (ms) and curves (x1,y1,x2,y2 + endpoint for QML)
SPATIAL = {"fast": 350, "default": 500, "slow": 650}
EFFECTS = {"fast": 150, "default": 200, "slow": 300}
CURVE_SPATIAL_DEFAULT = [0.38, 1.21, 0.22, 1.0, 1.0, 1.0]
CURVE_EFFECTS_DEFAULT = [0.34, 0.8, 0.34, 1.0, 1.0, 1.0]


class ThemeTokens(QObject):
    changed = Signal()

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cfg = config
        self.refresh(emit=False)

    def refresh(self, emit: bool = True) -> None:
        c = self._cfg
        pal = PALETTES.get(c.get("theme.mode"), PALETTES["dark"])
        self._surface, self._text, self._danger = pal["surface"], pal["text"], pal["danger"]
        accent = str(c.get("theme.accent"))
        self._accent = accent if accent.startswith("#") and len(accent) in (4, 7, 9) else "#D0BCFF"
        self._radius_scale = max(0.0, float(c.get("theme.radius_scale")))
        reduce = bool(c.get("theme.reduce_motion"))
        scale = 0.0 if reduce else max(0.0, float(c.get("theme.motion_scale")))
        self._motion = {f"spatial_{k}": int(v * scale) for k, v in SPATIAL.items()}
        self._motion.update({f"effects_{k}": int(v * scale) for k, v in EFFECTS.items()})
        if emit:
            self.changed.emit()

    surface = Property(str, lambda s: s._surface, notify=changed)
    textColor = Property(str, lambda s: s._text, notify=changed)
    accent = Property(str, lambda s: s._accent, notify=changed)
    danger = Property(str, lambda s: s._danger, notify=changed)
    radiusScale = Property(float, lambda s: s._radius_scale, notify=changed)
    spatialFast = Property(int, lambda s: s._motion["spatial_fast"], notify=changed)
    spatialDefault = Property(int, lambda s: s._motion["spatial_default"], notify=changed)
    spatialSlow = Property(int, lambda s: s._motion["spatial_slow"], notify=changed)
    effectsFast = Property(int, lambda s: s._motion["effects_fast"], notify=changed)
    effectsDefault = Property(int, lambda s: s._motion["effects_default"], notify=changed)
    effectsSlow = Property(int, lambda s: s._motion["effects_slow"], notify=changed)
    curveSpatialDefault = Property("QVariantList", lambda s: CURVE_SPATIAL_DEFAULT, constant=True)
    curveEffectsDefault = Property("QVariantList", lambda s: CURVE_EFFECTS_DEFAULT, constant=True)
    spaceS = Property(int, lambda s: 8, constant=True)
    spaceM = Property(int, lambda s: 12, constant=True)
    spaceL = Property(int, lambda s: 16, constant=True)
    fontSize = Property(int, lambda s: 13, constant=True)
    fontFamily = Property(str, lambda s: "Segoe UI", constant=True)
