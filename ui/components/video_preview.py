"""
Center Panel: Live Video Preview Component
Features:
- QMediaPlayer + QAudioOutput + PreviewCanvas (double-click empty area or F for fullscreen, Esc to exit)
- Clickable seek slider (Click to jump directly)
- Aspect ratio frame switcher (Original, 9:16 TikTok with golden studio frame, 16:9 YouTube, 1:1 Square)
- Full playback controls (Play/Pause, Stop, Rewind 5s, Forward 5s, Volume/Mute, Fullscreen ⛶)
- Filename banner overlay
- Editable overlays: Watermark text, PNG logos and Blur Mask are drawn on the preview in the
  exact output frame; drag to move, drag edges/corners to resize (see overlay_canvas.py)
- Robust error handling and state synchronization
"""
import os
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QPushButton, QComboBox, QSlider, QFrame, QStackedWidget
)
from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
import qtawesome as qta
from ui.components.overlay_canvas import PreviewCanvas


GOLDEN_FRAME_STYLE = (
    "QFrame#VideoFrameBox { "
    "background-color: #05060a; "
    "border: 1.5px solid #d4a64a; "
    "border-radius: 10px; "
    "padding: 2px; "
    "}"
)

STANDARD_FRAME_STYLE = (
    "QFrame#VideoFrameBox { "
    "background-color: #000000; "
    "border: 1px solid #23283d; "
    "border-radius: 10px; "
    "padding: 1px; "
    "}"
)


class ClickableSlider(QSlider):
    """Custom slider that immediately jumps to the clicked position"""
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.orientation() == Qt.Orientation.Horizontal and self.width() > 0:
                pos_ratio = event.pos().x() / self.width()
                new_val = self.minimum() + pos_ratio * (self.maximum() - self.minimum())
                self.setValue(int(new_val))
                self.sliderMoved.emit(int(new_val))
        super().mousePressEvent(event)


class VideoPreviewPanel(QFrame):
    overlay_edited = pyqtSignal(dict)  # forwarded from the canvas when the user moves/resizes an overlay

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PanelContainer")
        self.current_video_path = None
        self.init_player()
        self.init_ui()

    def init_player(self):
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)

        self.player.positionChanged.connect(self.on_position_changed)
        self.player.durationChanged.connect(self.on_duration_changed)
        self.player.playbackStateChanged.connect(self.on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self.on_media_status_changed)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # --- Top Header: Title & Aspect Ratio Options ---
        header_layout = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(qta.icon("fa5s.desktop", color="#38bdf8").pixmap(18, 18))
        
        title = QLabel("Live Video Preview (មើលវីដេអូផ្ទាល់)")
        title.setObjectName("SectionTitle")

        ratio_label = QLabel("Frame:")
        ratio_label.setObjectName("MutedText")
        ratio_label.setToolTip("ប្ដូរ Frame នៅផ្ទាំងការកំណត់ → 🎬 វីដេអូ ឬប៊ូតុង Preset")

        self.combo_ratio = QComboBox()
        self.combo_ratio.addItem("Original (ដើម)", "Original")
        self.combo_ratio.addItem("9:16 TikTok / Reels / Shorts", "9:16")
        self.combo_ratio.addItem("16:9 YouTube / Horizontal", "16:9")
        self.combo_ratio.addItem("1:1 Square (ការ៉េ)", "1:1")
        self.combo_ratio.setFixedWidth(210)
        self.combo_ratio.currentIndexChanged.connect(self.on_ratio_changed)
        # Kept as internal state only; the Frame is chosen in the settings panel (single source of truth)
        self.combo_ratio.hide()

        self.lbl_ratio_badge = QLabel("Original")
        self.lbl_ratio_badge.setObjectName("AccentBadge")
        self.lbl_ratio_badge.setToolTip("ប្ដូរ Frame នៅផ្ទាំងការកំណត់ → 🎬 វីដេអូ ឬប៊ូតុង Preset")

        header_layout.addWidget(icon)
        header_layout.addWidget(title)
        header_layout.addStretch()
        self.btn_overlays = QPushButton(" Overlay")
        self.btn_overlays.setCheckable(True)
        self.btn_overlays.setChecked(True)
        self.btn_overlays.setIcon(qta.icon("fa5s.layer-group", color="#ff8a98"))
        self.btn_overlays.setToolTip(
            "បង្ហាញ/លាក់ Watermark • Logo • Blur Mask នៅលើ Preview\n"
            "✋ ទាញកណ្ដាល = ផ្លាស់ទីតាំង  •  ទាញគែម/ជ្រុង = ពង្រីក/បង្រួម ទទឹង-បណ្ដោយ"
        )
        self.btn_overlays.setStyleSheet(
            "QPushButton { padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; }"
            "QPushButton:checked { background-color: #2b1219; color: #ff8a98; border: 1px solid #ff2d46; }"
        )
        self.btn_overlays.toggled.connect(lambda on: self.canvas.set_overlays_visible(on))

        header_layout.addWidget(self.btn_overlays)
        header_layout.addSpacing(6)
        header_layout.addWidget(ratio_label)
        header_layout.addWidget(self.lbl_ratio_badge)
        header_layout.addWidget(self.combo_ratio)
        layout.addLayout(header_layout)

        # --- Outer Video Screen Area ---
        self.screen_outer = QFrame()
        self.screen_outer.setStyleSheet("background-color: #090a0f; border-radius: 10px; border: 1px solid #1f2333;")
        self.screen_outer_layout = QHBoxLayout(self.screen_outer)
        self.screen_outer_layout.setContentsMargins(8, 8, 8, 8)
        self.screen_outer_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Inner container that adapts to aspect ratios + golden studio frame
        self.video_frame_box = QFrame()
        self.video_frame_box.setObjectName("VideoFrameBox")
        self.video_frame_box.setStyleSheet(GOLDEN_FRAME_STYLE)
        self.frame_box_layout = QVBoxLayout(self.video_frame_box)
        self.frame_box_layout.setContentsMargins(2, 2, 2, 2)

        self.stacked_view = QStackedWidget()

        # Page 0: Empty state placeholder
        self.empty_widget = QWidget()
        empty_layout = QVBoxLayout(self.empty_widget)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(10)

        empty_icon = QLabel()
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon.setPixmap(qta.icon("fa5s.photo-video", color="#2a2e42").pixmap(72, 72))

        empty_text = QLabel("មិនទាន់មានវីដេអូកំពុងចាក់ទេ")
        empty_text.setStyleSheet("color: #64748b; font-weight: 700; font-size: 15px;")
        empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_sub = QLabel("សូមទាញទម្លាក់ ឬចុចជ្រើសរើសវីដេអូពី Media Bin ខាងឆ្វេង")
        empty_sub.setObjectName("MutedText")
        empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_layout.addWidget(empty_icon)
        empty_layout.addWidget(empty_text)
        empty_layout.addWidget(empty_sub)

        # Page 1: Active Video Widget
        self.active_video_container = QWidget()
        active_layout = QVBoxLayout(self.active_video_container)
        active_layout.setContentsMargins(0, 0, 0, 0)
        active_layout.setSpacing(0)

        # Video Title Banner
        self.banner_title = QLabel()
        self.banner_title.setStyleSheet("""
            background-color: rgba(15, 17, 23, 0.85);
            color: #f1f5f9;
            padding: 6px 12px;
            font-size: 11px;
            font-weight: 600;
            border-bottom: 1px solid #232736;
        """)
        self.banner_title.hide()
        active_layout.addWidget(self.banner_title)

        # Video + editable overlays (exact output frame)
        self.canvas = PreviewCanvas()
        self.canvas.set_placeholder("សូមជ្រើសវីដេអូពី Media Bin — Overlay អាចកែបានភ្លាម")
        self.canvas.overlay_edited.connect(self.overlay_edited.emit)
        self.canvas.double_clicked.connect(self.toggle_fullscreen)
        self.canvas.key_pressed.connect(self._on_canvas_key)
        self.player.setVideoOutput(self.canvas.video_item)
        self._fs_window = None
        self.canvas_holder = QVBoxLayout()
        self.canvas_holder.setContentsMargins(0, 0, 0, 0)
        self.canvas_holder.addWidget(self.canvas)
        active_layout.addLayout(self.canvas_holder, stretch=1)

        self.overlay_hint = QLabel("✋ ទាញ = ផ្លាស់ទី  •  ទាញគែម/ជ្រុង = ពង្រីក/បង្រួម  •  Double-click ផ្ទៃទទេ = ពេញអេក្រង់")
        self.overlay_hint.setObjectName("MutedText")
        self.overlay_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.overlay_hint.setStyleSheet("font-size: 10px; padding: 3px;")
        active_layout.addWidget(self.overlay_hint)

        self.stacked_view.addWidget(self.empty_widget)
        self.stacked_view.addWidget(self.active_video_container)
        # The canvas is always shown so overlays can be placed even before a video is loaded
        self.stacked_view.setCurrentIndex(1)

        self.frame_box_layout.addWidget(self.stacked_view)
        self.screen_outer_layout.addWidget(self.video_frame_box)

        layout.addWidget(self.screen_outer, stretch=1)

        # --- Playback Seek Slider ---
        seek_layout = QHBoxLayout()
        seek_layout.setSpacing(12)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("MutedText")
        self.time_label.setFixedWidth(100)

        self.seek_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.sliderMoved.connect(self.set_position)

        seek_layout.addWidget(self.seek_slider)
        seek_layout.addWidget(self.time_label)
        layout.addLayout(seek_layout)

        # --- Media Controls Bar ---
        controls_layout = QHBoxLayout()
        controls_layout.setContentsMargins(0, 2, 0, 0)
        controls_layout.setSpacing(10)

        # Rewind 5s
        self.btn_rewind = QPushButton()
        self.btn_rewind.setObjectName("MediaControlBtn")
        self.btn_rewind.setIcon(qta.icon("fa5s.undo-alt", color="#e2e8f0"))
        self.btn_rewind.setToolTip("ថយក្រោយ 5 វិនាទី (-5s)")
        self.btn_rewind.clicked.connect(lambda: self.seek_relative(-5000))

        # Play / Pause
        self.btn_play_pause = QPushButton()
        self.btn_play_pause.setObjectName("PlayPauseBtn")
        self.btn_play_pause.setIcon(qta.icon("fa5s.play", color="#ffffff"))
        self.btn_play_pause.setToolTip("ចាក់ / ផ្អាក (Spacebar)")
        self.btn_play_pause.clicked.connect(self.toggle_play)

        # Stop
        self.btn_stop = QPushButton()
        self.btn_stop.setObjectName("MediaControlBtn")
        self.btn_stop.setIcon(qta.icon("fa5s.stop", color="#e2e8f0"))
        self.btn_stop.setToolTip("បញ្ឈប់ (Stop)")
        self.btn_stop.clicked.connect(self.stop_video)

        # Forward 5s
        self.btn_forward = QPushButton()
        self.btn_forward.setObjectName("MediaControlBtn")
        self.btn_forward.setIcon(qta.icon("fa5s.redo-alt", color="#e2e8f0"))
        self.btn_forward.setToolTip("ទៅមុខ 5 វិនាទី (+5s)")
        self.btn_forward.clicked.connect(lambda: self.seek_relative(5000))

        # Volume Controls
        self.btn_mute = QPushButton()
        self.btn_mute.setObjectName("MediaControlBtn")
        self.btn_mute.setIcon(qta.icon("fa5s.volume-up", color="#cbd5e1"))
        self.btn_mute.setToolTip("បិទ / បើកសំឡេង (Mute/Unmute)")
        self.btn_mute.clicked.connect(self.toggle_mute)

        self.volume_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(85)
        self.volume_slider.setFixedWidth(85)
        self.volume_slider.valueChanged.connect(self.on_volume_changed)
        self.audio_output.setVolume(0.85)

        # Fullscreen Button (⛶)
        self.btn_fullscreen = QPushButton()
        self.btn_fullscreen.setObjectName("MediaControlBtn")
        self.btn_fullscreen.setIcon(qta.icon("fa5s.expand", color="#facc15"))
        self.btn_fullscreen.setToolTip("មើលពេញអេក្រង់ (Fullscreen — Double Click ឬចុច F / Esc)")
        self.btn_fullscreen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fullscreen.clicked.connect(self.toggle_fullscreen)

        controls_layout.addStretch()
        controls_layout.addWidget(self.btn_rewind)
        controls_layout.addWidget(self.btn_play_pause)
        controls_layout.addWidget(self.btn_stop)
        controls_layout.addWidget(self.btn_forward)
        controls_layout.addSpacing(20)
        controls_layout.addWidget(self.btn_mute)
        controls_layout.addWidget(self.volume_slider)
        controls_layout.addSpacing(12)
        controls_layout.addWidget(self.btn_fullscreen)
        controls_layout.addStretch()

        layout.addLayout(controls_layout)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_ratio_geometry()

    def load_video(self, file_path: str):
        """Loads and prepares video for playback"""
        if not file_path or not os.path.exists(file_path):
            return

        self.current_video_path = file_path
        path_obj = Path(file_path)

        # Update banner title
        self.banner_title.setText(f"🎬 {path_obj.name}")
        self.banner_title.show()
        self.canvas.set_placeholder("")

        # Switch to active video surface
        self.stacked_view.setCurrentIndex(1)

        # Load video media into player
        media_url = QUrl.fromLocalFile(str(path_obj.resolve()))
        self.player.setSource(media_url)

        # Start playback automatically
        self.player.play()

    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def stop_video(self):
        self.player.stop()

    def toggle_fullscreen(self):
        if self._fs_window is None:
            self._fs_window = QWidget(None, Qt.WindowType.Window)
            self._fs_window.setWindowTitle("H Dubbing — Preview")
            self._fs_window.setStyleSheet("background-color: #000000;")
            lay = QVBoxLayout(self._fs_window)
            lay.setContentsMargins(0, 0, 0, 0)
            self.canvas_holder.removeWidget(self.canvas)
            lay.addWidget(self.canvas)
            self._fs_window.showFullScreen()
            self.canvas.setFocus()
            self.on_fullscreen_changed(True)
        else:
            win = self._fs_window
            self._fs_window = None
            win.layout().removeWidget(self.canvas)
            self.canvas.setParent(None)
            self.canvas_holder.addWidget(self.canvas)
            self.canvas.show()
            win.close()
            win.deleteLater()
            self.on_fullscreen_changed(False)

    def on_fullscreen_changed(self, is_fullscreen: bool):
        if is_fullscreen:
            self.btn_fullscreen.setIcon(qta.icon("fa5s.compress", color="#facc15"))
            self.btn_fullscreen.setToolTip("ចាកចេញពីពេញអេក្រង់ (Exit Fullscreen — Esc)")
        else:
            self.btn_fullscreen.setIcon(qta.icon("fa5s.expand", color="#facc15"))
            self.btn_fullscreen.setToolTip("មើលពេញអេក្រង់ (Fullscreen — Double Click ឬចុច F / Esc)")

    def _on_canvas_key(self, key: int):
        if key == Qt.Key.Key_Escape and self._fs_window is not None:
            self.toggle_fullscreen()
        elif key in (Qt.Key.Key_F, Qt.Key.Key_F11):
            self.toggle_fullscreen()
        elif key == Qt.Key.Key_Space:
            self.toggle_play()

    def set_overlay_settings(self, settings: dict):
        """Shows Watermark / Logo / Blur Mask on the preview exactly as they will be rendered"""
        self.canvas.apply_settings(settings or {})

    def seek_relative(self, delta_ms: int):
        new_pos = max(0, min(self.player.duration(), self.player.position() + delta_ms))
        self.player.setPosition(new_pos)

    def set_position(self, position: int):
        self.player.setPosition(position)

    def on_position_changed(self, position: int):
        self.seek_slider.setValue(position)
        self.update_time_label(position, self.player.duration())

    def on_duration_changed(self, duration: int):
        self.seek_slider.setRange(0, duration)
        self.update_time_label(self.player.position(), duration)

    def on_playback_state_changed(self, state: QMediaPlayer.PlaybackState):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_play_pause.setIcon(qta.icon("fa5s.pause", color="#ffffff"))
        else:
            self.btn_play_pause.setIcon(qta.icon("fa5s.play", color="#ffffff"))

    def on_media_status_changed(self, status: QMediaPlayer.MediaStatus):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.btn_play_pause.setIcon(qta.icon("fa5s.play", color="#ffffff"))
            self.player.setPosition(0)

    def update_time_label(self, pos: int, dur: int):
        def format_ms(ms):
            seconds = (ms // 1000) % 60
            minutes = (ms // (1000 * 60)) % 60
            hours = (ms // (1000 * 60 * 60))
            if hours > 0:
                return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
            return f"{minutes:02d}:{seconds:02d}"

        self.time_label.setText(f"{format_ms(pos)} / {format_ms(dur)}")

    def on_volume_changed(self, value: int):
        self.audio_output.setVolume(value / 100.0)
        if value == 0:
            self.btn_mute.setIcon(qta.icon("fa5s.volume-mute", color="#ef4444"))
        else:
            self.btn_mute.setIcon(qta.icon("fa5s.volume-up", color="#cbd5e1"))

    def toggle_mute(self):
        is_muted = self.audio_output.isMuted()
        self.audio_output.setMuted(not is_muted)
        if not is_muted:
            self.btn_mute.setIcon(qta.icon("fa5s.volume-mute", color="#ef4444"))
        else:
            self.btn_mute.setIcon(qta.icon("fa5s.volume-up", color="#cbd5e1"))

    def set_aspect_ratio_preview(self, ratio_key: str):
        """Programmatically switches the preview aspect ratio (e.g. from 1-Click Presets)"""
        mapping = {
            "9:16_blur_bg": "9:16",
            "9:16_crop": "9:16",
            "9:16": "9:16",
            "16:9": "16:9",
            "1:1": "1:1",
            "Original": "Original",
        }
        target = mapping.get(ratio_key, "Original")
        badge_text = {
            "9:16_blur_bg": "📱 9:16 Blur BG",
            "9:16_crop": "✂️ 9:16 Crop",
            "9:16": "📱 9:16",
            "16:9": "📺 16:9 YouTube",
            "1:1": "⏹️ 1:1 Square",
        }.get(ratio_key, "Original")
        self.lbl_ratio_badge.setText(badge_text)
        self.canvas.set_aspect_mode(ratio_key if ratio_key in ("9:16_blur_bg", "9:16_crop", "16:9", "1:1") else "Original")
        idx = self.combo_ratio.findData(target)
        if idx >= 0:
            self.combo_ratio.setCurrentIndex(idx)

    def _apply_ratio_geometry(self):
        # The canvas letterboxes the exact output frame itself; keep the frame box unconstrained
        self.video_frame_box.setMinimumWidth(0)
        self.video_frame_box.setMaximumWidth(16777215)
        self.video_frame_box.setMaximumHeight(16777215)
        self.video_frame_box.setStyleSheet(GOLDEN_FRAME_STYLE)

    def on_ratio_changed(self, index: int):
        self._apply_ratio_geometry()
