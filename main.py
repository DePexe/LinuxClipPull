#!/usr/bin/env python3
"""LinuxClipPull — Native Linux (Wayland-compatible) video downloader and visual trimmer."""

from __future__ import annotations

import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import build_dark_palette, get_asset_path, get_stylesheet


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("LinuxClipPull")
    app.setApplicationDisplayName("LinuxClipPull")
    app.setDesktopFileName("linuxclippull")
    app.setStyle("Fusion")
    app.setPalette(build_dark_palette())
    app.setStyleSheet(get_stylesheet())

    icon_path = get_asset_path("icon.png")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()

    # Allow Ctrl+C in terminal to trigger a graceful window close
    signal.signal(signal.SIGINT, lambda *_: window.close())
    sig_timer = QTimer()
    sig_timer.start(250)
    sig_timer.timeout.connect(lambda: None)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
