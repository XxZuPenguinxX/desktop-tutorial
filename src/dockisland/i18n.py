from __future__ import annotations

from datetime import datetime

STRINGS = {
    "vi": {
        "safe_mode": "CHẾ ĐỘ AN TOÀN", "charging": "Đang sạc", "no_battery": "Không có pin",
        "tray_report": "Báo lỗi…", "tray_restart": "Khởi động lại", "tray_safe": "Khởi động lại ở chế độ an toàn",
        "tray_quit": "Thoát",
        "tray_fixed": "Dành chỗ cho island (AppBar)",
        "watchdog_lost": "Tiến trình giám sát của DockIsland đã dừng. Chế độ dành chỗ đã tắt; khởi động lại DockIsland để bật lại.",
        "crash_text": "DockIsland gặp lỗi và đã dừng. Taskbar và máy không bị ảnh hưởng. Bạn có thể tạo gói báo lỗi để gửi, hoặc khởi động lại.",
        "crash_report": "Tạo gói báo lỗi", "crash_restart": "Khởi động lại", "crash_safe": "Chế độ an toàn",
        "crash_close": "Đóng",
        "rescue_done": "DockIsland đã được dừng bằng phím cứu hộ. Taskbar và vùng làm việc đã được khôi phục.",
        "hung_done": "DockIsland không phản hồi nên đã bị dừng. Taskbar và vùng làm việc đã được khôi phục.",
    },
    "en": {
        "safe_mode": "SAFE MODE", "charging": "Charging", "no_battery": "No battery",
        "tray_report": "Report a bug…", "tray_restart": "Restart", "tray_safe": "Restart in safe mode",
        "tray_quit": "Quit",
        "tray_fixed": "Reserve space for the island (AppBar)",
        "watchdog_lost": "DockIsland's watchdog process stopped. Space reservation is off; restart DockIsland to turn it back on.",
        "crash_text": "DockIsland hit an error and stopped. Your taskbar and PC are not affected. You can create a report to send, or restart.",
        "crash_report": "Create bug report", "crash_restart": "Restart", "crash_safe": "Safe mode",
        "crash_close": "Close",
        "rescue_done": "DockIsland was stopped by the rescue hotkey. Your taskbar and work area were restored.",
        "hung_done": "DockIsland stopped responding and was ended. Your taskbar and work area were restored.",
    },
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
