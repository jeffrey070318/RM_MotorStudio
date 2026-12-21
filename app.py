"""Just A Frame · RM Motor Studio 启动入口（高分屏适配 + Windows 专属任务栏图标绑定）。"""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ui.icon_factory import build_app_qicon
from ui.main_window import MainWindow
from ui.theme import make_ui_font


def _set_windows_app_id() -> None:
    """设置独立 AppUserModelID，确保 Windows 任务栏显示专属图标而非 python.exe 默认白框。"""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RM.JustAFrame.MotorStudio")
        except Exception:
            pass


def main() -> int:
    _set_windows_app_id()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Just A Frame · RM Motor Studio")
    app.setFont(make_ui_font(10))
    app.setWindowIcon(build_app_qicon())
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
