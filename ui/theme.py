"""Blender Deep Dark Blue/Grey theme, QSS stylesheet, and segmented UI controls."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# Blender Deep Dark Blue/Grey Palette
BG_WINDOW = "#121212"
BG_PANEL = "#181818"
BORDER_PANEL = "#2b2b2b"
BORDER_ACTIVE = "#4778bd"

BG_INPUT = "#151515"
BG_INPUT_HOVER = "#1e1e1e"
BORDER_INPUT = "#2c2c2c"

BG_BUTTON = "#363636"
BG_BUTTON_HOVER = "#434343"
BG_BUTTON_PRESSED = "#2c2c2c"
BG_BUTTON_DISABLED = "#242424"

ACCENT_BLUE = "#4778bd"
ACCENT_BLUE_HOVER = "#5588ce"
ACCENT_BLUE_PRESSED = "#3a66a3"

TEXT_PRIMARY = "#e4e4e4"
TEXT_ON_ACCENT = "#ffffff"
TEXT_SECONDARY = "#757575"

SEGMENT_DIVIDER = "#1a1a1a"
TRACK_DARK = "#151515"
TRACK_MUTED = "#282828"
CHECKBOX_BG = "#262626"
CHECKBOX_BORDER = "#3a3a3a"

def get_asset_path(filename: str) -> Path:
    """Resolve a UI asset path in both source and PyInstaller frozen builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "ui" / "assets" / filename
        if bundled.is_file():
            return bundled
    return Path(__file__).resolve().parent / "assets" / filename


def _asset_url(filename: str) -> str:
    return get_asset_path(filename).as_posix()


def build_dark_palette() -> QPalette:
    """Create a matching dark QPalette as a consistent fallback for native dialogs."""
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BG_WINDOW))
    palette.setColor(QPalette.WindowText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.Base, QColor(BG_INPUT))
    palette.setColor(QPalette.AlternateBase, QColor(BG_PANEL))
    palette.setColor(QPalette.ToolTipBase, QColor(BG_PANEL))
    palette.setColor(QPalette.ToolTipText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.Text, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.PlaceholderText, QColor(TEXT_SECONDARY))
    palette.setColor(QPalette.Button, QColor(BG_BUTTON))
    palette.setColor(QPalette.ButtonText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.BrightText, QColor(TEXT_ON_ACCENT))
    palette.setColor(QPalette.Highlight, QColor(ACCENT_BLUE))
    palette.setColor(QPalette.HighlightedText, QColor(TEXT_ON_ACCENT))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(TEXT_SECONDARY))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(TEXT_SECONDARY))
    palette.setColor(QPalette.Disabled, QPalette.WindowText, QColor(TEXT_SECONDARY))
    return palette


def get_stylesheet() -> str:
    """Return the complete Blender Deep Dark Blue/Grey QSS stylesheet."""
    checkmark_path = _asset_url("checkmark.svg")
    chevron_down_path = _asset_url("chevron_down.svg")

    return f"""
    /* Base Window & Typography */
    QWidget {{
        background-color: {BG_WINDOW};
        color: {TEXT_PRIMARY};
        font-family: "Inter", "Noto Sans", "Ubuntu", "Cantarell", "DejaVu Sans", sans-serif;
        font-size: 12px;
        selection-background-color: {ACCENT_BLUE};
        selection-color: {TEXT_ON_ACCENT};
    }}

    QMainWindow, QDialog {{
        background-color: {BG_WINDOW};
    }}

    /* Panel / Card Surfaces */
    QFrame[card="true"] {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_PANEL};
        border-radius: 5px;
    }}

    QFrame[card="true"][activeCard="true"] {{
        border: 1px solid {BORDER_ACTIVE};
    }}

    QFrame[card="true"] QWidget[transparentBg="true"] {{
        background-color: transparent;
    }}

    /* Labels */
    QLabel {{
        color: {TEXT_PRIMARY};
        background-color: transparent;
        border: none;
    }}

    QLabel[role="secondary"] {{
        color: {TEXT_SECONDARY};
        font-size: 12px;
    }}

    QLabel[role="formLabel"] {{
        color: #c8c8c8;
        font-size: 12px;
    }}

    QLabel[role="sectionTitle"] {{
        color: {TEXT_PRIMARY};
        font-size: 12px;
        font-weight: 600;
    }}

    QLabel[role="badge"] {{
        background-color: {BG_INPUT};
        border: 1px solid {BORDER_INPUT};
        border-radius: 3px;
        color: #b8b8b8;
        padding: 2px 7px;
        font-size: 11px;
    }}

    QLabel[role="badgeActive"] {{
        background-color: {ACCENT_BLUE};
        border: 1px solid {ACCENT_BLUE};
        border-radius: 3px;
        color: {TEXT_ON_ACCENT};
        padding: 2px 7px;
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel[role="timecodeReadout"] {{
        background-color: {BG_INPUT};
        border: 1px solid {BORDER_INPUT};
        border-radius: 4px;
        color: {TEXT_PRIMARY};
        padding: 3px 8px;
        font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", "DejaVu Sans Mono", monospace;
        font-size: 12px;
    }}

    /* Recessed Text Inputs & Timecode Fields */
    QLineEdit {{
        background-color: {BG_INPUT};
        border: 1px solid {BORDER_INPUT};
        border-radius: 4px;
        color: {TEXT_PRIMARY};
        padding: 4px 8px;
        min-height: 20px;
    }}

    QLineEdit:hover {{
        background-color: {BG_INPUT_HOVER};
    }}

    QLineEdit:focus {{
        border: 1px solid {BORDER_ACTIVE};
        background-color: {BG_INPUT};
    }}

    QLineEdit:disabled {{
        color: {TEXT_SECONDARY};
        background-color: #141414;
        border: 1px solid #242424;
    }}

    QLineEdit[timecode="true"] {{
        font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", "DejaVu Sans Mono", monospace;
        font-size: 12px;
        padding: 3px 6px;
        min-height: 18px;
    }}

    /* Recessed Log View */
    QPlainTextEdit[logView="true"] {{
        background-color: {BG_INPUT};
        border: 1px solid {BORDER_INPUT};
        border-radius: 4px;
        color: #d4d4d4;
        padding: 6px;
        font-family: "JetBrains Mono", "Fira Code", "Ubuntu Mono", "DejaVu Sans Mono", monospace;
        font-size: 11px;
    }}

    /* ComboBox */
    QComboBox {{
        background-color: {BG_BUTTON};
        border: 1px solid #252525;
        border-radius: 4px;
        color: {TEXT_PRIMARY};
        padding: 4px 24px 4px 8px;
        min-height: 20px;
    }}

    QComboBox:hover {{
        background-color: {BG_BUTTON_HOVER};
    }}

    QComboBox:focus {{
        border: 1px solid {BORDER_ACTIVE};
    }}

    QComboBox:disabled {{
        background-color: {BG_BUTTON_DISABLED};
        color: {TEXT_SECONDARY};
    }}

    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 20px;
        border: none;
        background: transparent;
    }}

    QComboBox::down-arrow {{
        image: url("{chevron_down_path}");
        width: 10px;
        height: 10px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {BG_PANEL};
        border: 1px solid {BORDER_PANEL};
        color: {TEXT_PRIMARY};
        selection-background-color: {ACCENT_BLUE};
        selection-color: {TEXT_ON_ACCENT};
        outline: 0;
        padding: 2px;
    }}

    /* Standard Buttons */
    QPushButton {{
        background-color: {BG_BUTTON};
        border: 1px solid #242424;
        border-radius: 4px;
        color: {TEXT_PRIMARY};
        padding: 5px 12px;
        min-height: 18px;
    }}

    QPushButton:hover {{
        background-color: {BG_BUTTON_HOVER};
    }}

    QPushButton:pressed {{
        background-color: {BG_BUTTON_PRESSED};
    }}

    QPushButton:disabled {{
        background-color: {BG_BUTTON_DISABLED};
        color: {TEXT_SECONDARY};
        border: 1px solid #1f1f1f;
    }}

    QPushButton:checked {{
        background-color: {ACCENT_BLUE};
        border: 1px solid {ACCENT_BLUE};
        color: {TEXT_ON_ACCENT};
    }}

    QPushButton:checked:hover {{
        background-color: {ACCENT_BLUE_HOVER};
        border: 1px solid {ACCENT_BLUE_HOVER};
    }}

    QPushButton:checked:pressed {{
        background-color: {ACCENT_BLUE_PRESSED};
        border: 1px solid {ACCENT_BLUE_PRESSED};
    }}

    /* Primary Highlight Buttons */
    QPushButton[primary="true"] {{
        background-color: {ACCENT_BLUE};
        border: 1px solid {ACCENT_BLUE};
        color: {TEXT_ON_ACCENT};
        font-weight: 600;
    }}

    QPushButton[primary="true"]:hover {{
        background-color: {ACCENT_BLUE_HOVER};
        border: 1px solid {ACCENT_BLUE_HOVER};
    }}

    QPushButton[primary="true"]:pressed {{
        background-color: {ACCENT_BLUE_PRESSED};
        border: 1px solid {ACCENT_BLUE_PRESSED};
    }}

    QPushButton[primary="true"]:disabled {{
        background-color: {BG_BUTTON_DISABLED};
        border: 1px solid #1f1f1f;
        color: {TEXT_SECONDARY};
    }}

    /* Compact Secondary / Header Buttons */
    QPushButton[compact="true"] {{
        padding: 3px 9px;
        min-height: 16px;
        font-size: 12px;
    }}

    QPushButton[chevronHeader="true"] {{
        background-color: transparent;
        border: none;
        border-radius: 3px;
        color: {TEXT_PRIMARY};
        text-align: left;
        padding: 3px 6px;
        font-weight: 600;
    }}

    QPushButton[chevronHeader="true"]:hover {{
        background-color: #222222;
    }}

    /* Blender-style Segmented Toggle Buttons */
    QPushButton[segment="true"] {{
        background-color: {BG_BUTTON};
        color: {TEXT_PRIMARY};
        border-top: 1px solid {SEGMENT_DIVIDER};
        border-bottom: 1px solid {SEGMENT_DIVIDER};
        border-left: 1px solid {SEGMENT_DIVIDER};
        border-right: none;
        border-radius: 0px;
        padding: 4px 11px;
        min-height: 18px;
    }}

    QPushButton[segment="true"]:hover {{
        background-color: {BG_BUTTON_HOVER};
    }}

    QPushButton[segment="true"]:pressed {{
        background-color: {BG_BUTTON_PRESSED};
    }}

    QPushButton[segment="true"]:checked {{
        background-color: {ACCENT_BLUE};
        color: {TEXT_ON_ACCENT};
        font-weight: 600;
    }}

    QPushButton[segment="true"]:checked:hover {{
        background-color: {ACCENT_BLUE_HOVER};
    }}

    QPushButton[segment="true"]:checked:pressed {{
        background-color: {ACCENT_BLUE_PRESSED};
    }}

    QPushButton[segment="true"]:disabled {{
        background-color: {BG_BUTTON_DISABLED};
        color: {TEXT_SECONDARY};
    }}

    QPushButton[segment="true"][segmentPos="first"] {{
        border-top-left-radius: 4px;
        border-bottom-left-radius: 4px;
        border-top-right-radius: 0px;
        border-bottom-right-radius: 0px;
    }}

    QPushButton[segment="true"][segmentPos="middle"] {{
        border-radius: 0px;
    }}

    QPushButton[segment="true"][segmentPos="last"] {{
        border-top-left-radius: 0px;
        border-bottom-left-radius: 0px;
        border-top-right-radius: 4px;
        border-bottom-right-radius: 4px;
        border-right: 1px solid {SEGMENT_DIVIDER};
    }}

    QPushButton[segment="true"][segmentPos="only"] {{
        border-radius: 4px;
        border-right: 1px solid {SEGMENT_DIVIDER};
    }}

    /* Checkboxes (15x15px rounded square, #262626 unchecked, #4778bd checked) */
    QCheckBox {{
        spacing: 7px;
        color: {TEXT_PRIMARY};
        background-color: transparent;
    }}

    QCheckBox:disabled {{
        color: {TEXT_SECONDARY};
    }}

    QCheckBox::indicator {{
        width: 15px;
        height: 15px;
        border-radius: 3px;
        background-color: {CHECKBOX_BG};
        border: 1px solid {CHECKBOX_BORDER};
    }}

    QCheckBox::indicator:hover {{
        border: 1px solid #525252;
    }}

    QCheckBox::indicator:checked {{
        background-color: {ACCENT_BLUE};
        border: 1px solid {ACCENT_BLUE};
        image: url("{checkmark_path}");
    }}

    QCheckBox::indicator:checked:hover {{
        background-color: {ACCENT_BLUE_HOVER};
        border: 1px solid {ACCENT_BLUE_HOVER};
    }}

    QCheckBox::indicator:disabled {{
        background-color: #1f1f1f;
        border: 1px solid #2b2b2b;
    }}

    /* Progress Bar */
    QProgressBar {{
        background-color: {TRACK_DARK};
        border: 1px solid {BORDER_INPUT};
        border-radius: 4px;
        text-align: center;
        color: {TEXT_ON_ACCENT};
        font-size: 11px;
        font-weight: 600;
        min-height: 18px;
        max-height: 18px;
    }}

    QProgressBar::chunk {{
        background-color: {ACCENT_BLUE};
        border-radius: 3px;
    }}

    /* Volume Mini Slider */
    QSlider::groove:horizontal {{
        background: {TRACK_MUTED};
        height: 4px;
        border-radius: 2px;
    }}

    QSlider::sub-page:horizontal {{
        background: {ACCENT_BLUE};
        height: 4px;
        border-radius: 2px;
    }}

    QSlider::handle:horizontal {{
        background: #d0d0d0;
        border: 1px solid #1a1a1a;
        width: 10px;
        height: 10px;
        margin: -4px 0;
        border-radius: 5px;
    }}

    QSlider::handle:horizontal:hover {{
        background: {TEXT_ON_ACCENT};
    }}

    /* Scrollbars */
    QScrollBar:vertical {{
        background: {BG_INPUT};
        width: 10px;
        margin: 0px;
        border: none;
    }}

    QScrollBar::handle:vertical {{
        background: #363636;
        min-height: 24px;
        border-radius: 4px;
        margin: 1px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: #4a4a4a;
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
        height: 0px;
    }}

    QScrollBar:horizontal {{
        background: {BG_INPUT};
        height: 10px;
        margin: 0px;
        border: none;
    }}

    QScrollBar::handle:horizontal {{
        background: #363636;
        min-width: 24px;
        border-radius: 4px;
        margin: 1px;
    }}

    QScrollBar::handle:horizontal:hover {{
        background: #4a4a4a;
    }}

    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: none;
        width: 0px;
    }}

    /* Tooltips & Message Boxes */
    QToolTip {{
        background-color: {BG_PANEL};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_PANEL};
        padding: 4px 6px;
        font-size: 11px;
    }}

    QMessageBox {{
        background-color: {BG_PANEL};
    }}

    QMessageBox QLabel {{
        background-color: transparent;
        color: {TEXT_PRIMARY};
    }}
    """


class SegmentedControl(QWidget):
    """Blender-style flush horizontal segmented toggle strip."""

    selectionChanged = Signal(str)

    def __init__(
        self,
        options: Iterable[str] = (),
        selected: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("transparentBg", True)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.buttonClicked.connect(self._on_button_clicked)

        self._buttons: list[QPushButton] = []
        self._options: list[str] = []

        if options:
            self.set_options(options, selected=selected)

    def set_options(
        self, options: Iterable[str], selected: Optional[str] = None
    ) -> None:
        """Replace all segments and select the requested option (or the first)."""
        new_options = list(options)
        for btn in self._buttons:
            self._group.removeButton(btn)
            self._layout.removeWidget(btn)
            btn.deleteLater()
        self._buttons.clear()
        self._options = new_options

        count = len(new_options)
        for idx, label in enumerate(new_options):
            btn = QPushButton(label, self)
            btn.setCheckable(True)
            btn.setProperty("segment", True)
            if count == 1:
                pos = "only"
            elif idx == 0:
                pos = "first"
            elif idx == count - 1:
                pos = "last"
            else:
                pos = "middle"
            btn.setProperty("segmentPos", pos)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setCursor(Qt.PointingHandCursor)

            self._group.addButton(btn)
            self._layout.addWidget(btn)
            self._buttons.append(btn)

        if not self._buttons:
            return

        target = selected if selected in new_options else new_options[0]
        self.set_current_value(target, emit_signal=False)

    def current_value(self) -> str:
        """Return the label of the currently selected segment."""
        checked = self._group.checkedButton()
        if checked is not None:
            return checked.text()
        return self._options[0] if self._options else ""

    def set_current_value(self, value: str, emit_signal: bool = False) -> None:
        """Select the segment matching value."""
        for btn in self._buttons:
            if btn.text() == value:
                was_checked = btn.isChecked()
                btn.setChecked(True)
                if emit_signal and not was_checked:
                    self.selectionChanged.emit(value)
                return

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802
        super().setEnabled(enabled)
        for btn in self._buttons:
            btn.setEnabled(enabled)

    def _on_button_clicked(self, button: QPushButton) -> None:
        self.selectionChanged.emit(button.text())


class CollapsibleLogSection(QFrame):
    """Collapsible terminal log card with a Blender-style '>' / 'v' chevron header."""

    toggled = Signal(bool)

    def __init__(self, title: str = "Log Output", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self._title = title
        self._expanded = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self._toggle_btn = QPushButton(self)
        self._toggle_btn.setProperty("chevronHeader", True)
        self._toggle_btn.setCursor(Qt.PointingHandCursor)
        self._toggle_btn.clicked.connect(self.toggle)

        self._clear_btn = QPushButton("Clear", self)
        self._clear_btn.setProperty("compact", True)
        self._clear_btn.setCursor(Qt.PointingHandCursor)
        self._clear_btn.setToolTip("Clear log output")
        self._clear_btn.clicked.connect(self.clear)
        self._clear_btn.setVisible(False)

        header_row.addWidget(self._toggle_btn, 1)
        header_row.addWidget(self._clear_btn, 0)
        layout.addLayout(header_row)

        self._log_edit = QPlainTextEdit(self)
        self._log_edit.setProperty("logView", True)
        self._log_edit.setReadOnly(True)
        self._log_edit.setMaximumBlockCount(4000)
        self._log_edit.setMinimumHeight(130)
        self._log_edit.setMaximumHeight(200)
        self._log_edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        mono = QFont("Monospace")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSize(9)
        self._log_edit.setFont(mono)
        self._log_edit.setVisible(False)

        layout.addWidget(self._log_edit)
        self._update_header_text()

    def _update_header_text(self) -> None:
        chevron = "v" if self._expanded else ">"
        self._toggle_btn.setText(f"{chevron}  {self._title}")

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        if self._expanded == expanded:
            return
        self._expanded = expanded
        self._log_edit.setVisible(expanded)
        self._clear_btn.setVisible(expanded)
        self._update_header_text()
        self.toggled.emit(expanded)

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def append_line(self, text: str) -> None:
        self._log_edit.appendPlainText(text)
        scrollbar = self._log_edit.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def clear(self) -> None:
        self._log_edit.clear()
