from __future__ import annotations

from datetime import datetime

STRINGS = {
    "vi": {"safe_mode": "CHẾ ĐỘ AN TOÀN", "charging": "Đang sạc", "no_battery": "Không có pin"},
    "en": {"safe_mode": "SAFE MODE", "charging": "Charging", "no_battery": "No battery"},
}
WEEKDAYS = {
    "vi": ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]


def tr(lang: str, key: str) -> str:
    table = STRINGS.get(lang) or STRINGS["en"]
    return table.get(key) or STRINGS["en"].get(key, key)


def format_date(dt: datetime, lang: str) -> str:
    wd = (WEEKDAYS.get(lang) or WEEKDAYS["en"])[dt.weekday()]
    if lang == "vi":
        return f"{wd}, {dt.day} tháng {dt.month}"
    return f"{wd}, {MONTHS_EN[dt.month - 1]} {dt.day}"
