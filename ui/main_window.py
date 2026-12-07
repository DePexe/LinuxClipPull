"""Main application window and dialogs for ClipPull."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.worker import (
    BinaryDownloadWorker,
    DownloadWorker,
    MetadataWorker,
    UpdateYtDlpWorker,
)
from core.ytdlp_manager import (
    AUDIO_FORMATS,
    BROWSER_CHOICES,
    MEDIA_MODES,
    RESOLUTIONS,
    VIDEO_FORMATS,
    DownloadOptions,
    YtDlpManager,
    default_output_directory,
    format_timecode,
    is_ffmpeg_available,
    parse_timecode,
    sanitize_filename,
)
from ui.range_slider import RangeSlider
from ui.theme import (
    BG_INPUT,
    BG_WINDOW,
    BORDER_INPUT,
    CollapsibleLogSection,
    SegmentedControl,
    get_asset_path,
)


class VideoPreviewWidget(QWidget):
    """Renders QMediaPlayer frames via QVideoSink so video scales cleanly inside any layout."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._frame_image: Optional[QImage] = None
        self._video_sink = QVideoSink(self)
        self._video_sink.videoFrameChanged.connect(self._on_frame_changed)
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def video_sink(self) -> QVideoSink:
        return self._video_sink

    def clear_frame(self) -> None:
        self._frame_image = None
        self.update()

    def _on_frame_changed(self, frame: QVideoFrame) -> None:
        if not frame.isValid():
            return
        img = frame.toImage()
        if not img.isNull():
            self._frame_image = img
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor(BG_WINDOW))

        if self._frame_image is not None and not self._frame_image.isNull():
            target = self._frame_image.size().scaled(
                self.size(), Qt.KeepAspectRatio
            )
            x = (self.width() - target.width()) // 2
            y = (self.height() - target.height()) // 2
            painter.drawImage(
                QRect(x, y, target.width(), target.height()),
                self._frame_image,
            )

        painter.end()


class ThumbnailPreviewWidget(QWidget):
    """Displays a scaled video thumbnail with a subtle fallback status banner."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pixmap: Optional[QPixmap] = None
        self._notice_text = (
            "Thumbnail Preview (direct stream unavailable) — timeline trimming active"
        )
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def set_thumbnail_bytes(self, data: bytes) -> None:
        pix = QPixmap()
        if data and pix.loadFromData(data):
            self._pixmap = pix
        else:
            self._pixmap = None
        self.update()

    def clear_thumbnail(self) -> None:
        self._pixmap = None
        self.update()

    def set_notice(self, text: str) -> None:
        self._notice_text = text
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor(BG_WINDOW))

        if self._pixmap is not None and not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            painter.setPen(QColor("#757575"))
            painter.drawText(
                self.rect(),
                Qt.AlignCenter,
                "Preview thumbnail unavailable — timeline trimming remains active.",
            )

        if self._notice_text:
            fm = painter.fontMetrics()
            text_w = fm.horizontalAdvance(self._notice_text)
            pad_x, pad_y = 10, 4
            pill_w = min(self.width() - 16, text_w + pad_x * 2)
            pill_h = fm.height() + pad_y * 2
            pill_rect = self.rect().adjusted(
                8, self.height() - pill_h - 8, -(self.width() - 8 - pill_w), -8
            )
            painter.setBrush(QColor(18, 18, 18, 210))
            painter.setPen(QColor(BORDER_INPUT))
            painter.drawRoundedRect(pill_rect, 4, 4)
            painter.setPen(QColor("#d4d4d4"))
            elided = fm.elidedText(
                self._notice_text, Qt.ElideRight, max(20, pill_w - pad_x * 2)
            )
            painter.drawText(pill_rect, Qt.AlignCenter, elided)

        painter.end()


class YtDlpSetupDialog(QDialog):
    """First-launch dialog that downloads the standalone Linux yt-dlp binary."""

    def __init__(
        self, manager: YtDlpManager, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._worker: Optional[BinaryDownloadWorker] = None
        self._installed = False

        self.setWindowTitle("LinuxClipPull — First Launch Setup")
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel("Downloading Standalone yt-dlp Binary", self)
        title.setProperty("role", "sectionTitle")
        layout.addWidget(title)

        self._desc = QLabel(
            f"LinuxClipPull manages its own yt-dlp binary at:\n{self._manager.binary_path}",
            self,
        )
        self._desc.setProperty("role", "secondary")
        self._desc.setWordWrap(True)
        layout.addWidget(self._desc)

        self._progress = QProgressBar(self)
        self._progress.setRange(0, 0)
        layout.addWidget(self._progress)

        self._status = QLabel("Connecting to GitHub Releases...", self)
        self._status.setProperty("role", "secondary")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        self._retry_btn = QPushButton("Retry", self)
        self._retry_btn.setProperty("primary", True)
        self._retry_btn.setVisible(False)
        self._retry_btn.clicked.connect(self._start_download)
        btn_row.addWidget(self._retry_btn)

        self._cancel_btn = QPushButton("Cancel", self)
        self._cancel_btn.clicked.connect(self._on_cancel)
        btn_row.addWidget(self._cancel_btn)

        layout.addLayout(btn_row)
        QTimer.singleShot(50, self._start_download)

    def was_installed(self) -> bool:
        return self._installed

    def _start_download(self) -> None:
        self._retry_btn.setVisible(False)
        self._cancel_btn.setEnabled(True)
        self._progress.setRange(0, 0)
        self._status.setText("Downloading yt-dlp_linux from GitHub...")

        self._worker = BinaryDownloadWorker(self._manager, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, downloaded: int, total: int) -> None:
        dl_mb = downloaded / (1024 * 1024)
        if total > 0:
            if self._progress.maximum() != 100:
                self._progress.setRange(0, 100)
            pct = min(100, int((downloaded / total) * 100))
            self._progress.setValue(pct)
            total_mb = total / (1024 * 1024)
            self._status.setText(
                f"Downloading yt-dlp ({dl_mb:.1f} MB / {total_mb:.1f} MB)..."
            )
        else:
            self._status.setText(f"Downloading yt-dlp ({dl_mb:.1f} MB)...")

    def _on_finished(self, path: str) -> None:
        self._installed = True
        self._progress.setRange(0, 100)
        self._progress.setValue(100)
        self._status.setText(f"Installed successfully to {path}")
        self.accept()

    def _on_failed(self, error_msg: str) -> None:
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._status.setText(error_msg)
        self._retry_btn.setVisible(True)
        self._cancel_btn.setEnabled(True)

    def _on_cancel(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._cancel_btn.setEnabled(False)
            self._status.setText("Cancelling download...")
            self._worker.cancel()
            self._worker.wait(3000)
        self.reject()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(3000)
        super().closeEvent(event)


class MainWindow(QMainWindow):
    """ClipPull primary window following the Blender Deep Dark Blue/Grey theme."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("LinuxClipPull")
        icon_path = get_asset_path("icon.png")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(940, 790)
        self.setMinimumSize(740, 630)

        self._manager = YtDlpManager()
        self._metadata_worker: Optional[MetadataWorker] = None
        self._download_worker: Optional[DownloadWorker] = None
        self._update_worker: Optional[UpdateYtDlpWorker] = None

        self._loaded_url: str = ""
        self._duration_ms: int = 0
        self._preview_live: bool = False
        self._preview_loaded_once: bool = False
        self._pending_seek_ms: Optional[int] = None
        self._saved_video_format: str = "MP4"
        self._saved_audio_format: str = "MP3"
        self._ytdlp_version: str = ""
        self._thumbnail_bytes: bytes = b""

        # Throttled seek timer for smooth scrubbing without flooding QtMultimedia
        self._seek_timer = QTimer(self)
        self._seek_timer.setSingleShot(True)
        self._seek_timer.setInterval(45)
        self._seek_timer.timeout.connect(self._flush_pending_seek)

        # Fallback timer if direct stream stalls while loading
        self._preview_timeout_timer = QTimer(self)
        self._preview_timeout_timer.setSingleShot(True)
        self._preview_timeout_timer.setInterval(20000)
        self._preview_timeout_timer.timeout.connect(self._on_preview_timeout)

        # Native QtMultimedia player (Wayland-native via QVideoWidget)
        self._player = QMediaPlayer(self)
        self._audio_output = QAudioOutput(self)
        self._audio_output.setVolume(0.8)
        self._player.setAudioOutput(self._audio_output)

        self._build_ui()
        self._connect_signals()
        self._update_trim_controls_enabled(False)

        QTimer.singleShot(50, self._run_startup_checks)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        root.addWidget(self._build_top_bar_card(), 0)
        root.addWidget(self._build_preview_card(), 1)
        root.addWidget(self._build_export_options_card(), 0)
        root.addWidget(self._build_progress_card(), 0)

        self._log_section = CollapsibleLogSection("Log Output", self)
        root.addWidget(self._log_section, 0)

    def _make_card(self) -> QFrame:
        card = QFrame(self)
        card.setProperty("card", True)
        return card

    def _build_top_bar_card(self) -> QFrame:
        card = self._make_card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(6)

        url_label = QLabel("URL:", card)
        url_label.setProperty("role", "formLabel")
        layout.addWidget(url_label)

        self._url_input = QLineEdit(card)
        self._url_input.setPlaceholderText(
            "Paste a video URL (YouTube, Vimeo, Twitch, or any yt-dlp supported site)..."
        )
        self._url_input.setClearButtonEnabled(True)
        layout.addWidget(self._url_input, 1)

        cookies_label = QLabel("Cookies:", card)
        cookies_label.setProperty("role", "formLabel")
        layout.addWidget(cookies_label)

        self._cookies_combo = QComboBox(card)
        self._cookies_combo.addItems(BROWSER_CHOICES)
        self._cookies_combo.setToolTip(
            "Pass browser cookies to yt-dlp (--cookies-from-browser) for age-restricted or login-only videos."
        )
        self._cookies_combo.setMinimumWidth(98)
        layout.addWidget(self._cookies_combo)

        self._load_btn = QPushButton("Load", card)
        self._load_btn.setProperty("primary", True)
        self._load_btn.setCursor(Qt.PointingHandCursor)
        self._load_btn.setMinimumWidth(68)
        self._load_btn.setToolTip("Fetch video metadata and preview stream")
        layout.addWidget(self._load_btn)

        self._update_btn = QPushButton("Check for Updates (yt-dlp)", card)
        self._update_btn.setCursor(Qt.PointingHandCursor)
        self._update_btn.setToolTip(
            f"Run self-update on standalone binary ({self._manager.binary_path})"
        )
        layout.addWidget(self._update_btn)

        return card

    def _build_preview_card(self) -> QFrame:
        card = self._make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # Metadata header strip
        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(8)

        self._title_label = QLabel("No media loaded", card)
        self._title_label.setProperty("role", "sectionTitle")
        self._title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        meta_row.addWidget(self._title_label, 1)

        self._meta_info_label = QLabel("", card)
        self._meta_info_label.setProperty("role", "secondary")
        meta_row.addWidget(self._meta_info_label, 0)

        self._preview_badge = QLabel("Idle", card)
        self._preview_badge.setProperty("role", "badge")
        meta_row.addWidget(self._preview_badge, 0)
        layout.addLayout(meta_row)

        # Video / Thumbnail preview container
        stage_frame = QFrame(card)
        stage_frame.setStyleSheet(
            f"QFrame {{ background-color: {BG_WINDOW}; border: 1px solid {BORDER_INPUT}; border-radius: 4px; }}"
        )
        stage_frame.setMinimumHeight(54)
        stage_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        stage_layout = QVBoxLayout(stage_frame)
        stage_layout.setContentsMargins(1, 1, 1, 1)

        self._preview_stack = QStackedWidget(stage_frame)
        self._preview_stack.setMinimumSize(0, 0)
        self._preview_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

        self._placeholder_label = QLabel(
            "Enter a video URL above and click Load to preview and trim.",
            self._preview_stack,
        )
        self._placeholder_label.setAlignment(Qt.AlignCenter)
        self._placeholder_label.setProperty("role", "secondary")
        self._placeholder_label.setStyleSheet(
            f"background-color: {BG_WINDOW}; color: #757575;"
        )
        self._placeholder_label.setMinimumSize(0, 0)
        self._placeholder_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

        self._video_widget = VideoPreviewWidget(self._preview_stack)
        self._player.setVideoSink(self._video_widget.video_sink())

        self._thumbnail_widget = ThumbnailPreviewWidget(self._preview_stack)

        self._preview_stack.addWidget(self._placeholder_label)  # index 0
        self._preview_stack.addWidget(self._video_widget)  # index 1
        self._preview_stack.addWidget(self._thumbnail_widget)  # index 2
        self._preview_stack.setCurrentIndex(0)

        stage_layout.addWidget(self._preview_stack)
        layout.addWidget(stage_frame, 1)

        # Custom 3-handle Range Slider
        self._range_slider = RangeSlider(card)
        layout.addWidget(self._range_slider)

        # Compact Timecode Row
        tc_row = QHBoxLayout()
        tc_row.setContentsMargins(0, 0, 0, 0)
        tc_row.setSpacing(6)

        in_lbl = QLabel("In:", card)
        in_lbl.setProperty("role", "formLabel")
        self._in_edit = QLineEdit("00:00:00.000", card)
        self._in_edit.setProperty("timecode", True)
        self._in_edit.setAlignment(Qt.AlignCenter)
        self._in_edit.setFixedWidth(104)
        self._in_edit.setToolTip("Trim start timecode (HH:MM:SS.ms)")

        cur_lbl = QLabel("Current:", card)
        cur_lbl.setProperty("role", "formLabel")
        self._current_tc_label = QLabel("00:00:00.000", card)
        self._current_tc_label.setProperty("role", "timecodeReadout")
        self._current_tc_label.setAlignment(Qt.AlignCenter)
        self._current_tc_label.setFixedWidth(104)
        self._current_tc_label.setToolTip("Current playhead timecode")

        out_lbl = QLabel("Out:", card)
        out_lbl.setProperty("role", "formLabel")
        self._out_edit = QLineEdit("00:00:00.000", card)
        self._out_edit.setProperty("timecode", True)
        self._out_edit.setAlignment(Qt.AlignCenter)
        self._out_edit.setFixedWidth(104)
        self._out_edit.setToolTip("Trim end timecode (HH:MM:SS.ms)")

        self._clip_len_label = QLabel("Selection: 00:00:00.000", card)
        self._clip_len_label.setProperty("role", "secondary")

        tc_row.addWidget(in_lbl)
        tc_row.addWidget(self._in_edit)
        tc_row.addSpacing(6)
        tc_row.addWidget(cur_lbl)
        tc_row.addWidget(self._current_tc_label)
        tc_row.addSpacing(6)
        tc_row.addWidget(out_lbl)
        tc_row.addWidget(self._out_edit)
        tc_row.addStretch(1)
        tc_row.addWidget(self._clip_len_label)
        layout.addLayout(tc_row)

        # Playback & Trim Controls Row
        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(6)

        self._play_btn = QPushButton("Play", card)
        self._play_btn.setProperty("compact", True)
        self._play_btn.setCursor(Qt.PointingHandCursor)
        self._play_btn.setMinimumWidth(72)
        self._play_btn.setToolTip("Play or pause preview playback")

        self._set_in_btn = QPushButton("Set In Here", card)
        self._set_in_btn.setProperty("compact", True)
        self._set_in_btn.setCursor(Qt.PointingHandCursor)
        self._set_in_btn.setToolTip("Set trim start (In) to current playhead position")

        self._set_out_btn = QPushButton("Set Out Here", card)
        self._set_out_btn.setProperty("compact", True)
        self._set_out_btn.setCursor(Qt.PointingHandCursor)
        self._set_out_btn.setToolTip("Set trim end (Out) to current playhead position")

        self._loop_btn = QPushButton("Loop Selection", card)
        self._loop_btn.setProperty("compact", True)
        self._loop_btn.setCheckable(True)
        self._loop_btn.setCursor(Qt.PointingHandCursor)
        self._loop_btn.setToolTip("Continuously loop preview playback between In and Out")

        self._reset_trim_btn = QPushButton("Reset Trim", card)
        self._reset_trim_btn.setProperty("compact", True)
        self._reset_trim_btn.setCursor(Qt.PointingHandCursor)
        self._reset_trim_btn.setToolTip("Reset trim handles to full video duration")

        self._mute_btn = QPushButton("Mute", card)
        self._mute_btn.setProperty("compact", True)
        self._mute_btn.setCheckable(True)
        self._mute_btn.setCursor(Qt.PointingHandCursor)
        self._mute_btn.setToolTip("Mute or unmute preview audio")

        self._volume_slider = QSlider(Qt.Horizontal, card)
        self._volume_slider.setRange(0, 100)
        self._volume_slider.setValue(80)
        self._volume_slider.setFixedWidth(78)
        self._volume_slider.setToolTip("Preview audio volume")

        ctrl_row.addWidget(self._play_btn)
        ctrl_row.addWidget(self._set_in_btn)
        ctrl_row.addWidget(self._set_out_btn)
        ctrl_row.addWidget(self._loop_btn)
        ctrl_row.addWidget(self._reset_trim_btn)
        ctrl_row.addStretch(1)
        ctrl_row.addWidget(self._mute_btn)
        ctrl_row.addWidget(self._volume_slider)
        layout.addLayout(ctrl_row)

        return card

    def _build_export_options_card(self) -> QFrame:
        card = self._make_card()
        grid = QGridLayout(card)
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)

        def make_form_label(text: str) -> QLabel:
            lbl = QLabel(text, card)
            lbl.setProperty("role", "formLabel")
            lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lbl.setFixedWidth(108)
            return lbl

        # Row 0: Media Mode
        grid.addWidget(make_form_label("Media Mode:"), 0, 0)
        self._mode_seg = SegmentedControl(MEDIA_MODES, selected="Video + Audio", parent=card)
        grid.addWidget(self._mode_seg, 0, 1)

        # Row 1: Output Format
        grid.addWidget(make_form_label("Output Format:"), 1, 0)
        self._format_seg = SegmentedControl(VIDEO_FORMATS, selected="MP4", parent=card)
        grid.addWidget(self._format_seg, 1, 1)

        # Row 2: Max Resolution (video modes only)
        self._resolution_label = make_form_label("Max Resolution:")
        self._resolution_seg = SegmentedControl(RESOLUTIONS, selected="Best", parent=card)
        grid.addWidget(self._resolution_label, 2, 0)
        grid.addWidget(self._resolution_seg, 2, 1)

        # Row 3: Trim Accuracy
        grid.addWidget(make_form_label("Trim Accuracy:"), 3, 0)
        acc_row = QHBoxLayout()
        acc_row.setContentsMargins(0, 0, 0, 0)
        acc_row.setSpacing(8)
        self._accurate_cut_cb = QCheckBox("Accurate Cut (Re-encode)", card)
        self._accurate_cut_cb.setCursor(Qt.PointingHandCursor)
        self._accurate_cut_cb.setToolTip(
            "When checked, passes --force-keyframes-at-cuts to yt-dlp for frame-accurate trimming (slower).\n"
            "When unchecked, uses fast keyframe-aligned cutting."
        )
        acc_hint = QLabel("Unchecked uses fast keyframe-aligned cutting", card)
        acc_hint.setProperty("role", "secondary")
        acc_row.addWidget(self._accurate_cut_cb)
        acc_row.addWidget(acc_hint)
        acc_row.addStretch(1)
        grid.addLayout(acc_row, 3, 1)

        # Row 4: Destination folder
        grid.addWidget(make_form_label("Destination:"), 4, 0)
        dest_row = QHBoxLayout()
        dest_row.setContentsMargins(0, 0, 0, 0)
        dest_row.setSpacing(6)
        self._dest_input = QLineEdit(default_output_directory(), card)
        self._dest_input.setToolTip("Folder where the downloaded file will be saved")
        self._browse_btn = QPushButton("Browse...", card)
        self._browse_btn.setProperty("compact", True)
        self._browse_btn.setCursor(Qt.PointingHandCursor)
        dest_row.addWidget(self._dest_input, 1)
        dest_row.addWidget(self._browse_btn, 0)
        grid.addLayout(dest_row, 4, 1)

        # Row 5: Output Filename
        grid.addWidget(make_form_label("Filename:"), 5, 0)
        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(6)
        self._filename_input = QLineEdit("", card)
        self._filename_input.setPlaceholderText("Output filename (auto-filled on Load)")
        self._ext_preview_label = QLabel(".mp4", card)
        self._ext_preview_label.setProperty("role", "badge")
        self._ext_preview_label.setMinimumWidth(46)
        self._ext_preview_label.setAlignment(Qt.AlignCenter)
        name_row.addWidget(self._filename_input, 1)
        name_row.addWidget(self._ext_preview_label, 0)
        grid.addLayout(name_row, 5, 1)

        return card

    def _build_progress_card(self) -> QFrame:
        self._progress_card = self._make_card()
        layout = QVBoxLayout(self._progress_card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(8)

        self._status_label = QLabel("Ready", self._progress_card)
        self._status_label.setProperty("role", "formLabel")
        self._transfer_label = QLabel("", self._progress_card)
        self._transfer_label.setProperty("role", "secondary")
        status_row.addWidget(self._status_label, 1)
        status_row.addWidget(self._transfer_label, 0)
        layout.addLayout(status_row)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(8)

        self._progress_bar = QProgressBar(self._progress_card)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFormat("%p%")
        action_row.addWidget(self._progress_bar, 1)

        self._cancel_btn = QPushButton("Cancel", self._progress_card)
        self._cancel_btn.setCursor(Qt.PointingHandCursor)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.setMinimumWidth(78)
        self._cancel_btn.setToolTip(
            "Stop the active operation and terminate yt-dlp and FFmpeg processes"
        )
        action_row.addWidget(self._cancel_btn)

        self._thumb_btn = QPushButton("Save Thumb", self._progress_card)
        self._thumb_btn.setCursor(Qt.PointingHandCursor)
        self._thumb_btn.setEnabled(False)
        self._thumb_btn.setMinimumWidth(94)
        self._thumb_btn.setToolTip(
            "Save only the loaded video thumbnail to the destination folder"
        )
        action_row.addWidget(self._thumb_btn)

        self._download_btn = QPushButton("Download", self._progress_card)
        self._download_btn.setProperty("primary", True)
        self._download_btn.setCursor(Qt.PointingHandCursor)
        self._download_btn.setMinimumWidth(104)
        self._download_btn.setToolTip("Download and convert media using current settings")
        action_row.addWidget(self._download_btn)

        layout.addLayout(action_row)
        return self._progress_card

    # ------------------------------------------------------------------
    # Signal Connections
    # ------------------------------------------------------------------
    def _connect_signals(self) -> None:
        self._url_input.returnPressed.connect(self._on_load_clicked)
        self._load_btn.clicked.connect(self._on_load_clicked)
        self._update_btn.clicked.connect(self._on_check_updates_clicked)

        # Range slider & timecode fields
        self._range_slider.inChanged.connect(self._on_slider_in_changed)
        self._range_slider.outChanged.connect(self._on_slider_out_changed)
        self._range_slider.playheadMoved.connect(self._on_slider_playhead_moved)
        self._range_slider.scrubRequested.connect(self._on_scrub_requested)
        self._range_slider.dragFinished.connect(self._on_drag_finished)

        self._in_edit.editingFinished.connect(self._on_in_edit_committed)
        self._out_edit.editingFinished.connect(self._on_out_edit_committed)

        # Playback & trim buttons
        self._play_btn.clicked.connect(self._on_play_pause_clicked)
        self._set_in_btn.clicked.connect(self._on_set_in_here)
        self._set_out_btn.clicked.connect(self._on_set_out_here)
        self._reset_trim_btn.clicked.connect(self._on_reset_trim)
        self._mute_btn.toggled.connect(self._on_mute_toggled)
        self._volume_slider.valueChanged.connect(self._on_volume_changed)

        # QtMultimedia player signals
        self._player.positionChanged.connect(self._on_player_position_changed)
        self._player.durationChanged.connect(self._on_player_duration_changed)
        self._player.playbackStateChanged.connect(self._on_playback_state_changed)
        self._player.mediaStatusChanged.connect(self._on_media_status_changed)
        self._player.errorOccurred.connect(self._on_player_error)

        # Export options
        self._mode_seg.selectionChanged.connect(self._on_media_mode_changed)
        self._format_seg.selectionChanged.connect(self._on_format_changed)
        self._browse_btn.clicked.connect(self._on_browse_folder)

        # Execution actions
        self._thumb_btn.clicked.connect(self._on_save_thumbnail_clicked)
        self._download_btn.clicked.connect(self._on_download_clicked)
        self._cancel_btn.clicked.connect(self._on_cancel_clicked)

    # ------------------------------------------------------------------
    # Startup Checks (FFmpeg + Standalone yt-dlp)
    # ------------------------------------------------------------------
    def _run_startup_checks(self) -> None:
        if not is_ffmpeg_available():
            self._log_section.append_line(
                "[Warning] ffmpeg was not found in system PATH."
            )
            QMessageBox.warning(
                self,
                "FFmpeg Not Found",
                "FFmpeg was not detected in your system PATH.\n\n"
                "FFmpeg is required for merging streams, trimming clips, and converting media formats.\n\n"
                "Install it on Ubuntu/Debian with:\n"
                "    sudo apt install ffmpeg",
            )
        else:
            self._log_section.append_line("[ClipPull] FFmpeg detected in system PATH.")

        if not self._manager.is_installed():
            self._log_section.append_line(
                f"[ClipPull] Standalone yt-dlp missing at {self._manager.binary_path}. Starting download..."
            )
            dlg = YtDlpSetupDialog(self._manager, self)
            dlg.exec()
            if not dlg.was_installed():
                self._status_label.setText("yt-dlp binary is not installed")
                self._log_section.append_line(
                    "[Warning] yt-dlp binary was not installed. Use 'Check for Updates (yt-dlp)' or restart ClipPull to download it."
                )
                return

        self._ytdlp_version = self._manager.get_version()
        if self._ytdlp_version:
            self._update_btn.setToolTip(
                f"Installed yt-dlp version: {self._ytdlp_version}\n"
                f"Binary: {self._manager.binary_path}\nClick to check for updates (-U)."
            )
            self._log_section.append_line(
                f"[ClipPull] Using standalone yt-dlp {self._ytdlp_version} ({self._manager.binary_path})"
            )
        else:
            self._log_section.append_line(
                f"[ClipPull] Standalone yt-dlp ready at {self._manager.binary_path}"
            )

    # ------------------------------------------------------------------
    # yt-dlp Self-Update
    # ------------------------------------------------------------------
    def _on_check_updates_clicked(self) -> None:
        if self._update_worker is not None and self._update_worker.isRunning():
            return

        if not self._manager.is_installed():
            dlg = YtDlpSetupDialog(self._manager, self)
            dlg.exec()
            if dlg.was_installed():
                self._ytdlp_version = self._manager.get_version()
                self._log_section.append_line(
                    f"[ClipPull] Installed yt-dlp {self._ytdlp_version}"
                )
            return

        self._update_btn.setEnabled(False)
        self._update_btn.setText("Checking...")
        self._status_label.setText("Checking yt-dlp for updates...")

        self._update_worker = UpdateYtDlpWorker(self._manager, self)
        self._update_worker.log_line.connect(self._log_section.append_line)
        self._update_worker.finished_result.connect(self._on_update_finished)
        self._update_worker.start()

    def _on_update_finished(self, success: bool, version: str, message: str) -> None:
        self._update_btn.setEnabled(True)
        self._update_btn.setText("Check for Updates (yt-dlp)")
        if version:
            self._ytdlp_version = version
            self._update_btn.setToolTip(
                f"Installed yt-dlp version: {version}\n"
                f"Binary: {self._manager.binary_path}\nClick to check for updates (-U)."
            )
        self._status_label.setText("Ready")

        if success:
            QMessageBox.information(self, "yt-dlp Update Status", message)
        else:
            QMessageBox.warning(self, "yt-dlp Update Failed", message)

    # ------------------------------------------------------------------
    # Metadata Fetching & Preview Loading
    # ------------------------------------------------------------------
    def _on_load_clicked(self) -> None:
        url = self._url_input.text().strip()
        if not url:
            QMessageBox.information(
                self, "Missing URL", "Please enter a video URL before clicking Load."
            )
            self._url_input.setFocus()
            return

        if not url.startswith(("http://", "https://")):
            QMessageBox.warning(
                self,
                "Invalid URL",
                "Please enter a valid HTTP or HTTPS video URL.",
            )
            self._url_input.setFocus()
            return

        if not self._manager.is_installed():
            dlg = YtDlpSetupDialog(self._manager, self)
            dlg.exec()
            if not dlg.was_installed():
                return

        if self._metadata_worker is not None and self._metadata_worker.isRunning():
            self._metadata_worker.cancel()
            self._metadata_worker.wait(2500)

        self._stop_preview_player()
        self._thumbnail_bytes = b""
        self._thumb_btn.setEnabled(False)
        self._thumbnail_widget.clear_thumbnail()
        self._preview_stack.setCurrentIndex(0)
        self._placeholder_label.setText("Loading video metadata and preview stream...")
        self._set_preview_badge("Loading...", active=True)
        self._title_label.setText("Loading metadata...")
        self._meta_info_label.setText("")
        self._update_trim_controls_enabled(False)

        self._load_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._status_label.setText("Fetching video metadata...")
        self._transfer_label.setText("")
        self._progress_bar.setRange(0, 0)

        cookies = self._cookies_combo.currentText()
        self._metadata_worker = MetadataWorker(
            self._manager, url, cookies_browser=cookies, parent=self
        )
        self._metadata_worker.log_line.connect(self._log_section.append_line)
        self._metadata_worker.metadata_ready.connect(self._on_metadata_ready)
        self._metadata_worker.thumbnail_ready.connect(self._on_thumbnail_ready)
        self._metadata_worker.failed.connect(self._on_metadata_failed)
        self._metadata_worker.finished.connect(self._on_metadata_thread_done)
        self._metadata_worker.start()

    def _on_metadata_ready(self, info: dict) -> None:
        self._loaded_url = self._url_input.text().strip()
        title = info.get("title", "Untitled Video")
        self._duration_ms = int(info.get("duration_ms", 0))
        formats_count = int(info.get("formats_count", 0))
        extractor = info.get("extractor", "")
        preview_url = info.get("preview_url", "")
        is_live = bool(info.get("is_live", False))

        self._title_label.setText(title)
        self._title_label.setToolTip(title)
        meta_parts = []
        if extractor:
            meta_parts.append(extractor)
        if self._duration_ms > 0:
            meta_parts.append(format_timecode(self._duration_ms))
        if formats_count > 0:
            meta_parts.append(f"{formats_count} formats")
        self._meta_info_label.setText("  •  ".join(meta_parts))

        self._filename_input.setText(info.get("safe_filename", "clippull_video"))

        # Initialize range slider & timecode fields from metadata duration
        self._range_slider.set_duration_ms(self._duration_ms, reset_range=True)
        self._sync_timecode_widgets()
        self._update_trim_controls_enabled(self._duration_ms > 0)

        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._status_label.setText("Metadata loaded — ready to trim or download")
        self._log_section.append_line(
            f"[ClipPull] Loaded '{title}' (duration: {format_timecode(self._duration_ms)}, formats: {formats_count})."
        )

        # Attempt direct native Wayland preview via QMediaPlayer
        if preview_url and not is_live:
            self._preview_live = True
            self._preview_loaded_once = False
            self._preview_stack.setCurrentIndex(1)
            self._set_preview_badge("Connecting Preview...", active=True)
            self._log_section.append_line(
                "[ClipPull] Loading lightweight preview stream into QtMultimedia player..."
            )
            self._player.setSource(QUrl(preview_url))
            self._preview_timeout_timer.start()
        else:
            reason = (
                "Live stream detected — using thumbnail preview."
                if is_live
                else "No direct preview stream found — using thumbnail preview."
            )
            self._activate_thumbnail_fallback(reason)

    def _on_thumbnail_ready(self, data: bytes) -> None:
        self._thumbnail_bytes = data
        self._thumbnail_widget.set_thumbnail_bytes(data)
        busy = self._download_worker is not None and self._download_worker.isRunning()
        self._thumb_btn.setEnabled(bool(data) and not busy)

    def _on_metadata_failed(self, error_msg: str) -> None:
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._status_label.setText("Failed to load URL")
        self._set_preview_badge("Error", active=False)
        self._title_label.setText("Failed to load media")
        self._placeholder_label.setText(
            "Unable to load video metadata. Verify the URL or inspect the Log Output panel."
        )
        self._preview_stack.setCurrentIndex(0)
        self._log_section.append_line(f"[Error] {error_msg}")
        QMessageBox.warning(
            self,
            "Failed to Load Video",
            f"Could not fetch metadata for the provided URL.\n\n{error_msg}",
        )

    def _on_metadata_thread_done(self) -> None:
        self._load_btn.setEnabled(True)
        if self._download_worker is None or not self._download_worker.isRunning():
            self._cancel_btn.setEnabled(False)
            if self._progress_bar.maximum() == 0:
                self._progress_bar.setRange(0, 100)
                self._progress_bar.setValue(0)

    # ------------------------------------------------------------------
    # QtMultimedia Playback & Mandatory Thumbnail Fallback
    # ------------------------------------------------------------------
    def _stop_preview_player(self) -> None:
        self._preview_timeout_timer.stop()
        self._seek_timer.stop()
        self._pending_seek_ms = None
        self._preview_live = False
        self._preview_loaded_once = False
        self._player.stop()
        self._player.setSource(QUrl())
        self._video_widget.clear_frame()
        self._play_btn.setText("Play")

    def _activate_thumbnail_fallback(self, reason: str) -> None:
        self._preview_timeout_timer.stop()
        self._preview_live = False
        self._player.stop()
        self._player.setSource(QUrl())
        self._video_widget.clear_frame()
        self._play_btn.setText("Play")
        self._play_btn.setEnabled(False)
        self._loop_btn.setEnabled(False)
        self._preview_stack.setCurrentIndex(2)
        self._set_preview_badge("Thumbnail Fallback", active=False)
        self._thumbnail_widget.set_notice(
            "Thumbnail Preview (direct playback unavailable) — timeline trimming active"
        )
        self._log_section.append_line(f"[ClipPull] {reason}")

    def _on_preview_timeout(self) -> None:
        if self._preview_live and not self._preview_loaded_once:
            self._activate_thumbnail_fallback(
                "Direct preview stream timed out; switched to thumbnail fallback."
            )

    def _on_player_error(self, error, error_string: str) -> None:
        if error == QMediaPlayer.NoError:
            return
        if self._preview_live:
            detail = error_string or str(error)
            self._activate_thumbnail_fallback(
                f"QtMultimedia preview error ({detail}); switched to thumbnail fallback."
            )

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if not self._preview_live:
            return

        if status in (
            QMediaPlayer.LoadedMedia,
            QMediaPlayer.BufferedMedia,
            QMediaPlayer.BufferingMedia,
        ):
            self._preview_timeout_timer.stop()
            if not self._preview_loaded_once:
                self._preview_loaded_once = True
                self._set_preview_badge("Live Preview", active=True)
                self._play_btn.setEnabled(True)
                self._loop_btn.setEnabled(True)
                # Prime the first frame cleanly on QVideoWidget without auto-playing
                self._player.pause()
                self._player.setPosition(self._range_slider.in_ms())
        elif status == QMediaPlayer.InvalidMedia:
            self._activate_thumbnail_fallback(
                "Stream format unsupported by QMediaPlayer; switched to thumbnail fallback."
            )
        elif status == QMediaPlayer.EndOfMedia:
            if self._loop_btn.isChecked() and self._range_slider.out_ms() > self._range_slider.in_ms():
                self._player.setPosition(self._range_slider.in_ms())
                self._player.play()

    def _on_player_duration_changed(self, duration: int) -> None:
        if duration > 0 and self._duration_ms <= 0:
            self._duration_ms = int(duration)
            self._range_slider.set_duration_ms(self._duration_ms, reset_range=True)
            self._sync_timecode_widgets()
            self._update_trim_controls_enabled(True)

    def _on_player_position_changed(self, position: int) -> None:
        if not self._preview_live:
            return
        if not self._range_slider.is_dragging():
            self._range_slider.set_playhead_ms(position, emit_signal=False)
            self._current_tc_label.setText(format_timecode(position))

        # Enforce Loop Selection boundaries during active playback
        if (
            self._loop_btn.isChecked()
            and self._player.playbackState() == QMediaPlayer.PlayingState
        ):
            in_ms = self._range_slider.in_ms()
            out_ms = self._range_slider.out_ms()
            if out_ms > in_ms and position >= out_ms:
                self._player.setPosition(in_ms)

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlayingState:
            self._play_btn.setText("Pause")
        else:
            self._play_btn.setText("Play")

    def _on_play_pause_clicked(self) -> None:
        if not self._preview_live:
            return
        if self._player.playbackState() == QMediaPlayer.PlayingState:
            self._player.pause()
        else:
            in_ms = self._range_slider.in_ms()
            out_ms = self._range_slider.out_ms()
            pos = self._range_slider.playhead_ms()
            if self._loop_btn.isChecked() and (pos < in_ms or pos >= out_ms - 50):
                self._player.setPosition(in_ms)
            elif self._duration_ms > 0 and pos >= self._duration_ms - 50:
                self._player.setPosition(in_ms)
            self._player.play()

    def _on_mute_toggled(self, muted: bool) -> None:
        self._audio_output.setMuted(muted)
        self._mute_btn.setText("Unmute" if muted else "Mute")

    def _on_volume_changed(self, value: int) -> None:
        self._audio_output.setVolume(max(0.0, min(1.0, value / 100.0)))

    # ------------------------------------------------------------------
    # Visual Range Trimmer & Timecode Synchronization
    # ------------------------------------------------------------------
    def _set_preview_badge(self, text: str, active: bool) -> None:
        self._preview_badge.setText(text)
        self._preview_badge.setProperty("role", "badgeActive" if active else "badge")
        self._preview_badge.style().unpolish(self._preview_badge)
        self._preview_badge.style().polish(self._preview_badge)

    def _update_trim_controls_enabled(self, has_duration: bool) -> None:
        self._range_slider.setEnabled(has_duration)
        self._in_edit.setEnabled(has_duration)
        self._out_edit.setEnabled(has_duration)
        self._set_in_btn.setEnabled(has_duration)
        self._set_out_btn.setEnabled(has_duration)
        self._reset_trim_btn.setEnabled(has_duration)
        self._play_btn.setEnabled(has_duration and self._preview_live)
        self._loop_btn.setEnabled(has_duration and self._preview_live)

    def _sync_timecode_widgets(self) -> None:
        in_ms = self._range_slider.in_ms()
        out_ms = self._range_slider.out_ms()
        play_ms = self._range_slider.playhead_ms()
        clip_ms = max(0, out_ms - in_ms)

        self._in_edit.setText(format_timecode(in_ms))
        self._out_edit.setText(format_timecode(out_ms))
        self._current_tc_label.setText(format_timecode(play_ms))
        self._clip_len_label.setText(f"Selection: {format_timecode(clip_ms)}")

    def _on_slider_in_changed(self, in_ms: int) -> None:
        self._in_edit.setText(format_timecode(in_ms))
        clip_ms = max(0, self._range_slider.out_ms() - in_ms)
        self._clip_len_label.setText(f"Selection: {format_timecode(clip_ms)}")

    def _on_slider_out_changed(self, out_ms: int) -> None:
        self._out_edit.setText(format_timecode(out_ms))
        clip_ms = max(0, out_ms - self._range_slider.in_ms())
        self._clip_len_label.setText(f"Selection: {format_timecode(clip_ms)}")

    def _on_slider_playhead_moved(self, play_ms: int) -> None:
        self._current_tc_label.setText(format_timecode(play_ms))

    def _on_scrub_requested(self, target_ms: int) -> None:
        if not self._preview_live:
            return
        self._pending_seek_ms = target_ms
        if not self._seek_timer.isActive():
            self._seek_timer.start()

    def _on_drag_finished(self, handle_name: str) -> None:
        self._seek_timer.stop()
        if handle_name == "in":
            target = self._range_slider.in_ms()
        elif handle_name == "out":
            target = self._range_slider.out_ms()
        else:
            target = self._range_slider.playhead_ms()
        self._pending_seek_ms = None
        if self._preview_live:
            self._player.setPosition(target)

    def _flush_pending_seek(self) -> None:
        if self._pending_seek_ms is not None and self._preview_live:
            target = self._pending_seek_ms
            self._pending_seek_ms = None
            self._player.setPosition(target)

    def _on_in_edit_committed(self) -> None:
        parsed = parse_timecode(self._in_edit.text())
        if parsed is None:
            self._in_edit.setText(format_timecode(self._range_slider.in_ms()))
            return
        self._range_slider.set_in_ms(parsed, emit_signal=True)
        self._range_slider.set_playhead_ms(self._range_slider.in_ms(), emit_signal=True)
        self._sync_timecode_widgets()
        if self._preview_live:
            self._player.setPosition(self._range_slider.in_ms())

    def _on_out_edit_committed(self) -> None:
        parsed = parse_timecode(self._out_edit.text())
        if parsed is None:
            self._out_edit.setText(format_timecode(self._range_slider.out_ms()))
            return
        self._range_slider.set_out_ms(parsed, emit_signal=True)
        self._range_slider.set_playhead_ms(self._range_slider.out_ms(), emit_signal=True)
        self._sync_timecode_widgets()
        if self._preview_live:
            self._player.setPosition(self._range_slider.out_ms())

    def _on_set_in_here(self) -> None:
        pos = self._range_slider.playhead_ms()
        if pos >= self._range_slider.out_ms():
            # Nudge Out to end if playhead is beyond Out
            self._range_slider.set_out_ms(self._duration_ms, emit_signal=True)
        self._range_slider.set_in_ms(pos, emit_signal=True)
        self._sync_timecode_widgets()

    def _on_set_out_here(self) -> None:
        pos = self._range_slider.playhead_ms()
        if pos <= self._range_slider.in_ms():
            self._range_slider.set_in_ms(0, emit_signal=True)
        self._range_slider.set_out_ms(pos, emit_signal=True)
        self._sync_timecode_widgets()

    def _on_reset_trim(self) -> None:
        self._range_slider.reset_trim()
        self._sync_timecode_widgets()

    # ------------------------------------------------------------------
    # Export Options Handlers
    # ------------------------------------------------------------------
    def _on_media_mode_changed(self, mode: str) -> None:
        is_audio = mode == "Audio Only"
        self._resolution_label.setVisible(not is_audio)
        self._resolution_seg.setVisible(not is_audio)

        if is_audio:
            self._format_seg.set_options(
                AUDIO_FORMATS, selected=self._saved_audio_format
            )
        else:
            self._format_seg.set_options(
                VIDEO_FORMATS, selected=self._saved_video_format
            )
        self._update_ext_preview()

    def _on_format_changed(self, fmt: str) -> None:
        if self._mode_seg.current_value() == "Audio Only":
            self._saved_audio_format = fmt
        else:
            self._saved_video_format = fmt
        self._update_ext_preview()

    def _update_ext_preview(self) -> None:
        fmt = self._format_seg.current_value().lower()
        self._ext_preview_label.setText(f".{fmt}" if fmt else "")

    def _on_browse_folder(self) -> None:
        start_dir = self._dest_input.text().strip() or default_output_directory()
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Output Folder", start_dir
        )
        if chosen:
            self._dest_input.setText(chosen)

    # ------------------------------------------------------------------
    # Download & Conversion Execution
    # ------------------------------------------------------------------
    def _set_progress_card_active(self, active: bool) -> None:
        self._progress_card.setProperty("activeCard", active)
        self._progress_card.style().unpolish(self._progress_card)
        self._progress_card.style().polish(self._progress_card)

    def _set_download_busy(self, busy: bool) -> None:
        self._download_btn.setEnabled(not busy)
        self._thumb_btn.setEnabled(not busy and bool(self._thumbnail_bytes))
        self._load_btn.setEnabled(not busy)
        self._update_btn.setEnabled(not busy)
        self._cancel_btn.setEnabled(busy)
        self._mode_seg.setEnabled(not busy)
        self._format_seg.setEnabled(not busy)
        self._resolution_seg.setEnabled(not busy)
        self._accurate_cut_cb.setEnabled(not busy)
        self._dest_input.setEnabled(not busy)
        self._browse_btn.setEnabled(not busy)
        self._filename_input.setEnabled(not busy)
        self._cookies_combo.setEnabled(not busy)
        self._set_progress_card_active(busy)

    def _on_save_thumbnail_clicked(self) -> None:
        if not self._thumbnail_bytes:
            QMessageBox.information(
                self,
                "No Thumbnail Available",
                "Load a video URL first so the thumbnail can be fetched.",
            )
            return

        output_dir = self._dest_input.text().strip() or default_output_directory()
        if not os.path.isdir(output_dir):
            try:
                os.makedirs(output_dir, exist_ok=True)
            except OSError as exc:
                QMessageBox.warning(
                    self,
                    "Invalid Destination Folder",
                    f"Cannot create output directory:\n{output_dir}\n\n{exc}",
                )
                return

        safe_stem = sanitize_filename(
            self._filename_input.text().strip() or "clippull_video"
        )
        raw = self._thumbnail_bytes
        try:
            if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                dest_path = os.path.join(output_dir, f"{safe_stem}_thumbnail.png")
                with open(dest_path, "wb") as handle:
                    handle.write(raw)
            elif raw.startswith(b"\xff\xd8\xff"):
                dest_path = os.path.join(output_dir, f"{safe_stem}_thumbnail.jpg")
                with open(dest_path, "wb") as handle:
                    handle.write(raw)
            else:
                img = QImage()
                if img.loadFromData(raw):
                    dest_path = os.path.join(output_dir, f"{safe_stem}_thumbnail.png")
                    if not img.save(dest_path, "PNG"):
                        raise OSError("Qt failed to encode thumbnail as PNG.")
                else:
                    dest_path = os.path.join(output_dir, f"{safe_stem}_thumbnail.jpg")
                    with open(dest_path, "wb") as handle:
                        handle.write(raw)
        except OSError as exc:
            self._log_section.append_line(f"[Error] Failed to save thumbnail: {exc}")
            QMessageBox.critical(
                self,
                "Save Thumbnail Failed",
                f"Could not save thumbnail image:\n\n{exc}",
            )
            return

        self._status_label.setText("Thumbnail saved")
        self._log_section.append_line(f"[ClipPull] Thumbnail saved to: {dest_path}")
        QMessageBox.information(
            self,
            "Thumbnail Saved",
            f"Thumbnail was saved successfully:\n\n{dest_path}",
        )

    def _on_download_clicked(self) -> None:
        if self._download_worker is not None and self._download_worker.isRunning():
            return

        url = self._url_input.text().strip() or self._loaded_url
        if not url or not url.startswith(("http://", "https://")):
            QMessageBox.warning(
                self,
                "Missing or Invalid URL",
                "Please enter a valid video URL before downloading.",
            )
            self._url_input.setFocus()
            return

        if not self._manager.is_installed():
            dlg = YtDlpSetupDialog(self._manager, self)
            dlg.exec()
            if not dlg.was_installed():
                return

        output_dir = self._dest_input.text().strip() or default_output_directory()
        if not os.path.isdir(output_dir):
            try:
                os.makedirs(output_dir, exist_ok=True)
            except OSError as exc:
                QMessageBox.warning(
                    self,
                    "Invalid Destination Folder",
                    f"Cannot create output directory:\n{output_dir}\n\n{exc}",
                )
                return

        filename = self._filename_input.text().strip() or "clippull_video"

        options = DownloadOptions(
            url=url,
            output_dir=output_dir,
            output_filename=filename,
            media_mode=self._mode_seg.current_value(),
            output_format=self._format_seg.current_value(),
            resolution=self._resolution_seg.current_value(),
            cookies_browser=self._cookies_combo.currentText(),
            in_ms=self._range_slider.in_ms(),
            out_ms=self._range_slider.out_ms(),
            duration_ms=self._duration_ms,
            accurate_cut=self._accurate_cut_cb.isChecked(),
        )

        # Pause preview during download so audio doesn't interfere
        if self._preview_live and self._player.playbackState() == QMediaPlayer.PlayingState:
            self._player.pause()

        self._set_download_busy(True)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._status_label.setText("Starting download...")
        self._transfer_label.setText("")

        self._download_worker = DownloadWorker(self._manager, options, self)
        self._download_worker.log_line.connect(self._log_section.append_line)
        self._download_worker.progress_updated.connect(self._on_download_progress)
        self._download_worker.finished_ok.connect(self._on_download_finished)
        self._download_worker.cancelled.connect(self._on_download_cancelled)
        self._download_worker.failed.connect(self._on_download_failed)
        self._download_worker.start()

    def _on_download_progress(
        self, percent: float, speed: str, eta: str, stage: str
    ) -> None:
        if stage:
            self._status_label.setText(stage)

        if percent < 0:
            if self._progress_bar.maximum() != 0:
                self._progress_bar.setRange(0, 0)
        else:
            if self._progress_bar.maximum() != 100:
                self._progress_bar.setRange(0, 100)
            self._progress_bar.setValue(max(0, min(100, int(round(percent)))))

        metrics = []
        if speed:
            metrics.append(speed)
        if eta:
            metrics.append(f"ETA {eta}")
        self._transfer_label.setText("  •  ".join(metrics))

    def _on_download_finished(self, output_summary: str) -> None:
        self._set_download_busy(False)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(100)
        self._status_label.setText("Download completed")
        self._transfer_label.setText("")
        QMessageBox.information(
            self,
            "Download Complete",
            f"Your media file was saved successfully:\n\n{output_summary}",
        )

    def _on_download_cancelled(self) -> None:
        self._set_download_busy(False)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._status_label.setText("Download cancelled")
        self._transfer_label.setText("")

    def _on_download_failed(self, error_msg: str) -> None:
        self._set_download_busy(False)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._status_label.setText("Download failed — expand Log Output for details")
        self._transfer_label.setText("")
        self._log_section.set_expanded(True)
        QMessageBox.critical(
            self,
            "Download Failed",
            f"The download or conversion failed.\n\n{error_msg}\n\n"
            "Full details have been recorded in the Log Output panel.",
        )

    def _on_cancel_clicked(self) -> None:
        cancelled_any = False
        if self._download_worker is not None and self._download_worker.isRunning():
            self._cancel_btn.setEnabled(False)
            self._status_label.setText("Cancelling download...")
            self._download_worker.cancel()
            cancelled_any = True

        if self._metadata_worker is not None and self._metadata_worker.isRunning():
            self._cancel_btn.setEnabled(False)
            self._status_label.setText("Cancelling metadata load...")
            self._metadata_worker.cancel()
            self._load_btn.setEnabled(True)
            self._set_preview_badge("Cancelled", active=False)
            self._progress_bar.setRange(0, 100)
            self._progress_bar.setValue(0)
            cancelled_any = True

        if not cancelled_any:
            self._cancel_btn.setEnabled(False)

    # ------------------------------------------------------------------
    # Graceful Cleanup on Exit
    # ------------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._preview_timeout_timer.stop()
        self._seek_timer.stop()

        # Cleanly detach and stop QtMultimedia before destroying QVideoWidget
        try:
            self._player.stop()
            self._player.setSource(QUrl())
            self._player.setVideoOutput(None)
        except Exception:
            pass

        # Cleanly terminate any running subprocess trees
        for worker in (
            self._download_worker,
            self._metadata_worker,
            self._update_worker,
        ):
            if worker is not None and worker.isRunning():
                worker.cancel()
                worker.wait(3000)

        super().closeEvent(event)
