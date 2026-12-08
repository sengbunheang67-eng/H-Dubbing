"""
Right Panel: Control & Settings
Layout (top to bottom):
- Header with video counters (សរុប / រួចរាល់)
- 1-Click Presets (TikTok 9:16, YouTube 16:9, Original) + Reset + Auto-Save status
- 4 settings tabs:
    🎙 សំឡេង : Mode/STT/Translate/Voice (from TopBar), Demucs, BGM/Vocal/Echo
    🎬 វីដេអូ : Frame, Subtitle, Blur Mask, Effects
    🏷 ម៉ាក   : Text watermark, PNG logos, Cover/Thumbnail
    ⚡ ល្បឿន  : AI/Render concurrency, Auto-Merge / Merge All Episodes, Advanced presets
- Start button pinned at the bottom (disabled until videos are added)
"""
from pathlib import Path
from PyQt6.QtWidgets import (
    QSpinBox, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QSlider, QCheckBox, QFrame, QScrollArea,
    QButtonGroup, QTabWidget, QComboBox, QLineEdit, QListWidget,
    QFileDialog, QSizePolicy
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFontDatabase, QFont
import qtawesome as qta
from config.settings import (
    WATERMARK_STYLES, WATERMARK_COLORS, get_available_watermark_fonts
)


class ControlPanel(QFrame):
    start_dubbing_clicked = pyqtSignal()
    open_preset_requested = pyqtSignal(str)
    bgm_volume_changed = pyqtSignal(int)
    generate_thumbnail_requested = pyqtSignal()
    preset_profile_selected = pyqtSignal(str)
    reset_presets_requested = pyqtSignal()
    settings_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PanelContainer")
        self._restoring_presets = False
        self._active_tile_key = None
        self.multi_logos = []
        self.watermark_layout = None   # {"x","y","size"} normalized, used when watermark_pos == "custom"
        self.blur_rect = None          # {"x","y","w","h"} normalized; None = full-width bottom band
        self._preview_out_h = 1080.0   # output frame height seen in the preview (for px <-> relative size)
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 10, 12, 12)
        main_layout.setSpacing(8)

        # --- Header: Title + Video Counters (សរុប / រួចរាល់) ---
        header_layout = QHBoxLayout()
        header_layout.setSpacing(6)
        header_icon = QLabel()
        header_icon.setPixmap(qta.icon("fa5s.sliders-h", color="#ff4d63").pixmap(16, 16))
        header_title = QLabel("② ការកំណត់")
        header_title.setObjectName("SectionTitle")

        self.lbl_total_videos = QLabel("សរុប: 0 វីដេអូ")
        self.lbl_total_videos.setStyleSheet(
            "background-color: #1a1216; color: #e2d4d7; border: 1px solid #3a2530; "
            "border-radius: 6px; padding: 2px 8px; font-size: 10px; font-weight: 700;"
        )
        self.lbl_done_videos = QLabel("រួចរាល់: 0")
        self.lbl_done_videos.setStyleSheet(
            "background-color: #11241e; color: #6ee7b7; border: 1px solid #10b981; "
            "border-radius: 6px; padding: 2px 8px; font-size: 10px; font-weight: 700;"
        )
        header_layout.addWidget(header_icon)
        header_layout.addWidget(header_title)
        header_layout.addStretch()
        header_layout.addWidget(self.lbl_total_videos)
        header_layout.addWidget(self.lbl_done_videos)
        main_layout.addLayout(header_layout)

        # --- 1-Click Presets row header: label + Reset + Saved indicator ---
        preset_hdr = QHBoxLayout()
        preset_hdr.setSpacing(6)
        preset_label = QLabel("🎛️ Preset រួចស្រេច (1-Click):")
        preset_label.setObjectName("MutedText")

        self.btn_reset_presets = QPushButton("↺ Reset")
        self.btn_reset_presets.setToolTip("កំណត់ការកំណត់ទាំងអស់ត្រឡប់ទៅលំនាំដើមវិញ (Reset to Defaults)")
        self.btn_reset_presets.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_presets.setStyleSheet("""
            QPushButton {
                background-color: #1f1519; color: #e2d4d7; border: 1px solid #3a2530;
                border-radius: 6px; padding: 2px 8px; font-size: 10px; font-weight: 600;
            }
            QPushButton:hover { background-color: #2b1a20; color: #ffffff; border-color: #ff4d63; }
        """)
        self.btn_reset_presets.clicked.connect(self.reset_presets_requested.emit)

        self.saved_badge = QLabel("✓ បានចងចាំស្រាប់")
        self.saved_badge.setStyleSheet(
            "background-color: #122b23; color: #6ee7b7; border: 1px solid #10b981; "
            "border-radius: 6px; padding: 2px 8px; font-size: 10px; font-weight: 700;"
        )
        preset_hdr.addWidget(preset_label)
        preset_hdr.addStretch()
        preset_hdr.addWidget(self.btn_reset_presets)
        preset_hdr.addWidget(self.saved_badge)
        main_layout.addLayout(preset_hdr)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self.preset_btn_group = QButtonGroup(self)
        self.preset_profile_buttons = {}

        preset_card_style = """
            QPushButton {
                background-color: #1a1216; color: #e2d4d7; border: 1px solid #3a2530;
                border-radius: 8px; padding: 5px 4px; font-size: 10px; font-weight: 700; text-align: center;
            }
            QPushButton:hover { border-color: #ff4d63; background-color: #24161b; color: #ffffff; }
            QPushButton:checked { background-color: #2b1219; color: #ff8a98; border: 1.5px solid #ff2d46; }
        """
        preset_defs = [
            ("TikTok", "📱 TikTok\n9:16 បញ្ឈរ", "កំណត់ Frame 9:16 TikTok/Reels + Blur Mask អក្សរចាស់ + Subtitle"),
            ("YouTube", "📺 YouTube\n16:9 ផ្ដេក", "កំណត់ Frame 16:9 YouTube Landscape + Subtitle + Cover 16:9"),
            ("Original", "⚡ Original\nទម្រង់ដើម", "រក្សាទំហំវីដេអូដើម + Auto Dubbing រហ័ស"),
        ]
        for key, text, tip in preset_defs:
            pbtn = QPushButton(text)
            pbtn.setCheckable(True)
            pbtn.setChecked(key == "Original")
            pbtn.setMinimumWidth(0)
            pbtn.setMinimumHeight(40)
            pbtn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            pbtn.setCursor(Qt.CursorShape.PointingHandCursor)
            pbtn.setStyleSheet(preset_card_style)
            pbtn.setToolTip(tip)
            pbtn.clicked.connect(lambda chk, k=key: self.select_preset_profile(k, emit_signal=True))
            self.preset_btn_group.addButton(pbtn)
            self.preset_profile_buttons[key] = pbtn
            preset_row.addWidget(pbtn, stretch=1)
        main_layout.addLayout(preset_row)

        # --- Build all setting pages, then group them into 4 tabs ---
        self._build_inline_pages()
        self._build_speed_widgets()
        self._build_merge_widgets()

        self.btn_gen_thumbnail = QPushButton("🖼️ បង្កើត Cover ឥឡូវនេះ (វីដេអូដែលបានជ្រើស)")
        self.btn_gen_thumbnail.setFixedHeight(30)
        self.btn_gen_thumbnail.setStyleSheet(
            "font-size: 11px; font-weight: 700; padding: 4px 6px; background-color: #2b1124; color: #f472b6; border: 1px solid #831843; border-radius: 6px;"
        )
        self.btn_gen_thumbnail.setToolTip("ស្កេនចាប់ប្លង់ស្អាតបំផុត និងបង្កើតរូបភាព Thumbnail 16:9 (YouTube) និង 9:16 (TikTok)")
        self.btn_gen_thumbnail.clicked.connect(self.generate_thumbnail_requested.emit)

        self.btn_configure_presets = QPushButton("⚙️ Preset កម្រិតខ្ពស់ (Advanced)...")
        self.btn_configure_presets.setFixedHeight(30)
        self.btn_configure_presets.setStyleSheet(
            "font-size: 11px; padding: 4px 6px; background-color: #1f1519; color: #ff8a98; border: 1px solid #3a2530; border-radius: 6px;"
        )
        self.btn_configure_presets.clicked.connect(lambda: self.open_preset_requested.emit("Preset Settings"))

        # Holder that MainWindow fills with TopBar.dubbing_form (Mode / STT / Translate / Voice)
        self.dubbing_form_holder = QWidget()
        self._dubbing_form_layout = QVBoxLayout(self.dubbing_form_holder)
        self._dubbing_form_layout.setContentsMargins(0, 0, 0, 0)

        self.settings_tabs = QTabWidget()
        self.settings_tabs.setObjectName("SettingsTabs")
        self.settings_tabs.setUsesScrollButtons(False)
        self.settings_tabs.tabBar().setExpanding(True)
        self.settings_tabs.addTab(self._make_tab([
            ("🗣️ ភាសា & សំឡេង AI", self.dubbing_form_holder),
            ("👥 តួអង្គ ប្រុស / ស្រី", self._pages["Speakers"]),
            ("🎧 បំបែកសំឡេង (Demucs)", self._pages["Demucs"]),
            ("🎚️ កម្រិតសំឡេង (Mix)", self._pages["Voice"]),
        ]), "🎙 សំឡេង")
        self.settings_tabs.addTab(self._make_tab([
            ("📐 ទម្រង់ Frame", self._pages["Frame"]),
            ("📝 Subtitle ខ្មែរ", self._pages["Subtitle"]),
            ("🙈 បិទ Subtitle ចាស់ (Blur Mask)", self._pages["Blur Mask"]),
            ("✨ Effect (គេច Copyright)", self._pages["Effect"]),
        ]), "🎬 វីដេអូ")
        self.settings_tabs.addTab(self._make_tab([
            ("👑 អក្សរ Watermark / ឈ្មោះ Channel", self._pages["Text Logo"]),
            ("🖼️ Logo PNG", self._pages["Multi Logo"]),
            ("🖼️ Cover / Thumbnail", self._pages["Output"]),
            (None, self.btn_gen_thumbnail),
        ]), "🏷 ម៉ាក")
        self.settings_tabs.addTab(self._make_tab([
            ("⚡ ល្បឿនដំណើរការ", self.pipeline_card),
            (None, self.ai_speed_box),
            (None, self.render_speed_box),
            ("🔗 ផ្គុំវីដេអូ", self.merge_box),
            (None, self.btn_configure_presets),
        ]), "⚡ ល្បឿន")
        self.settings_tabs.setTabToolTip(0, "STT, AI បកប្រែ, សំឡេងអាន, Demucs, BGM, Echo")
        self.settings_tabs.setTabToolTip(1, "Frame, Subtitle, Blur Mask, Effect")
        self.settings_tabs.setTabToolTip(2, "Watermark, Logo PNG, Cover/Thumbnail")
        self.settings_tabs.setTabToolTip(3, "ល្បឿន AI/Render, Merge, Preset កម្រិតខ្ពស់")
        main_layout.addWidget(self.settings_tabs, stretch=1)

        # --- ③ Large Action Button (always pinned at the bottom) ---
        self.btn_start = QPushButton()
        self.btn_start.setObjectName("BigStartBtn")
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(self.start_dubbing_clicked.emit)
        main_layout.addWidget(self.btn_start)
        self.update_video_counts(0, 0)

    @staticmethod
    def _make_tab(sections: list) -> QScrollArea:
        """Builds one scrollable tab page from (section_title | None, widget) pairs"""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(10, 8, 12, 10)
        lay.setSpacing(6)
        for idx, (title, widget) in enumerate(sections):
            if title:
                if idx > 0:
                    lay.addSpacing(6)
                lbl = QLabel(title)
                lbl.setObjectName("TabSectionTitle")
                lay.addWidget(lbl)
            lay.addWidget(widget)
        lay.addStretch()
        scroll.setWidget(container)
        return scroll

    def mount_dubbing_form(self, form_widget: QWidget):
        """Places the TopBar's Mode/STT/Translate/Voice selectors inside the Sound tab"""
        self._dubbing_form_layout.addWidget(form_widget)

    def _build_speed_widgets(self):
        # =============================================================
        # 2. SPLIT PIPELINE ARCHITECTURE (AI & TTS vs RENDER & DEMUCS)
        # =============================================================
        self.ai_concurrency_val = 3
        self.render_concurrency_val = 1

        self.pipeline_card = pipeline_card = QFrame()
        pipeline_card.setObjectName("PipelineCard")
        pipeline_card.setStyleSheet(
            "QFrame#PipelineCard { background-color: #161a29; border: 1px solid #2b324b; border-radius: 8px; }"
        )
        pipe_layout = QVBoxLayout(pipeline_card)
        pipe_layout.setContentsMargins(8, 6, 8, 6)
        pipe_layout.setSpacing(4)

        pipe_top = QHBoxLayout()
        pipe_icon = QLabel()
        pipe_icon.setPixmap(qta.icon("fa5s.bolt", color="#f59e0b").pixmap(14, 14))
        self.check_split_pipeline = QCheckBox("⚡ បំបែក AI & Render (Pipeline)")
        self.check_split_pipeline.setChecked(True)
        self.check_split_pipeline.setStyleSheet("font-weight: 700; color: #f8fafc; font-size: 11px; border: none;")
        self.check_split_pipeline.toggled.connect(self.on_split_pipeline_toggled)

        pipe_top.addWidget(pipe_icon)
        pipe_top.addWidget(self.check_split_pipeline)
        pipe_top.addStretch()
        pipe_layout.addLayout(pipe_top)

        pipe_desc = QLabel("AI ធ្វើចប់មួយចូលមួយទៀតភ្លាមៗ រីឯ Render/Demucs ធ្វើម្ដងត្រឹម ១ ឬ ២ ការពារកុំឱ្យគាំង PC")
        pipe_desc.setWordWrap(True)
        pipe_desc.setStyleSheet("color: #94a3b8; font-size: 10px; border: none;")
        pipe_layout.addWidget(pipe_desc)

        # 2b. AI & TTS Speed Control Box (1 - 20)
        self.ai_speed_box = QFrame()
        self.ai_speed_box.setObjectName("SpeedBox")
        self.ai_speed_box.setStyleSheet(
            "QFrame#SpeedBox { background-color: #151824; border: 1px solid #252b40; border-radius: 8px; }"
        )
        ai_box_layout = QVBoxLayout(self.ai_speed_box)
        ai_box_layout.setContentsMargins(8, 6, 8, 6)
        ai_box_layout.setSpacing(5)

        ai_header = QHBoxLayout()
        self.ai_title_lbl = QLabel("⚡ ល្បឿន AI & TTS:")
        self.ai_title_lbl.setStyleSheet("font-weight: 600; color: #f1f5f9; font-size: 11px; border: none;")
        self.ai_badge = QLabel("3 ភាគ")
        self.ai_badge.setObjectName("AccentBadge")
        ai_header.addWidget(self.ai_title_lbl)
        ai_header.addStretch()
        ai_header.addWidget(self.ai_badge)
        ai_box_layout.addLayout(ai_header)

        ai_nums_row = QHBoxLayout()
        ai_nums_row.setSpacing(3)
        self.ai_btn_group = QButtonGroup(self)
        self.ai_num_buttons = {}
        pill_style = """
            QPushButton {
                background-color: #1e2235; color: #cbd5e1; border: 1px solid #2e3450;
                border-radius: 5px; font-size: 10px; font-weight: 600; padding: 2px 0px;
            }
            QPushButton:hover { border-color: #6366f1; color: #ffffff; }
            QPushButton:checked { background-color: #6366f1; color: #ffffff; border: 1px solid #818cf8; }
        """
        for n in range(1, 11):
            btn = QPushButton(str(n))
            btn.setCheckable(True)
            btn.setChecked(n == 3)
            btn.setMinimumWidth(0)
            btn.setFixedHeight(24)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            btn.setStyleSheet(pill_style)
            btn.clicked.connect(lambda checked, val=n: self.set_ai_concurrency(val))
            self.ai_btn_group.addButton(btn, n)
            self.ai_num_buttons[n] = btn
            ai_nums_row.addWidget(btn, stretch=1)
        ai_box_layout.addLayout(ai_nums_row)

        custom_ai_row = QHBoxLayout()
        custom_ai_row.setSpacing(4)
        custom_lbl = QLabel("Custom AI (>10):")
        custom_lbl.setStyleSheet("color: #94a3b8; font-size: 10px; border: none;")
        custom_ai_row.addWidget(custom_lbl)

        for n in (12, 15, 20):
            cbtn = QPushButton(str(n))
            cbtn.setCheckable(True)
            cbtn.setFixedSize(26, 22)
            cbtn.setStyleSheet(pill_style)
            cbtn.clicked.connect(lambda checked, val=n: self.set_ai_concurrency(val))
            self.ai_btn_group.addButton(cbtn, n)
            self.ai_num_buttons[n] = cbtn
            custom_ai_row.addWidget(cbtn)

        custom_ai_row.addStretch()
        step_btn_style = """
            QPushButton {
                background-color: #23283d; color: #e2e8f0; border: 1px solid #353c59;
                border-radius: 4px; font-weight: 700; font-size: 12px; padding: 0px;
            }
            QPushButton:hover { background-color: #313854; }
        """
        self.btn_ai_minus = QPushButton("-")
        self.btn_ai_minus.setFixedSize(22, 22)
        self.btn_ai_minus.setStyleSheet(step_btn_style)
        self.btn_ai_minus.clicked.connect(lambda: self.set_ai_concurrency(self.ai_concurrency_val - 1))

        self.lbl_ai_custom_val = QLabel("3 ភាគ")
        self.lbl_ai_custom_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ai_custom_val.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 11px; min-width: 34px; border: none;")

        self.btn_ai_plus = QPushButton("+")
        self.btn_ai_plus.setFixedSize(22, 22)
        self.btn_ai_plus.setStyleSheet(step_btn_style)
        self.btn_ai_plus.clicked.connect(lambda: self.set_ai_concurrency(self.ai_concurrency_val + 1))

        custom_ai_row.addWidget(self.btn_ai_minus)
        custom_ai_row.addWidget(self.lbl_ai_custom_val)
        custom_ai_row.addWidget(self.btn_ai_plus)
        ai_box_layout.addLayout(custom_ai_row)

        ai_hint = QLabel("💡 ចប់ TTS មួយ ចូលភាគបន្ទាប់រហូតដល់ចប់")
        ai_hint.setStyleSheet("color: #64748b; font-size: 10px; border: none;")
        ai_box_layout.addWidget(ai_hint)

        # 2c. Render & Remove Vocal Speed Control Box (1 - 4)
        self.render_speed_box = QFrame()
        self.render_speed_box.setObjectName("RenderSpeedBox")
        self.render_speed_box.setStyleSheet(
            "QFrame#RenderSpeedBox { background-color: #131b22; border: 1px solid #1e3a3a; border-radius: 8px; }"
        )
        render_box_layout = QVBoxLayout(self.render_speed_box)
        render_box_layout.setContentsMargins(8, 6, 8, 6)
        render_box_layout.setSpacing(5)

        render_header = QHBoxLayout()
        render_title = QLabel("🎬 ល្បឿន Render (Demucs):")
        render_title.setStyleSheet("font-weight: 600; color: #f1f5f9; font-size: 11px; border: none;")
        self.render_badge = QLabel("1 វីដេអូ")
        self.render_badge.setStyleSheet(
            "background-color: #143528; color: #6ee7b7; border: 1px solid #10b981; border-radius: 5px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
        )
        render_header.addWidget(render_title)
        render_header.addStretch()
        render_header.addWidget(self.render_badge)
        render_box_layout.addLayout(render_header)

        render_nums_row = QHBoxLayout()
        render_nums_row.setSpacing(6)
        self.render_btn_group = QButtonGroup(self)
        self.render_num_buttons = {}
        render_pill_style = """
            QPushButton {
                background-color: #1a242b; color: #cbd5e1; border: 1px solid #2b3c47;
                border-radius: 5px; font-size: 10px; font-weight: 600; padding: 3px 6px;
            }
            QPushButton:hover { border-color: #10b981; color: #ffffff; }
            QPushButton:checked { background-color: #059669; color: #ffffff; border: 1px solid #34d399; }
        """
        for val, label in [(1, "1 (ណែនាំ)"), (2, "2"), (3, "3"), (4, "4")]:
            rbtn = QPushButton(label)
            rbtn.setCheckable(True)
            rbtn.setChecked(val == 1)
            rbtn.setMinimumWidth(0)
            rbtn.setFixedHeight(24)
            rbtn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            rbtn.setStyleSheet(render_pill_style)
            rbtn.clicked.connect(lambda checked, v=val: self.set_render_concurrency(v))
            self.render_btn_group.addButton(rbtn, val)
            self.render_num_buttons[val] = rbtn
            render_nums_row.addWidget(rbtn, stretch=1)
        render_box_layout.addLayout(render_nums_row)

        self.render_hint_lbl = QLabel("💡 ណែនាំ ១ ដើម្បីកុំឱ្យគាំង PC / GPU — ចប់ TTS នឹង Pending រង់ចាំ Render ម្ដង 1")
        self.render_hint_lbl.setWordWrap(True)
        self.render_hint_lbl.setStyleSheet("color: #6ee7b7; font-size: 10px; border: none;")
        render_box_layout.addWidget(self.render_hint_lbl)


    def _build_merge_widgets(self):
        self.merge_box = merge_box = QFrame()
        merge_box.setObjectName("MergeBox")
        merge_box.setStyleSheet(
            "QFrame#MergeBox { background-color: #142233; border: 1px solid #2563eb; border-radius: 10px; }"
        )
        merge_box_layout = QVBoxLayout(merge_box)
        merge_box_layout.setContentsMargins(8, 6, 8, 6)
        merge_box_layout.setSpacing(4)

        merge_header = QHBoxLayout()
        merge_icon = QLabel()
        merge_icon.setPixmap(qta.icon("fa5s.sync-alt", color="#38bdf8").pixmap(16, 16))

        self.check_auto_merge = QCheckBox("ផ្គុំវីដេអូ និងសំឡេងស្វ័យប្រវត្តិ (Auto Merge)")
        self.check_auto_merge.setChecked(True)
        self.check_auto_merge.setStyleSheet("font-weight: 700; color: #f8fafc; font-size: 11px; border: none;")
        self.check_auto_merge.toggled.connect(self.on_merge_toggled)

        self.merge_status_badge = QLabel("● សកម្ម")
        self.merge_status_badge.setStyleSheet("color: #10b981; font-weight: 700; font-size: 10px; border: none;")

        merge_header.addWidget(merge_icon)
        merge_header.addWidget(self.check_auto_merge)
        merge_header.addStretch()
        merge_header.addWidget(self.merge_status_badge)
        merge_box_layout.addLayout(merge_header)

        self.check_merge_all_episodes = QCheckBox("🎬 តគ្រប់ភាគចូលគ្នាជា ១ វីដេអូពេញ (Merge All Episodes)")
        self.check_merge_all_episodes.setChecked(False)
        self.check_merge_all_episodes.setStyleSheet("font-weight: 600; color: #93c5fd; font-size: 11px; border: none;")
        self.check_merge_all_episodes.setToolTip("បញ្ចូលគ្រប់ភាគដែល Dubbing ចប់ចូលជា File តែមួយ (Full_Movie_Merged.mp4) ស្វ័យប្រវត្តិពេលចប់")
        self.check_merge_all_episodes.toggled.connect(lambda _c: self._emit_settings_changed())
        merge_box_layout.addWidget(self.check_merge_all_episodes)


    # =========================================================================
    # INLINE INSPECTOR PAGES
    # =========================================================================
    def _build_inline_pages(self):
        self._pages = {}

        # Page 0: Frame
        p_frame = QWidget()
        fl = QVBoxLayout(p_frame)
        fl.setContentsMargins(0, 0, 0, 0)
        self.inline_combo_aspect = QComboBox()
        self.inline_combo_aspect.addItem("Original (រក្សាទំហំដើម)", "Original")
        self.inline_combo_aspect.addItem("📱 9:16 TikTok (Blurred BG)", "9:16_blur_bg")
        self.inline_combo_aspect.addItem("✂️ 9:16 TikTok Center Crop", "9:16_crop")
        self.inline_combo_aspect.addItem("📺 16:9 YouTube Landscape", "16:9")
        self.inline_combo_aspect.addItem("⏹️ 1:1 Square", "1:1")
        self.inline_combo_aspect.currentIndexChanged.connect(self._on_inline_changed)
        fl.addWidget(self.inline_combo_aspect)
        self._pages["Frame"] = p_frame

        # Page 1: Voice & BGM
        p_voice = QWidget()
        vl = QVBoxLayout(p_voice)
        vl.setContentsMargins(0, 0, 0, 0)
        bgm_hdr = QHBoxLayout()
        bgm_hdr.addWidget(QLabel("🎵 កម្រិតភ្លេង BGM:"))
        self.bgm_badge = QLabel("🎵 30%")
        self.bgm_badge.setObjectName("AccentBadge")
        bgm_hdr.addStretch()
        bgm_hdr.addWidget(self.bgm_badge)
        vl.addLayout(bgm_hdr)

        self.bgm_slider = QSlider(Qt.Orientation.Horizontal)
        self.bgm_slider.setRange(0, 150)
        self.bgm_slider.setValue(30)
        self.bgm_slider.setSingleStep(5)
        self.bgm_slider.valueChanged.connect(self.on_bgm_changed)
        vl.addWidget(self.bgm_slider)

        voc_hdr = QHBoxLayout()
        voc_hdr.addWidget(QLabel("🗣️ សំឡេង AI និយាយ (Vocal Boost):"))
        self.inline_lbl_vocal = QLabel("150%")
        self.inline_lbl_vocal.setStyleSheet("color: #c084fc; font-weight: 700;")
        voc_hdr.addStretch()
        voc_hdr.addWidget(self.inline_lbl_vocal)
        vl.addLayout(voc_hdr)

        self.inline_slider_vocal = QSlider(Qt.Orientation.Horizontal)
        self.inline_slider_vocal.setRange(50, 200)
        self.inline_slider_vocal.setValue(150)
        self.inline_slider_vocal.setSingleStep(5)
        self.inline_slider_vocal.valueChanged.connect(self._on_inline_vocal_changed)
        vl.addWidget(self.inline_slider_vocal)

        echo_hdr = QHBoxLayout()
        echo_hdr.addWidget(QLabel("🎙️ កម្រិត Echo សំឡេង AI (Studio Reverb):"))
        self.inline_lbl_echo = QLabel("Echo 15%")
        self.inline_lbl_echo.setStyleSheet("color: #38bdf8; font-weight: 700;")
        echo_hdr.addStretch()
        echo_hdr.addWidget(self.inline_lbl_echo)
        vl.addLayout(echo_hdr)

        self.inline_slider_echo = QSlider(Qt.Orientation.Horizontal)
        self.inline_slider_echo.setRange(0, 50)
        self.inline_slider_echo.setValue(15)
        self.inline_slider_echo.setSingleStep(5)
        self.inline_slider_echo.setToolTip("បន្ថែម Echo/Reverb ស្រាលៗលើសំឡេង AI និយាយឱ្យក្រអួនក្រអៅដូច Studio (0% = បិទ, 15% = ណែនាំ)")
        self.inline_slider_echo.valueChanged.connect(self._on_inline_echo_changed)
        vl.addWidget(self.inline_slider_echo)
        self._pages["Voice"] = p_voice

        # Page 2: Demucs On/Off
        p_demucs = QWidget()
        dl = QVBoxLayout(p_demucs)
        dl.setContentsMargins(0, 0, 0, 0)
        self.inline_check_demucs = QCheckBox("🎧 បើក Demucs ផ្តាច់សំឡេងដើមចេញពីភ្លេង (On / Off)")
        self.inline_check_demucs.setChecked(True)
        self.inline_check_demucs.toggled.connect(self._on_inline_changed)
        dl.addWidget(self.inline_check_demucs)
        d_note = QLabel("💡 បិទ (Off) ជួយឱ្យលឿនជាងមុន ៥-១០ ដង សម្រាប់វីដេអូគ្មានភ្លេង ឬចង់បានសំឡេងខ្មែរសុទ្ធ!")
        d_note.setWordWrap(True)
        d_note.setStyleSheet("color: #94a3b8; font-size: 10px;")
        dl.addWidget(d_note)
        self._pages["Demucs"] = p_demucs

        # Page: Speakers (voice-prints -> one male/female voice per character)
        p_spk = QWidget()
        sl = QVBoxLayout(p_spk)
        sl.setContentsMargins(0, 0, 0, 0)
        self.inline_check_spk_group = QCheckBox("👥 ស្គាល់តួអង្គតាមស្នាមសំឡេង (តួដដែល = សំឡេងដដែល)")
        self.inline_check_spk_group.setChecked(True)
        self.inline_check_spk_group.setToolTip(
            "AI ចែកឃ្លាតាមអ្នកនិយាយ ហើយសម្រេច ប្រុស/ស្រី ម្ដងតែមួយដងសម្រាប់តួនីមួយៗ\n"
            "ដូច្នេះតួមួយ លែងប្ដូរសំឡេង ប្រុស↔ស្រី ចុះឡើងក្នុងភាគតែមួយ")
        self.inline_check_spk_review = QCheckBox("✋ ឈប់ឲ្យខ្ញុំពិនិត្យតួអង្គ មុនបង្កើតសំឡេង")
        self.inline_check_spk_review.setChecked(False)
        self.inline_check_spk_review.setToolTip(
            "ក្រោយបកប្រែរួច កម្មវិធីបង្ហាញបញ្ជីតួអង្គ (មានសំឡេងគំរូ ▶) ឲ្យអ្នកកែ ប្រុស/ស្រី មុនបង្កើតសំឡេងខ្មែរ")
        self.inline_check_spk_group.toggled.connect(self.inline_check_spk_review.setEnabled)
        self.inline_check_spk_group.toggled.connect(self._on_inline_changed)
        self.inline_check_spk_review.toggled.connect(self._on_inline_changed)
        self.inline_check_spk_memory = QCheckBox("🧠 ចាំតួអង្គពីភាគមុន (រឿងតែមួយ = Folder តែមួយ)")
        self.inline_check_spk_memory.setChecked(True)
        self.inline_check_spk_memory.setToolTip(
            "កែ ប្រុស/ស្រី តួណាម្ដងនៅភាគ ១ ភាគបន្ទាប់ៗស្គាល់តួនោះដោយខ្លួនឯង\n"
            "បើតួទាំងអស់ធ្លាប់បានពិនិត្យរួច ភាគនោះនឹងមិនឈប់សួរទៀតទេ")
        self.inline_check_spk_group.toggled.connect(self.inline_check_spk_memory.setEnabled)
        self.inline_check_spk_memory.toggled.connect(self._on_inline_changed)
        btn_forget = QPushButton("🗑 លុបការចងចាំតួអង្គទាំងអស់")
        btn_forget.setToolTip("ប្រើពេលចាំខុស ឬចាប់ផ្ដើមរឿងថ្មីក្នុង Folder ចាស់")
        btn_forget.clicked.connect(self._forget_speakers)
        sl.addWidget(self.inline_check_spk_group)
        sl.addWidget(self.inline_check_spk_review)
        sl.addWidget(self.inline_check_spk_memory)
        sl.addWidget(btn_forget)
        spk_note = QLabel("💡 បើក ✋ ពេលចង់ឲ្យត្រូវ ១០០% — ភាគនីមួយៗនឹងឈប់រង់ចាំអ្នកចុច \"យល់ព្រម\"")
        spk_note.setWordWrap(True)
        spk_note.setStyleSheet("color: #94a3b8; font-size: 10px;")
        sl.addWidget(spk_note)
        self._pages["Speakers"] = p_spk

        # Page 3: Subtitle
        p_sub = QWidget()
        sl = QVBoxLayout(p_sub)
        sl.setContentsMargins(0, 0, 0, 0)
        self.inline_check_sub = QCheckBox("📝 បោះពុម្ព Subtitle ខ្មែរចូលវីដេអូ (Burn Subtitles)")
        self.inline_check_sub.setChecked(True)
        self.inline_check_sub.toggled.connect(self._on_inline_changed)
        sl.addWidget(self.inline_check_sub)
        self.inline_combo_sub_color = QComboBox()
        self.inline_combo_sub_color.addItem("ពណ៌ស ស៊ុមខ្មៅ (White)", "&H00FFFFFF")
        self.inline_combo_sub_color.addItem("ពណ៌លឿង ស៊ុមខ្មៅ (Yellow)", "&H0000FFFF")
        self.inline_combo_sub_color.addItem("ពណ៌ផ្ទៃមេឃ (Cyan)", "&H00FFFF00")
        self.inline_combo_sub_color.currentIndexChanged.connect(self._on_inline_changed)
        sl.addWidget(self.inline_combo_sub_color)
        sub_row = QHBoxLayout()
        self.inline_combo_sub_style = QComboBox()
        self.inline_combo_sub_style.addItem("✒️ អក្សរមានស៊ុមខ្មៅ", "outline")
        self.inline_combo_sub_style.addItem("⬛ ប្រអប់ខ្មៅថ្លា", "box")
        self.inline_combo_sub_style.setToolTip("រចនាបថ Subtitle ខ្មែរ")
        self.inline_combo_sub_style.currentIndexChanged.connect(self._on_inline_changed)
        self.inline_combo_sub_size = QComboBox()
        self.inline_combo_sub_size.addItem("ទំហំ៖ តូច", "small")
        self.inline_combo_sub_size.addItem("ទំហំ៖ មធ្យម", "medium")
        self.inline_combo_sub_size.addItem("ទំហំ៖ ធំ", "large")
        self.inline_combo_sub_size.setCurrentIndex(1)
        self.inline_combo_sub_size.currentIndexChanged.connect(self._on_inline_changed)
        sub_row.addWidget(self.inline_combo_sub_style, stretch=1)
        sub_row.addWidget(self.inline_combo_sub_size, stretch=1)
        sl.addLayout(sub_row)
        sub_tip = QLabel("💡 ពុម្ពអក្សរ Battambang • បើបើក Blur Mask, Subtitle ខ្មែរនឹងនៅចំកណ្ដាលតំបន់ Blur (ជំនួស Subtitle ចាស់)")
        sub_tip.setObjectName("MutedText")
        sub_tip.setWordWrap(True)
        sl.addWidget(sub_tip)
        self._pages["Subtitle"] = p_sub

        # Page 4: Blur Mask
        p_blur = QWidget()
        bl = QVBoxLayout(p_blur)
        bl.setContentsMargins(0, 0, 0, 0)
        self.inline_check_blur = QCheckBox("🙈 បើក Blur Mask បិទបាំង Subtitle ចាស់ខាងក្រោម")
        self.inline_check_blur.setChecked(False)
        self.inline_check_blur.toggled.connect(self._on_inline_changed)
        bl.addWidget(self.inline_check_blur)
        bh_row = QHBoxLayout()
        bh_row.addWidget(QLabel("កម្ពស់ Blur Mask:"))
        self.inline_lbl_blur_h = QLabel("18%")
        bh_row.addStretch()
        bh_row.addWidget(self.inline_lbl_blur_h)
        bl.addLayout(bh_row)
        self.inline_slider_blur_h = QSlider(Qt.Orientation.Horizontal)
        self.inline_slider_blur_h.setRange(10, 35)
        self.inline_slider_blur_h.setValue(18)
        self.inline_slider_blur_h.valueChanged.connect(self._on_blur_slider_changed)
        bl.addWidget(self.inline_slider_blur_h)
        bs_row = QHBoxLayout()
        bs_row.addWidget(QLabel("កម្លាំង Blur:"))
        self.inline_lbl_blur_s = QLabel("70%")
        bs_row.addStretch()
        bs_row.addWidget(self.inline_lbl_blur_s)
        bl.addLayout(bs_row)
        self.inline_slider_blur_s = QSlider(Qt.Orientation.Horizontal)
        self.inline_slider_blur_s.setRange(20, 100)
        self.inline_slider_blur_s.setValue(70)
        self.inline_slider_blur_s.setToolTip("ស្រាល = នៅឃើញរូបខាងក្រោមខ្លះ  •  ខ្លាំង = បិទអក្សរចាស់ជិតឈឹង")
        self.inline_slider_blur_s.valueChanged.connect(
            lambda v: (self.inline_lbl_blur_s.setText(f"{v}%"), self._on_inline_changed()))
        bl.addWidget(self.inline_slider_blur_s)
        blur_tip = QLabel("✋ ទាញ Blur លើ Preview ដើម្បីផ្លាស់ទី ឬពង្រីក ទទឹង/បណ្ដោយ")
        blur_tip.setObjectName("MutedText")
        blur_tip.setWordWrap(True)
        bl.addWidget(blur_tip)
        self._pages["Blur Mask"] = p_blur

        # Page 5: Text Logo (Font, Style, Color, Size & Live Preview)
        p_txt = QWidget()
        tl = QVBoxLayout(p_txt)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(5)
        self.inline_check_txt_logo = QCheckBox("👑 ដាក់អក្សរ Watermark / ឈ្មោះ Channel")
        self.inline_check_txt_logo.setChecked(True)
        self.inline_check_txt_logo.toggled.connect(self._on_inline_changed)
        tl.addWidget(self.inline_check_txt_logo)

        txt_row = QHBoxLayout()
        self.inline_edit_txt_logo = QLineEdit("@HDubbing")
        self.inline_edit_txt_logo.textChanged.connect(self._on_inline_changed)
        self.inline_combo_txt_pos = QComboBox()
        self.inline_combo_txt_pos.addItem("លើស្ដាំ", "top_right")
        self.inline_combo_txt_pos.addItem("លើឆ្វេង", "top_left")
        self.inline_combo_txt_pos.addItem("ក្រោមស្ដាំ", "bottom_right")
        self.inline_combo_txt_pos.addItem("ក្រោមឆ្វេង", "bottom_left")
        self.inline_combo_txt_pos.addItem("កណ្ដាលលើ", "center_top")
        self.inline_combo_txt_pos.addItem("✨ រសាត់ (Moving)", "moving")
        self.inline_combo_txt_pos.addItem("✋ Custom (ទាញលើ Preview)", "custom")
        self.inline_combo_txt_pos.currentIndexChanged.connect(self._on_inline_changed)
        txt_row.addWidget(self.inline_edit_txt_logo, stretch=2)
        txt_row.addWidget(self.inline_combo_txt_pos, stretch=1)
        tl.addLayout(txt_row)

        # Font selector + custom .ttf browse
        font_row = QHBoxLayout()
        self.inline_combo_txt_font = QComboBox()
        for f_label, f_path in get_available_watermark_fonts():
            self.inline_combo_txt_font.addItem(f_label, f_path)
        self.inline_combo_txt_font.currentIndexChanged.connect(self._on_inline_changed)

        btn_browse_font = QPushButton("📂 .ttf")
        btn_browse_font.setFixedWidth(54)
        btn_browse_font.setToolTip("ជ្រើសរើស Font (.ttf / .otf) ពីកុំព្យូទ័រ")
        btn_browse_font.setStyleSheet("padding: 4px 6px; background-color: #1f2438; color: #cbd5e1; border: 1px solid #353d5c; border-radius: 5px; font-size: 10px;")
        btn_browse_font.clicked.connect(self._browse_watermark_font)
        font_row.addWidget(self.inline_combo_txt_font, stretch=1)
        font_row.addWidget(btn_browse_font)
        tl.addLayout(font_row)

        # Style & Color selectors
        sc_row = QHBoxLayout()
        self.inline_combo_txt_style = QComboBox()
        for s_key, s_label in WATERMARK_STYLES.items():
            self.inline_combo_txt_style.addItem(s_label, s_key)
        self.inline_combo_txt_style.currentIndexChanged.connect(self._on_inline_changed)

        self.inline_combo_txt_color = QComboBox()
        for c_label, c_val in WATERMARK_COLORS:
            self.inline_combo_txt_color.addItem(c_label, c_val)
        self.inline_combo_txt_color.currentIndexChanged.connect(self._on_inline_changed)
        sc_row.addWidget(self.inline_combo_txt_style, stretch=3)
        sc_row.addWidget(self.inline_combo_txt_color, stretch=2)
        tl.addLayout(sc_row)

        # Size slider
        sz_row = QHBoxLayout()
        sz_row.addWidget(QLabel("ទំហំអក្សរ (Size):"))
        self.inline_lbl_txt_size = QLabel("24px")
        self.inline_lbl_txt_size.setStyleSheet("color: #14b8a6; font-weight: 700;")
        sz_row.addStretch()
        sz_row.addWidget(self.inline_lbl_txt_size)
        tl.addLayout(sz_row)

        self.inline_slider_txt_size = QSlider(Qt.Orientation.Horizontal)
        self.inline_slider_txt_size.setRange(10, 220)
        self.inline_slider_txt_size.setValue(24)
        self.inline_slider_txt_size.valueChanged.connect(self._on_txt_size_changed)
        tl.addWidget(self.inline_slider_txt_size)

        # Live Watermark Style Preview Box
        self.inline_lbl_txt_preview = QLabel("@HDubbing")
        self.inline_lbl_txt_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inline_lbl_txt_preview.setFixedHeight(38)
        tl.addWidget(self.inline_lbl_txt_preview)
        self._loaded_font_cache = {}
        self._update_watermark_preview()
        txt_tip = QLabel("✋ ទាញ Watermark លើ Preview ដើម្បីផ្លាស់ទី • ទាញជ្រុងដើម្បីពង្រីក/បង្រួម")
        txt_tip.setObjectName("MutedText")
        txt_tip.setWordWrap(True)
        tl.addWidget(txt_tip)
        self._pages["Text Logo"] = p_txt

        # Page 6: Multi Logo (PNG Image Overlays)
        p_mlogo = QWidget()
        ml = QVBoxLayout(p_mlogo)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)
        ml_hint = QLabel("ដាក់រូបភាព Logo PNG បានច្រើន តាមទីតាំងដែលជ្រើស")
        ml_hint.setObjectName("MutedText")
        ml.addWidget(ml_hint)

        ml_ctrl = QHBoxLayout()
        self.inline_combo_logo_pos = QComboBox()
        self.inline_combo_logo_pos.addItem("លើឆ្វេង (Top-Left)", "top_left")
        self.inline_combo_logo_pos.addItem("លើស្ដាំ (Top-Right)", "top_right")
        self.inline_combo_logo_pos.addItem("ក្រោមឆ្វេង (Bottom-Left)", "bottom_left")
        self.inline_combo_logo_pos.addItem("ក្រោមស្ដាំ (Bottom-Right)", "bottom_right")
        self.inline_combo_logo_pos.addItem("កណ្ដាលខាងលើ (Center)", "center_top")
        self.inline_combo_logo_pos.addItem("✨ ចលនារសាត់ (Moving)", "moving")
        self.inline_combo_logo_pos.setToolTip("ទីតាំងសម្រាប់ Logo ថ្មីដែលបន្ថែម — បន្ទាប់មកអាចទាញផ្លាស់ទី/ពង្រីកលើ Preview បាន")

        btn_add_logo = QPushButton("+ បន្ថែម PNG")
        btn_add_logo.setStyleSheet("padding: 4px 8px; background-color: #1e3a5f; color: #ffffff; border-radius: 5px; font-size: 10px;")
        btn_add_logo.clicked.connect(self._add_multi_logo_file)

        btn_clear_logos = QPushButton("សម្អាត")
        btn_clear_logos.setStyleSheet("padding: 4px 8px; background-color: #3b1c24; color: #fca5a5; border-radius: 5px; font-size: 10px;")
        btn_clear_logos.clicked.connect(self._clear_multi_logos)

        ml_ctrl.addWidget(self.inline_combo_logo_pos, stretch=1)
        ml_ctrl.addWidget(btn_add_logo)
        ml_ctrl.addWidget(btn_clear_logos)
        ml.addLayout(ml_ctrl)

        self.inline_logo_list = QListWidget()
        self.inline_logo_list.setFixedHeight(58)
        self.inline_logo_list.setStyleSheet("font-size: 10px;")
        ml.addWidget(self.inline_logo_list)
        self._pages["Multi Logo"] = p_mlogo

        # Page 7: Anti-Copyright Video Effects
        p_fx = QWidget()
        fxl = QVBoxLayout(p_fx)
        fxl.setContentsMargins(0, 0, 0, 0)
        fxl.setSpacing(4)
        self.inline_check_fx_flip = QCheckBox("🪞 ត្រឡប់ឆ្វេង-ស្ដាំ (Horizontal Flip)")
        self.inline_check_fx_zoom = QCheckBox("🔍 Zoom ចូលបន្តិច 1.06x")
        self.inline_check_fx_color = QCheckBox("🎨 បង្កើនពណ៌ & Contrast (Color Boost)")
        self.inline_check_fx_vignette = QCheckBox("🎬 ស៊ុមភាពយន្ត (Cinematic Vignette)")
        for chk in (self.inline_check_fx_flip, self.inline_check_fx_zoom, self.inline_check_fx_color, self.inline_check_fx_vignette):
            chk.toggled.connect(self._on_inline_changed)
            fxl.addWidget(chk)
        self.inline_spin_flip_keep = QSpinBox()
        self.inline_spin_flip_keep.setRange(0, 40)
        self.inline_spin_flip_keep.setValue(14)
        self.inline_spin_flip_keep.setPrefix("អក្សរដើមខាងក្រោមមិនត្រឡប់៖ ")
        self.inline_spin_flip_keep.setSuffix("%")
        self.inline_spin_flip_keep.setToolTip("កម្ពស់បន្ទះខាងក្រោមដែលមិនត្រូវ Flip (0 = ត្រឡប់ទាំងអស់)")
        self.inline_spin_flip_keep.valueChanged.connect(self._on_inline_changed)
        fxl.insertWidget(1, self.inline_spin_flip_keep)
        self._pages["Effect"] = p_fx

        # Page 8: Output & AI Thumbnail
        p_out = QWidget()
        ol = QVBoxLayout(p_out)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(4)
        self.inline_check_thumb = QCheckBox("🖼️ បង្កើត AI Thumbnail 16:9 & 9:16 ស្វ័យប្រវត្តិ")
        self.inline_check_thumb.setChecked(True)
        self.inline_check_thumb.toggled.connect(self._on_inline_changed)
        ol.addWidget(self.inline_check_thumb)
        self.inline_edit_thumb_title = QLineEdit()
        self.inline_edit_thumb_title.setPlaceholderText("ចំណងជើង Thumbnail (ទុកទទេ = Auto)")
        self.inline_edit_thumb_title.textChanged.connect(self._on_inline_changed)
        ol.addWidget(self.inline_edit_thumb_title)
        out_dir_lbl = QLabel("📁 Output: H_Dubbed/ (Videos • Subtitles • Thumbnails)")
        out_dir_lbl.setWordWrap(True)
        out_dir_lbl.setStyleSheet("color: #94a3b8; font-size: 10px;")
        ol.addWidget(out_dir_lbl)
        self._pages["Output"] = p_out

        # Ensure child widgets inside inline pages shrink cleanly without clipping right edge
        for page in self._pages.values():
            for cb in page.findChildren(QComboBox):
                cb.setMinimumWidth(0)
                cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                cb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            for le in page.findChildren(QLineEdit):
                le.setMinimumWidth(0)

    def _add_multi_logo_file(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "ជ្រើសរើសរូបភាព Logo (PNG / JPG)", "", "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if not files:
            return
        pos = self.inline_combo_logo_pos.currentData() or "top_left"
        for f in files:
            self.multi_logos.append({
                "path": f,
                "pos": pos,
                "width": 130,
                "opacity": 0.90,
            })
        self._refresh_logo_list()
        self.refresh_tile_labels()
        self._emit_settings_changed()

    def _clear_multi_logos(self):
        self.multi_logos.clear()
        self._refresh_logo_list()
        self.refresh_tile_labels()
        self._emit_settings_changed()

    def _refresh_logo_list(self):
        self.inline_logo_list.clear()
        for lg in self.multi_logos:
            name = Path(lg.get("path", "")).name
            pos = lg.get("pos", "top_left")
            pos_txt = "✋ custom" if pos == "custom" else pos
            self.inline_logo_list.addItem(f"🖼️ {name}  [{pos_txt}]")

    def _on_inline_vocal_changed(self, val: int):
        self.inline_lbl_vocal.setText(f"{val}%")
        self.refresh_tile_labels()
        self._emit_settings_changed()

    def _on_inline_echo_changed(self, val: int):
        self.inline_lbl_echo.setText("Off (0%)" if val == 0 else f"Echo {val}%")
        self.refresh_tile_labels()
        self._emit_settings_changed()

    def _browse_watermark_font(self):
        fpath, _ = QFileDialog.getOpenFileName(
            self, "ជ្រើសរើស Font (.ttf / .otf)", "C:/Windows/Fonts", "Fonts (*.ttf *.otf)"
        )
        if fpath:
            self._select_or_add_font(self.inline_combo_txt_font, fpath)
            self._on_inline_changed()

    @staticmethod
    def _select_or_add_font(combo: QComboBox, fpath: str):
        idx = combo.findData(fpath)
        if idx < 0 and fpath:
            combo.addItem(f"Custom: {Path(fpath).stem}", fpath)
            idx = combo.findData(fpath)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _update_watermark_preview(self):
        text = self.inline_edit_txt_logo.text().strip() or "@HDubbing"
        font_path = self.inline_combo_txt_font.currentData() or ""
        style_key = self.inline_combo_txt_style.currentData() or "glass_box"
        color = self.inline_combo_txt_color.currentData() or "white"
        if style_key == "cinema_gold" and color == "white":
            color = "#fde047"

        family = ""
        if font_path and Path(font_path).exists():
            if font_path not in self._loaded_font_cache:
                fid = QFontDatabase.addApplicationFont(font_path)
                fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
                self._loaded_font_cache[font_path] = fams[0] if fams else ""
            family = self._loaded_font_cache.get(font_path, "")

        if family:
            self.inline_lbl_txt_preview.setFont(QFont(family, 13, QFont.Weight.Bold))
        else:
            self.inline_lbl_txt_preview.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))

        bg_map = {
            "glass_box": "background-color: rgba(0, 0, 0, 140); border: 1px solid #334155;",
            "outline_shadow": "background-color: #0b0e17; border: 1px solid #1e293b;",
            "neon_glow": "background-color: #130b24; border: 1.5px solid #a855f7;",
            "cinema_gold": "background-color: #141008; border: 1px solid #ca8a04;",
            "red_badge": "background-color: #b91c1c; border: 1px solid #fca5a5;",
            "clean_shadow": "background-color: #0f131f; border: 1px dashed #334155;",
        }
        bg_css = bg_map.get(style_key, bg_map["glass_box"])
        self.inline_lbl_txt_preview.setText(text)
        self.inline_lbl_txt_preview.setStyleSheet(
            f"{bg_css} color: {color}; border-radius: 6px; padding: 2px 8px; font-weight: 800;"
        )

    def _forget_speakers(self):
        from PyQt6.QtWidgets import QMessageBox
        from core.speaker_cluster import clear_all_libraries
        if QMessageBox.question(self, "លុបការចងចាំតួអង្គ",
                                "លុបការចងចាំ ប្រុស/ស្រី និងឈ្មោះតួអង្គ សម្រាប់គ្រប់រឿងទាំងអស់?")                 != QMessageBox.StandardButton.Yes:
            return
        n = clear_all_libraries()
        QMessageBox.information(self, "លុបការចងចាំតួអង្គ", f"✅ បានលុប ({n} រឿង)")

    def _on_blur_slider_changed(self, v: int):
        self.inline_lbl_blur_h.setText(f"{v}%")
        if not self._restoring_presets:
            self.blur_rect = None  # slider = classic full-width band at the bottom
        self._on_inline_changed()

    def _on_txt_size_changed(self, v: int):
        self.inline_lbl_txt_size.setText(f"{v}px")
        if self.watermark_layout and not self._restoring_presets:
            self.watermark_layout["size"] = v / max(1.0, self._preview_out_h)
        self._on_inline_changed()

    def apply_overlay_edit(self, data: dict):
        """Called when the user drags/resizes an overlay on the preview."""
        kind = data.get("kind")
        self._restoring_presets = True
        try:
            if kind == "blur":
                self.blur_rect = {k: round(float(data[k]), 4) for k in ("x", "y", "w", "h")}
                self.inline_check_blur.setChecked(True)
                self.inline_slider_blur_h.setValue(max(10, min(35, int(round(self.blur_rect["h"] * 100)))))
                self.inline_lbl_blur_h.setText(f"{int(round(self.blur_rect['h'] * 100))}%")
            elif kind == "watermark":
                self._preview_out_h = float(data.get("out_h", self._preview_out_h) or self._preview_out_h)
                self.watermark_layout = {
                    "x": round(float(data["x"]), 4), "y": round(float(data["y"]), 4), "size": round(float(data["size"]), 5)
                }
                idx = self.inline_combo_txt_pos.findData("custom")
                self.inline_combo_txt_pos.setCurrentIndex(idx)
                px = int(round(self.watermark_layout["size"] * self._preview_out_h))
                self.inline_slider_txt_size.setValue(max(10, min(220, px)))
                self.inline_lbl_txt_size.setText(f"{px}px")
            elif kind == "logo":
                i = int(data.get("index", -1))
                if 0 <= i < len(self.multi_logos):
                    self.multi_logos[i]["pos"] = "custom"
                    self.multi_logos[i]["rect"] = {k: round(float(data[k]), 4) for k in ("x", "y", "w", "h")}
                    self._refresh_logo_list()
        finally:
            self._restoring_presets = False
        self.mark_preset_saved("✓ បានរក្សាទុកទីតាំង")
        self._emit_settings_changed()

    def _on_inline_changed(self, *_args):
        if not self._restoring_presets and self.inline_combo_txt_pos.currentData() != "custom":
            self.watermark_layout = None
        self._update_watermark_preview()
        self.refresh_tile_labels()
        self._emit_settings_changed()

    def refresh_tile_labels(self):
        """Kept for compatibility: settings are now shown directly in the tabs, nothing to summarise"""
        return

    # =========================================================================
    # PRESET / COUNTER / STATE SYNC
    # =========================================================================
    def update_video_counts(self, total: int, completed: int = 0):
        self.lbl_total_videos.setText(f"សរុប: {total} វីដេអូ")
        self.lbl_done_videos.setText(f"រួចរាល់: {completed}")
        if total > 0:
            self.btn_start.setEnabled(True)
            self.btn_start.setIcon(qta.icon("fa5s.rocket", color="#ffffff"))
            self.btn_start.setText(f"  ③ ចាប់ផ្តើម Auto Dubbing ({total} វីដេអូ)")
            self.btn_start.setToolTip("ចាប់ផ្ដើម Dub វីដេអូទាំងអស់ក្នុងបញ្ជី")
        else:
            self.btn_start.setEnabled(False)
            self.btn_start.setIcon(qta.icon("fa5s.plus-circle", color="#a8868c"))
            self.btn_start.setText("  សូមបន្ថែមវីដេអូសិន (① Media Bin)")
            self.btn_start.setToolTip("ទាញទម្លាក់វីដេអូ ឬចុច + File / + Folder នៅខាងឆ្វេង")

    def _emit_settings_changed(self):
        if not self._restoring_presets:
            self.settings_changed.emit()

    def select_preset_profile(self, profile_name: str, emit_signal: bool = True):
        if profile_name in self.preset_profile_buttons:
            self.preset_profile_buttons[profile_name].setChecked(True)
        else:
            self.preset_btn_group.setExclusive(False)
            for b in self.preset_profile_buttons.values():
                b.setChecked(False)
            self.preset_btn_group.setExclusive(True)
        if emit_signal and not self._restoring_presets and profile_name in self.preset_profile_buttons:
            self.preset_profile_selected.emit(profile_name)

    def mark_preset_saved(self, label: str = "✓ បានចងចាំស្រាប់"):
        self.saved_badge.setText(label)

    def collect_inline_settings(self) -> dict:
        """Collects all ControlPanel inline control values into a dictionary"""
        return {
            "aspect_ratio": self.inline_combo_aspect.currentData() or "Original",
            "blur_mask": self.inline_check_blur.isChecked(),
            "blur_height": self.inline_slider_blur_h.value() / 100.0,
            "blur_strength": self.inline_slider_blur_s.value() / 100.0,
            "watermark_text": self.inline_edit_txt_logo.text().strip() if self.inline_check_txt_logo.isChecked() else "",
            "watermark_pos": self.inline_combo_txt_pos.currentData() or "top_right",
            "watermark_layout": dict(self.watermark_layout) if (
                self.watermark_layout and self.inline_combo_txt_pos.currentData() == "custom") else None,
            "blur_rect": dict(self.blur_rect) if self.blur_rect else None,
            "watermark_font": self.inline_combo_txt_font.currentData() or "",
            "watermark_style": self.inline_combo_txt_style.currentData() or "glass_box",
            "watermark_color": self.inline_combo_txt_color.currentData() or "white",
            "watermark_size": self.inline_slider_txt_size.value(),
            "burn_subtitles": self.inline_check_sub.isChecked(),
            "subtitle_color": self.inline_combo_sub_color.currentData() or "&H00FFFFFF",
            "subtitle_style": self.inline_combo_sub_style.currentData() or "outline",
            "subtitle_size": self.inline_combo_sub_size.currentData() or "medium",
            "bgm_volume": self.get_bgm_volume(),
            "vocal_volume": self.inline_slider_vocal.value() / 100.0,
            "echo_level": self.inline_slider_echo.value() / 100.0,
            "use_demucs": self.is_demucs_enabled(),
            "speaker_grouping": self.inline_check_spk_group.isChecked(),
            "review_speakers": self.inline_check_spk_group.isChecked() and self.inline_check_spk_review.isChecked(),
            "speaker_memory": self.inline_check_spk_group.isChecked() and self.inline_check_spk_memory.isChecked(),
            "multi_logos": list(self.multi_logos),
            "effect_flip": self.inline_check_fx_flip.isChecked(),
            "flip_keep_sub": self.inline_spin_flip_keep.value(),
            "effect_zoom": self.inline_check_fx_zoom.isChecked(),
            "effect_color": self.inline_check_fx_color.isChecked(),
            "effect_vignette": self.inline_check_fx_vignette.isChecked(),
            "generate_thumbnail": self.is_thumbnail_enabled(),
            "thumbnail_title": self.inline_edit_thumb_title.text().strip(),
            "split_pipeline": self.is_split_pipeline_enabled(),
            "ai_concurrency": self.get_ai_concurrency(),
            "render_concurrency": self.get_render_concurrency(),
            "auto_merge": self.check_auto_merge.isChecked(),
            "merge_all_episodes": self.check_merge_all_episodes.isChecked(),
        }

    def apply_saved_presets(self, presets: dict):
        """Restores all saved preset values onto ControlPanel UI without triggering save loops"""
        self._restoring_presets = True
        try:
            self.select_preset_profile(presets.get("preset_profile", "Original"), emit_signal=False)

            aspect = presets.get("aspect_ratio", "Original")
            idx_a = self.inline_combo_aspect.findData(aspect)
            if idx_a >= 0:
                self.inline_combo_aspect.setCurrentIndex(idx_a)

            self.inline_check_demucs.setChecked(bool(presets.get("use_demucs", True)))
            self.inline_check_spk_group.setChecked(bool(presets.get("speaker_grouping", True)))
            self.inline_check_spk_review.setChecked(bool(presets.get("review_speakers", False)))
            self.inline_check_spk_review.setEnabled(self.inline_check_spk_group.isChecked())
            self.inline_check_spk_memory.setChecked(bool(presets.get("speaker_memory", True)))
            self.inline_check_spk_memory.setEnabled(self.inline_check_spk_group.isChecked())
            self.inline_check_sub.setChecked(bool(presets.get("burn_subtitles", True)))
            for combo, key, default in ((self.inline_combo_sub_style, "subtitle_style", "outline"),
                                        (self.inline_combo_sub_size, "subtitle_size", "medium")):
                k = combo.findData(presets.get(key, default))
                if k >= 0:
                    combo.setCurrentIndex(k)
            idx_sc = self.inline_combo_sub_color.findData(presets.get("subtitle_color", "&H00FFFFFF"))
            if idx_sc >= 0:
                self.inline_combo_sub_color.setCurrentIndex(idx_sc)

            self.inline_check_blur.setChecked(bool(presets.get("blur_mask", False)))
            self.blur_rect = dict(presets["blur_rect"]) if presets.get("blur_rect") else None
            self.watermark_layout = dict(presets["watermark_layout"]) if presets.get("watermark_layout") else None
            bh = int(float(presets.get("blur_height", 0.18)) * 100)
            self.inline_slider_blur_h.setValue(max(10, min(35, bh)))
            self.inline_lbl_blur_h.setText(f"{self.inline_slider_blur_h.value()}%")
            bs = int(round(float(presets.get("blur_strength", 0.7) or 0.7) * 100))
            self.inline_slider_blur_s.setValue(max(20, min(100, bs)))
            self.inline_lbl_blur_s.setText(f"{self.inline_slider_blur_s.value()}%")

            wm = str(presets.get("watermark_text", ""))
            self.inline_check_txt_logo.setChecked(bool(wm.strip()))
            if wm.strip():
                self.inline_edit_txt_logo.setText(wm)
            idx_wp = self.inline_combo_txt_pos.findData(presets.get("watermark_pos", "top_right"))
            if idx_wp >= 0:
                self.inline_combo_txt_pos.setCurrentIndex(idx_wp)

            self._select_or_add_font(self.inline_combo_txt_font, str(presets.get("watermark_font", "") or ""))
            idx_ws = self.inline_combo_txt_style.findData(presets.get("watermark_style", "glass_box"))
            if idx_ws >= 0:
                self.inline_combo_txt_style.setCurrentIndex(idx_ws)
            idx_wc = self.inline_combo_txt_color.findData(presets.get("watermark_color", "white"))
            if idx_wc >= 0:
                self.inline_combo_txt_color.setCurrentIndex(idx_wc)
            wsz = max(10, min(220, int(presets.get("watermark_size", 24))))
            self.inline_slider_txt_size.setValue(wsz)
            self.inline_lbl_txt_size.setText(f"{wsz}px")
            self._update_watermark_preview()

            self.multi_logos = [dict(x) for x in (presets.get("multi_logos", []) or [])]
            self._refresh_logo_list()

            self.inline_check_fx_flip.setChecked(bool(presets.get("effect_flip", False)))
            self.inline_spin_flip_keep.setValue(int(presets.get("flip_keep_sub", 14)))
            self.inline_check_fx_zoom.setChecked(bool(presets.get("effect_zoom", False)))
            self.inline_check_fx_color.setChecked(bool(presets.get("effect_color", False)))
            self.inline_check_fx_vignette.setChecked(bool(presets.get("effect_vignette", False)))

            self.inline_check_thumb.setChecked(bool(presets.get("generate_thumbnail", True)))
            self.inline_edit_thumb_title.setText(str(presets.get("thumbnail_title", "")))

            vocal_pct = int(float(presets.get("vocal_volume", 1.50)) * 100)
            self.inline_slider_vocal.setValue(max(50, min(200, vocal_pct)))
            self.inline_lbl_vocal.setText(f"{self.inline_slider_vocal.value()}%")

            echo_pct = int(float(presets.get("echo_level", 0.15)) * 100)
            self.inline_slider_echo.setValue(max(0, min(50, echo_pct)))
            self.inline_lbl_echo.setText("Off (0%)" if echo_pct == 0 else f"Echo {echo_pct}%")

            auto_merge = bool(presets.get("auto_merge", True))
            self.check_auto_merge.setChecked(auto_merge)
            self.on_merge_toggled(auto_merge)
            self.check_merge_all_episodes.setChecked(bool(presets.get("merge_all_episodes", False)))

            split_pipe = bool(presets.get("split_pipeline", True))
            self.check_split_pipeline.setChecked(split_pipe)
            self.on_split_pipeline_toggled(split_pipe)

            self.set_ai_concurrency(int(presets.get("ai_concurrency", 3)))
            self.set_render_concurrency(int(presets.get("render_concurrency", 1)))
            self.set_bgm_volume(float(presets.get("bgm_volume", 0.30)))

            self.refresh_tile_labels()
            self.mark_preset_saved("✓ បានចងចាំស្រាប់")
        finally:
            self._restoring_presets = False

    def on_merge_toggled(self, checked: bool):
        if checked:
            self.merge_status_badge.setText("● សកម្ម")
            self.merge_status_badge.setStyleSheet("color: #10b981; font-weight: 700; font-size: 10px; border: none;")
        else:
            self.merge_status_badge.setText("○ បិទ")
            self.merge_status_badge.setStyleSheet("color: #94a3b8; font-weight: 700; font-size: 10px; border: none;")
        self.check_merge_all_episodes.setEnabled(checked)
        self._emit_settings_changed()

    def on_split_pipeline_toggled(self, checked: bool):
        self.render_speed_box.setVisible(checked)
        if checked:
            self.ai_title_lbl.setText("⚡ ល្បឿន AI & TTS:")
        else:
            self.ai_title_lbl.setText("⚡ ដំណើរការរួម (Unified):")
        self._emit_settings_changed()

    def set_ai_concurrency(self, val: int):
        val = max(1, min(20, int(val)))
        self.ai_concurrency_val = val
        self.ai_badge.setText(f"{val} ភាគ")
        self.lbl_ai_custom_val.setText(f"{val} ភាគ")
        if val in self.ai_num_buttons:
            self.ai_num_buttons[val].setChecked(True)
        else:
            self.ai_btn_group.setExclusive(False)
            for b in self.ai_num_buttons.values():
                b.setChecked(False)
            self.ai_btn_group.setExclusive(True)
        self._emit_settings_changed()

    def set_render_concurrency(self, val: int):
        val = max(1, min(4, int(val)))
        self.render_concurrency_val = val
        self.render_badge.setText(f"{val} វីដេអូ")
        if val in self.render_num_buttons:
            self.render_num_buttons[val].setChecked(True)
        if val == 1:
            self.render_hint_lbl.setText("💡 ណែនាំ ១ ដើម្បីកុំឱ្យគាំង PC / GPU — ចប់ TTS នឹង Pending រង់ចាំ Render ម្ដង 1")
            self.render_hint_lbl.setStyleSheet("color: #6ee7b7; font-size: 10px; border: none;")
        else:
            self.render_hint_lbl.setText(f"⚡ ពេលចប់ TTS នឹង Pending រង់ចាំ Render ម្ដង {val} វីដេអូស្របគ្នា")
            self.render_hint_lbl.setStyleSheet("color: #fcd34d; font-size: 10px; border: none;")
        self._emit_settings_changed()

    def is_split_pipeline_enabled(self) -> bool:
        return self.check_split_pipeline.isChecked()

    def get_ai_concurrency(self) -> int:
        return self.ai_concurrency_val

    def get_render_concurrency(self) -> int:
        return self.render_concurrency_val

    def is_demucs_enabled(self) -> bool:
        return self.inline_check_demucs.isChecked()

    def is_thumbnail_enabled(self) -> bool:
        return self.inline_check_thumb.isChecked()

    def is_merge_all_episodes_enabled(self) -> bool:
        return self.check_auto_merge.isChecked() and self.check_merge_all_episodes.isChecked()

    def on_bgm_changed(self, val: int):
        if val == 0:
            self.bgm_badge.setText("🔇 0% (បិទភ្លេង)")
            self.bgm_badge.setStyleSheet("color: #ef4444; font-weight: 700; font-size: 11px;")
        elif val > 100:
            self.bgm_badge.setText(f"🔥 {val}% (Boost)")
            self.bgm_badge.setStyleSheet("color: #f59e0b; font-weight: 700; font-size: 11px;")
        else:
            self.bgm_badge.setText(f"🎵 {val}%")
            self.bgm_badge.setStyleSheet("color: #818cf8; font-weight: 700; font-size: 11px;")
        self.refresh_tile_labels()
        self.bgm_volume_changed.emit(val)
        self._emit_settings_changed()

    def get_bgm_volume(self) -> float:
        return self.bgm_slider.value() / 100.0

    def set_bgm_volume(self, val_float: float):
        percent = int(val_float * 100)
        self.bgm_slider.setValue(max(0, min(150, percent)))
