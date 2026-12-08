"""
Top Bar & Sub-toolbar for H Dubbing
Compact studio header:
- Single row: Logo, Title, Version, API Key, Output Folder, User Guide, Settings menu (Theme + Advanced)
- self.dubbing_form: Mode (Batch/Recap), STT, Translation model and TTS voice; mounted by
  MainWindow into the ControlPanel "🎙 សំឡេង" tab
"""
from PyQt6.QtWidgets import (
    QHBoxLayout, QVBoxLayout, QGridLayout, QLabel, QPushButton, QComboBox,
    QButtonGroup, QFrame, QSizePolicy, QWidget, QMenu
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import (
    QAction, QActionGroup, QPixmap, QPainter, QLinearGradient, QColor, QFont,
    QFontMetrics, QPainterPath, QPen
)
import qtawesome as qta
from config.settings import get_gemini_api_key, APP_ICON_PNG
from config.version import APP_VERSION, APP_NAME, APP_AUTHOR, APP_AUTHOR_LATIN
from ui.styles.theme_manager import get_available_themes, load_saved_theme


class Rgb3DTitleLabel(QLabel):
    """Custom 3D extruded RGB animated gradient text logo for the TopBar."""

    def __init__(self, text: str = "H Dubbing", parent=None):
        super().__init__(text, parent)
        self._text = text
        self._phase = 0.0
        self._font = QFont("Segoe UI", 15, QFont.Weight.Black)
        self._font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.7)
        self.setFont(self._font)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        fm = QFontMetrics(self._font)
        rect = fm.boundingRect(self._text)
        self.setFixedSize(rect.width() + 20, rect.height() + 12)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance_rgb)
        self._timer.start(50)

    def _advance_rgb(self):
        self._phase = (self._phase + 0.015) % 1.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        fm = QFontMetrics(self._font)
        base_x = 4.0
        base_y = float(fm.ascent()) + 4.0

        path = QPainterPath()
        path.addText(base_x, base_y, self._font, self._text)

        # 1. Multi-layer 3D extrusion depth (back to front)
        depth_layers = [
            (4.5, 4.5, QColor(15, 23, 42, 220)),
            (3.6, 3.6, QColor(88, 28, 135, 220)),
            (2.7, 2.7, QColor(14, 116, 144, 225)),
            (1.8, 1.8, QColor(190, 24, 93, 230)),
            (0.9, 0.9, QColor(2, 132, 199, 235)),
        ]
        for dx, dy, col in depth_layers:
            painter.save()
            painter.translate(dx, dy)
            painter.fillPath(path, col)
            painter.restore()

        # 2. Animated flowing RGB spectrum face gradient
        w = max(120.0, float(self.width()))
        grad = QLinearGradient(-w * self._phase, 0.0, w * (1.8 - self._phase), 0.0)
        grad.setSpread(QLinearGradient.Spread.RepeatSpread)
        rgb_stops = [
            (0.00, QColor("#ff2a85")),
            (0.18, QColor("#ff8c00")),
            (0.36, QColor("#fde047")),
            (0.54, QColor("#00f5a0")),
            (0.72, QColor("#00d9f5")),
            (0.90, QColor("#8b5cf6")),
            (1.00, QColor("#ff2a85")),
        ]
        for pos, col in rgb_stops:
            grad.setColorAt(pos, col)

        painter.setPen(QPen(QColor(255, 255, 255, 110), 0.8))
        painter.setBrush(grad)
        painter.drawPath(path)

        # 3. Crisp top highlight bevel for true 3D gloss
        painter.save()
        painter.translate(-0.5, -0.6)
        painter.setPen(QPen(QColor(255, 255, 255, 95), 0.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.restore()
        painter.end()


class TopBar(QFrame):
    api_key_clicked = pyqtSignal()
    theme_changed = pyqtSignal(str)
    preferences_changed = pyqtSignal()
    guide_clicked = pyqtSignal()
    advanced_settings_requested = pyqtSignal()
    check_updates_requested = pyqtSignal()
    background_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBarFrame")
        self._restoring_prefs = False
        self.init_ui()

    def init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 6, 14, 6)
        root.setSpacing(6)

        # =============================================================
        # ROW 1: Branding + API Key + Theme + Guide + Export + Settings
        # =============================================================
        row1 = QHBoxLayout()
        row1.setSpacing(10)

        logo_icon = QLabel()
        dpr = self.devicePixelRatioF() or 1.0
        if APP_ICON_PNG.exists():
            pix = QPixmap(str(APP_ICON_PNG)).scaled(
                int(40 * dpr), int(40 * dpr),
                Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            pix.setDevicePixelRatio(dpr)
            logo_icon.setPixmap(pix)
        else:
            logo_icon.setPixmap(qta.icon("fa5s.cubes", color="#ff2d46").pixmap(36, 36))
        logo_icon.setFixedSize(40, 40)

        # Two-line brand text: big white name + letter-spaced red tagline
        brand_box = QVBoxLayout()
        brand_box.setSpacing(0)
        brand_box.setContentsMargins(2, 0, 6, 0)
        brand_name = QLabel("H DUBBING")
        brand_name.setStyleSheet(
            "color: #ffffff; font-family: 'Segoe UI'; font-size: 19px; font-weight: 900;"
            "letter-spacing: 1px; background: transparent; border: none;"
        )
        brand_tag = QLabel("KHMER AI STUDIO")
        brand_tag.setStyleSheet(
            "color: #ff3b52; font-family: 'Segoe UI'; font-size: 10px; font-weight: 800;"
            "letter-spacing: 3px; background: transparent; border: none;"
        )
        brand_box.addWidget(brand_name)
        brand_box.addWidget(brand_tag)
        brand_tip = f"{APP_NAME} v{APP_VERSION}\nបង្កើតដោយ {APP_AUTHOR} ({APP_AUTHOR_LATIN})"
        logo_icon.setToolTip(brand_tip)
        brand_name.setToolTip(brand_tip)

        badge = QPushButton(f"v{APP_VERSION}")
        self.version_badge = badge
        badge.setCursor(Qt.CursorShape.PointingHandCursor)
        badge.setToolTip("ចុចដើម្បីពិនិត្យ Update")
        badge.clicked.connect(self.check_updates_requested.emit)
        badge.setStyleSheet(
            "color: #ff8a98; background-color: rgba(220, 20, 50, 0.22);"
            "border: 1px solid rgba(255, 60, 85, 0.55); border-radius: 12px;"
            "padding: 3px 14px; font-family: 'Segoe UI'; font-size: 12px; font-weight: 700;"
        )

        row1.addWidget(logo_icon)
        row1.addLayout(brand_box)
        row1.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        credit = QLabel(f"បង្កើតដោយ <b>{APP_AUTHOR}</b>")
        credit.setToolTip(f"Created by {APP_AUTHOR_LATIN}")
        credit.setStyleSheet(
            "color: #b9a3a8; font-size: 12px; background: transparent; border: none; padding-left: 4px;"
        )
        row1.addWidget(credit, 0, Qt.AlignmentFlag.AlignVCenter)
        row1.addStretch()

        self.btn_api_key = QPushButton(" API Key")
        self.btn_api_key.setObjectName("ApiKeyBtn")
        self.btn_api_key.setIcon(qta.icon("fa5s.key", color="#f59e0b"))
        self.btn_api_key.setToolTip("កំណត់ Gemini API Key (Configure API Key)")
        self.btn_api_key.setStyleSheet("font-weight: 600; padding: 5px 10px;")
        self.btn_api_key.clicked.connect(self.api_key_clicked.emit)
        row1.addWidget(self.btn_api_key)


        self.btn_guide = QPushButton("📖 របៀបប្រើប្រាស់")
        self.btn_guide.setStyleSheet(
            "font-weight: 700; padding: 5px 10px; background-color: #1e2438; color: #f8fafc; border: 1px solid #333c59; border-radius: 6px;"
        )
        self.btn_guide.setToolTip("បើកមគ្គុទ្ទេសក៍ណែនាំការប្រើប្រាស់កម្មវិធី (User Guide)")
        self.btn_guide.clicked.connect(self.guide_clicked.emit)
        row1.addWidget(self.btn_guide)

        self.btn_export = QPushButton(" Folder លទ្ធផល")
        self.btn_export.setObjectName("PrimaryBtn")
        self.btn_export.setIcon(qta.icon("fa5s.folder-open", color="#ffffff"))
        self.btn_export.setToolTip("បើក Folder ដែលរក្សាទុកវីដេអូ Subtitle និង Thumbnail ដែលបាន Dub រួច")
        row1.addWidget(self.btn_export)

        # Settings gear: Theme submenu + advanced preset dialog
        self.btn_settings = QPushButton()
        self.btn_settings.setIcon(qta.icon("fa5s.cog", color="#cbd5e1"))
        self.btn_settings.setToolTip("ការកំណត់ (Theme • Preset កម្រិតខ្ពស់)")
        self.btn_settings.setFixedWidth(40)
        settings_menu = QMenu(self.btn_settings)
        theme_menu = settings_menu.addMenu("🎨 Theme / ពណ៌កម្មវិធី")
        self.theme_action_group = QActionGroup(self)
        self.theme_action_group.setExclusive(True)
        saved_theme = load_saved_theme()
        for k, name in get_available_themes().items():
            act = QAction(name, self)
            act.setCheckable(True)
            act.setChecked(k == saved_theme)
            act.triggered.connect(lambda _chk, key=k: self.theme_changed.emit(key))
            self.theme_action_group.addAction(act)
            theme_menu.addAction(act)
        settings_menu.addSeparator()
        act_bg = settings_menu.addAction("🖼 ផ្ទៃខាងក្រោយ (Background)...")
        act_bg.triggered.connect(self.background_requested.emit)
        act_adv = settings_menu.addAction("⚙️ Preset កម្រិតខ្ពស់ (Advanced Settings)...")
        act_adv.triggered.connect(self.advanced_settings_requested.emit)
        act_upd = settings_menu.addAction(f"🔄 ពិនិត្យ Update (កំណែ v{APP_VERSION})")
        act_upd.triggered.connect(self.check_updates_requested.emit)
        settings_menu.addSeparator()
        act_about = settings_menu.addAction("ℹ️ អំពីកម្មវិធី (About)")
        act_about.triggered.connect(self._show_about)
        self.btn_settings.setMenu(settings_menu)
        self.btn_settings.setStyleSheet("QPushButton::menu-indicator { image: none; width: 0px; }")
        row1.addWidget(self.btn_settings)

        root.addLayout(row1)

        # =============================================================
        # Dubbing selectors (Mode + STT + Translation + Voice).
        # Built here so existing code keeps using top_bar.combo_*, but shown
        # inside the ControlPanel "🎙 សំឡេង" tab via self.dubbing_form.
        # =============================================================
        self.dubbing_form = QWidget()
        form = QGridLayout(self.dubbing_form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(6)
        form.setColumnStretch(1, 1)

        def _form_label(text):
            lbl = QLabel(text)
            lbl.setObjectName("MutedText")
            return lbl

        self.btn_batch = QPushButton("Batch Mode")
        self.btn_batch.setObjectName("ModeBtn")
        self.btn_batch.setCheckable(True)
        self.btn_batch.setChecked(True)
        self.btn_batch.setIcon(qta.icon("fa5s.layer-group", color="#c7d2fe"))
        self.btn_batch.setToolTip("Batch Mode: Dub វីដេអូទាំងអស់ក្នុងបញ្ជីជាភាសាខ្មែរ (បកប្រែ + បញ្ចូលសំឡេង)")

        self.btn_recap = QPushButton("Recap Mode")
        self.btn_recap.setObjectName("ModeBtn")
        self.btn_recap.setCheckable(True)
        self.btn_recap.setIcon(qta.icon("fa5s.film", color="#94a3b8"))
        self.btn_recap.setToolTip("Recap Mode: Dub ដូច Batch ហើយ AI បង្កើតចំណងជើងរឿង និងសេចក្តីសង្ខេបជាភាសាខ្មែរបន្ថែម (សម្រាប់ Post TikTok/YouTube)")

        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.btn_batch)
        self.mode_group.addButton(self.btn_recap)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        for b in (self.btn_batch, self.btn_recap):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            mode_row.addWidget(b)
        form.addWidget(_form_label("Mode:"), 0, 0)
        form.addLayout(mode_row, 0, 1)

        self.combo_stt = QComboBox()
        self.combo_stt.addItem("🎙️ Local Whisper (0 Token - Free)", "whisper_local")
        self.combo_stt.addItem("☁️ Nisay Transcribe Cloud", "nisay_cloud")
        self.combo_stt.addItem("⚡ Nisay N3 Transcribe — លឿន (Token ច្រើនជាង)", "nisay_cloud_n3")
        self.combo_stt.addItem("💎 Gemini 4 STT — យឺត (50,000 Token/ដង)", "nisay_cloud_gemini")
        self.combo_stt.setToolTip("ជម្រើស STT៖ ប្រើ Local Whisper (ឥតគិតថ្លៃ 0 Token) ដើម្បីទុក Token ទាំងអស់សម្រាប់តែការបកប្រែ!")
        form.addWidget(_form_label("STT (សំឡេង→អក្សរ):"), 1, 0)
        form.addWidget(self.combo_stt, 1, 1)

        self.combo_whisper = QComboBox()
        self.combo_whisper.addItem("⚡ base — លឿន (⚠️ ខកឃ្លាច្រើន ស្ដាប់ខុសច្រើន)", "base")
        self.combo_whisper.addItem("✅ small — មធ្យម", "small")
        self.combo_whisper.addItem("🎯 medium — ត្រឹមត្រូវ (យឺត)", "medium")
        self.combo_whisper.addItem("🏆 turbo — ល្អបំផុត + លឿន (GPU ណែនាំ)", "turbo")
        self.combo_whisper.setToolTip(
            "ម៉ូដែល Whisper សម្រាប់ស្ដាប់សំឡេងដើម។ ម៉ូដែលធំ = ស្ដាប់ត្រូវជាង (ភាសាចិន/កូរ៉េ) តែយឺតជាង។\n"
            "ម៉ូដែលដែលមិនទាន់មាន នឹងទាញយកដោយស្វ័យប្រវត្តិនៅលើកដំបូង។"
        )
        self.combo_whisper.setCurrentIndex(3)  # turbo: base misses many lines in noisy drama audio
        form.addWidget(_form_label("ម៉ូដែល Whisper:"), 2, 0)
        form.addWidget(self.combo_whisper, 2, 1)
        self.combo_stt.currentIndexChanged.connect(
            lambda _i: self.combo_whisper.setEnabled(self.combo_stt.currentData() == "whisper_local")
        )

        self.combo_translator = QComboBox()
        self.combo_translator.addItem("🌙 Nisay: ChatGPT 5.6 Luna (ណែនាំ)", "gpt-5.6-luna")
        self.combo_translator.addItem("🪶 Nisay: Claude Haiku 5.5 (លឿន)", "claude-haiku-5-5")
        self.combo_translator.addItem("✴️ Nisay: Muse Spark", "muse-spark")
        self.combo_translator.addItem("☀️ Nisay: ChatGPT 5.6 Sol", "gpt-5.6-sol")
        self.combo_translator.addItem("🌍 Nisay: ChatGPT 5.6 Terra", "gpt-5.6-terra")
        self.combo_translator.addItem("💎 Nisay: Gemini 4 Hydrogen Translate (យឺត)", "gemini-4-hydrogen-translate")
        self.combo_translator.addItem("💠 Nisay: Gemini 4 Hydrogen Low (យឺត)", "gemini-4-hydrogen-low")
        self.combo_translator.addItem("✨ Google Gemini 1.5 Pro", "gemini-1.5-pro")
        self.combo_translator.addItem("⚡ Google Gemini 1.5 Flash", "gemini-1.5-flash")
        self.combo_translator.addItem("🌐 Deep Translator", "deep-translator")
        form.addWidget(_form_label("AI បកប្រែ:"), 3, 0)
        form.addWidget(self.combo_translator, 3, 1)

        self.combo_tts = QComboBox()
        self.combo_tts.addItem("🎭 Auto Multi-Voice (ប្រុស/ស្រី)", "auto_detect")
        self.combo_tts.addItem("👨 Piseth (ប្រុស - Male)", "km-KH-PisethNeural")
        self.combo_tts.addItem("👩 Sreymom (ស្រី - Female)", "km-KH-SreymomNeural")
        self.combo_tts.setToolTip("ជម្រើសសំឡេង៖ 'Auto Multi-Voice' នឹងប្ដូរសំឡេងតួអង្គប្រុស (Piseth) និងស្រី (Sreymom) ស្វ័យប្រវត្តិតាមសាច់រឿង!")
        form.addWidget(_form_label("សំឡេងអាន (TTS):"), 4, 0)
        form.addWidget(self.combo_tts, 4, 1)

        for cb in (self.combo_stt, self.combo_whisper, self.combo_translator, self.combo_tts):
            cb.setMinimumWidth(0)
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.update_api_key_status()

        # Connect preference change signals for Auto-Save
        self.mode_group.buttonToggled.connect(lambda _b, _c: self._emit_prefs_changed())
        self.combo_stt.currentIndexChanged.connect(lambda _i: self._emit_prefs_changed())
        self.combo_whisper.currentIndexChanged.connect(lambda _i: self._emit_prefs_changed())
        self.combo_translator.currentIndexChanged.connect(lambda _i: self._emit_prefs_changed())
        self.combo_tts.currentIndexChanged.connect(lambda _i: self._emit_prefs_changed())

    def _show_about(self):
        from PyQt6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle(f"អំពី {APP_NAME}")
        box.setStyleSheet(
            "QMessageBox { background-color: #140c10; }"
            "QLabel { color: #fbf4f5; background: transparent; font-size: 13px; }"
            "QPushButton { min-width: 80px; }"
        )
        if APP_ICON_PNG.exists():
            box.setIconPixmap(QPixmap(str(APP_ICON_PNG)).scaled(
                72, 72, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        box.setText(
            f"<h2 style='margin:0'>{APP_NAME}</h2>"
            f"<p style='color:#ff3b52; margin:2px 0 10px 0'><b>KHMER AI STUDIO</b> &nbsp;•&nbsp; v{APP_VERSION}</p>"
            "<p>កម្មវិធីបកប្រែ និងបញ្ចូលសំឡេងខ្មែរ ទៅក្នុងវីដេអូ ដោយ AI</p>"
            f"<p>👨‍💻 បង្កើតដោយ៖ <b>{APP_AUTHOR}</b> ({APP_AUTHOR_LATIN})</p>"
            f"<p style='color:#a8868c'>© {APP_AUTHOR_LATIN}. All rights reserved.</p>"
        )
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    def set_update_available(self, version: str):
        """Highlights the version badge when a newer release exists"""
        self.version_badge.setText(f"v{APP_VERSION}  ⬆ v{version}")
        self.version_badge.setToolTip(f"មានកំណែថ្មី v{version} — ចុចដើម្បី Update")
        self.version_badge.setStyleSheet(
            "color: #ffffff; background-color: #c8102e; border: 1px solid #ff6b7d; border-radius: 12px;"
            "padding: 3px 14px; font-family: 'Segoe UI'; font-size: 12px; font-weight: 800;"
        )

    def _emit_prefs_changed(self):
        if not self._restoring_prefs:
            self.preferences_changed.emit()

    def apply_saved_presets(self, presets: dict):
        """Restores TopBar selections from saved presets"""
        self._restoring_prefs = True
        try:
            is_recap = bool(presets.get("recap_mode", False))
            self.btn_recap.setChecked(is_recap)
            self.btn_batch.setChecked(not is_recap)

            for combo, key in [
                (self.combo_stt, "stt_engine"),
                (self.combo_whisper, "whisper_model"),
                (self.combo_translator, "translator_model"),
                (self.combo_tts, "tts_voice"),
            ]:
                val = presets.get(key)
                if val:
                    idx = combo.findData(val)
                    if idx >= 0:
                        combo.setCurrentIndex(idx)
            self.combo_whisper.setEnabled(self.combo_stt.currentData() == "whisper_local")
        finally:
            self._restoring_prefs = False


    def update_api_key_status(self):
        key = get_gemini_api_key()
        if key and key != "your_gemini_api_key_here":
            self.btn_api_key.setIcon(qta.icon("fa5s.key", color="#10b981"))
            self.btn_api_key.setToolTip("Gemini API Key: រួចរាល់ (Active)")
        else:
            self.btn_api_key.setIcon(qta.icon("fa5s.key", color="#f59e0b"))
            self.btn_api_key.setToolTip("Gemini API Key: មិនទាន់កំណត់ (Click to Add)")
