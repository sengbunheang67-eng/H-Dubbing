"""
Post-Processing & Preset Settings Dialog
Configures FFmpeg post-processing options:
- Preset Aspect Ratio (9:16 TikTok with Blurred BG, 9:16 Crop, 16:9, 1:1)
- Blur Mask to hide old subtitles or logos
- Watermark Text / Channel Branding
- Burn Khmer Subtitles directly into video
"""
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
    QPushButton, QComboBox, QCheckBox, QLineEdit, 
    QSlider, QFrame, QGroupBox, QFileDialog
)
from PyQt6.QtCore import Qt, pyqtSignal
import qtawesome as qta
from config.settings import (
    get_app_icon, WATERMARK_STYLES, WATERMARK_COLORS, get_available_watermark_fonts
)

class PostProcessingDialog(QDialog):
    settings_saved = pyqtSignal(dict)

    def __init__(self, current_settings: dict = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ការកំណត់កាត់តបន្ថែម និង Preset (Post-Processing & Presets)")
        self.resize(540, 580)
        self.setMinimumSize(480, 520)
        self.setModal(True)
        self.settings = current_settings or {}

        app_icon = get_app_icon()
        if app_icon:
            self.setWindowIcon(app_icon)

        self.init_ui()
        self.load_settings()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Header Title
        header_layout = QHBoxLayout()
        header_icon = QLabel()
        header_icon.setPixmap(qta.icon("fa5s.magic", color="#818cf8").pixmap(24, 24))

        title = QLabel("ការកំណត់កាត់តបន្ថែម (Post-Processing Presets)")
        title.setStyleSheet("font-size: 16px; font-weight: 800; color: #ffffff;")

        header_layout.addWidget(header_icon)
        header_layout.addWidget(title)
        header_layout.addStretch()
        layout.addLayout(header_layout)

        # -------------------------------------------------------------
        # 1. Preset Aspect Ratio (TikTok 9:16, YouTube 16:9, 1:1)
        # -------------------------------------------------------------
        ratio_group = QGroupBox("១. ទម្រង់សមាមាត្រវីដេអូ (Aspect Ratio Preset)")
        ratio_group.setStyleSheet("QGroupBox { font-weight: 700; color: #38bdf8; border: 1px solid #232738; border-radius: 8px; margin-top: 8px; padding-top: 14px; }")
        ratio_layout = QVBoxLayout(ratio_group)
        ratio_layout.setSpacing(8)

        self.combo_aspect = QComboBox()
        self.combo_aspect.addItem("Original (រក្សាទំហំដើម)", "Original")
        self.combo_aspect.addItem("📱 9:16 TikTok / Reels / Shorts (Blurred Background)", "9:16_blur_bg")
        self.combo_aspect.addItem("✂️ 9:16 TikTok Center Crop", "9:16_crop")
        self.combo_aspect.addItem("📺 16:9 YouTube Landscape", "16:9")
        self.combo_aspect.addItem("⏹️ 1:1 Square (Instagram / Facebook)", "1:1")
        ratio_layout.addWidget(self.combo_aspect)

        ratio_hint = QLabel("💡 ផ្ដល់អនុសាសន៍៖ 9:16 Blurred Background បង្កើតស៊ុម TikTok ស្អាតដោយមិនបាត់បង់ទិដ្ឋភាពដើម")
        ratio_hint.setObjectName("MutedText")
        ratio_layout.addWidget(ratio_hint)
        layout.addWidget(ratio_group)

        # -------------------------------------------------------------
        # 2. Blur Mask (Hide old subtitles / watermark)
        # -------------------------------------------------------------
        blur_group = QGroupBox("២. បិទបាំងអក្សរ ឬ Logo ចាស់ (Blur Mask)")
        blur_group.setStyleSheet("QGroupBox { font-weight: 700; color: #f59e0b; border: 1px solid #232738; border-radius: 8px; margin-top: 8px; padding-top: 14px; }")
        blur_layout = QVBoxLayout(blur_group)
        blur_layout.setSpacing(8)

        self.check_blur_mask = QCheckBox("បើកដំណើរការ Blur Mask បាំង Subtitle ចាស់")
        self.check_blur_mask.setChecked(False)
        blur_layout.addWidget(self.check_blur_mask)

        blur_sub_row = QHBoxLayout()
        blur_sub_row.addWidget(QLabel("ទីតាំង Blur៖ ផ្នែកខាងក្រោម (Bottom 18% Subtitle Area)"))
        blur_layout.addLayout(blur_sub_row)
        layout.addWidget(blur_group)

        # -------------------------------------------------------------
        # 3. Watermark Logo / Text Branding
        # -------------------------------------------------------------
        watermark_group = QGroupBox("៣. ដាក់ Watermark / ឈ្មោះ Channel (Text Logo)")
        watermark_group.setStyleSheet("QGroupBox { font-weight: 700; color: #10b981; border: 1px solid #232738; border-radius: 8px; margin-top: 8px; padding-top: 14px; }")
        watermark_layout = QVBoxLayout(watermark_group)
        watermark_layout.setSpacing(8)

        self.check_watermark = QCheckBox("ដាក់ Watermark លើវីដេអូ")
        self.check_watermark.setChecked(False)
        watermark_layout.addWidget(self.check_watermark)

        wm_input_row = QHBoxLayout()
        wm_input_row.addWidget(QLabel("អត្ថបទ Watermark:"))
        self.txt_watermark = QLineEdit("@HDubbing")
        wm_input_row.addWidget(self.txt_watermark)
        watermark_layout.addLayout(wm_input_row)

        wm_pos_row = QHBoxLayout()
        wm_pos_row.addWidget(QLabel("ទីតាំង:"))
        self.combo_wm_pos = QComboBox()
        self.combo_wm_pos.addItem("ខាងលើស្ដាំ (Top-Right)", "top_right")
        self.combo_wm_pos.addItem("ខាងលើឆ្វេង (Top-Left)", "top_left")
        self.combo_wm_pos.addItem("ខាងក្រោមស្ដាំ (Bottom-Right)", "bottom_right")
        self.combo_wm_pos.addItem("ខាងក្រោមឆ្វេង (Bottom-Left)", "bottom_left")
        self.combo_wm_pos.addItem("កណ្ដាលខាងលើ (Center-Top)", "center_top")
        self.combo_wm_pos.addItem("✨ ចលនារសាត់ (Moving)", "moving")
        self.combo_wm_pos.addItem("✋ Custom (ទាញលើ Preview)", "custom")
        wm_pos_row.addWidget(self.combo_wm_pos)
        watermark_layout.addLayout(wm_pos_row)

        wm_font_row = QHBoxLayout()
        wm_font_row.addWidget(QLabel("Font អក្សរ:"))
        self.combo_wm_font = QComboBox()
        for f_label, f_path in get_available_watermark_fonts():
            self.combo_wm_font.addItem(f_label, f_path)
        btn_wm_font = QPushButton("📂 .ttf")
        btn_wm_font.setFixedWidth(56)
        btn_wm_font.clicked.connect(self.browse_wm_font)
        wm_font_row.addWidget(self.combo_wm_font, stretch=1)
        wm_font_row.addWidget(btn_wm_font)
        watermark_layout.addLayout(wm_font_row)

        wm_style_row = QHBoxLayout()
        wm_style_row.addWidget(QLabel("ស្ទាយ & ពណ៌:"))
        self.combo_wm_style = QComboBox()
        for s_key, s_label in WATERMARK_STYLES.items():
            self.combo_wm_style.addItem(s_label, s_key)
        self.combo_wm_color = QComboBox()
        for c_label, c_val in WATERMARK_COLORS:
            self.combo_wm_color.addItem(c_label, c_val)
        wm_style_row.addWidget(self.combo_wm_style, stretch=3)
        wm_style_row.addWidget(self.combo_wm_color, stretch=2)
        watermark_layout.addLayout(wm_style_row)

        wm_size_row = QHBoxLayout()
        wm_size_row.addWidget(QLabel("ទំហំអក្សរ (Size):"))
        self.lbl_wm_size = QLabel("24px")
        self.slider_wm_size = QSlider(Qt.Orientation.Horizontal)
        self.slider_wm_size.setRange(10, 220)
        self.slider_wm_size.setValue(24)
        self.slider_wm_size.valueChanged.connect(lambda v: self.lbl_wm_size.setText(f"{v}px"))
        wm_size_row.addWidget(self.slider_wm_size, stretch=1)
        wm_size_row.addWidget(self.lbl_wm_size)
        watermark_layout.addLayout(wm_size_row)

        layout.addWidget(watermark_group)

        # -------------------------------------------------------------
        # 4. Burn Khmer Subtitles
        # -------------------------------------------------------------
        sub_group = QGroupBox("៤. បោះពុម្ព Subtitle ខ្មែរ (Burn Subtitles)")
        sub_group.setStyleSheet("QGroupBox { font-weight: 700; color: #ec4899; border: 1px solid #232738; border-radius: 8px; margin-top: 8px; padding-top: 14px; }")
        sub_layout = QVBoxLayout(sub_group)
        sub_layout.setSpacing(8)

        self.check_burn_sub = QCheckBox("បោះពុម្ព Subtitle ខ្មែរចូលក្នុងវីដេអូ (Burn In Subtitles)")
        self.check_burn_sub.setChecked(True)
        sub_layout.addWidget(self.check_burn_sub)

        sub_color_row = QHBoxLayout()
        sub_color_row.addWidget(QLabel("ពណ៌អក្សរ Subtitle:"))
        self.combo_sub_color = QComboBox()
        self.combo_sub_color.addItem("ស ជាមួយស៊ុមខ្មៅ (White / Black Border)", "&H00FFFFFF")
        self.combo_sub_color.addItem("លឿង ជាមួយស៊ុមខ្មៅ (Yellow / Black Border)", "&H0000FFFF")
        self.combo_sub_color.addItem("ផ្ទៃមេឃ (Cyan / Dark Outline)", "&H00FFFF00")
        sub_color_row.addWidget(self.combo_sub_color)
        sub_layout.addLayout(sub_color_row)

        layout.addWidget(sub_group)

        # -------------------------------------------------------------
        # 5. Audio Mixing: BGM Volume % & Vocal Boost
        # -------------------------------------------------------------
        audio_group = QGroupBox("៥. កម្រិតភ្លេង BGM និងសំឡេងនិយាយ (Audio Mixer)")
        audio_group.setStyleSheet("QGroupBox { font-weight: 700; color: #06b6d4; border: 1px solid #232738; border-radius: 8px; margin-top: 8px; padding-top: 14px; }")
        audio_layout = QVBoxLayout(audio_group)
        audio_layout.setSpacing(8)

        # BGM Volume Slider
        bgm_row = QHBoxLayout()
        bgm_label = QLabel("កម្រិតសំឡេងភ្លេង BGM (0% = បិទភ្លេង, 30% = ស្តង់ដារ, 100% = ស្មើដើម):")
        self.lbl_bgm_val = QLabel("🎵 30%")
        self.lbl_bgm_val.setStyleSheet("color: #38bdf8; font-weight: 700;")
        bgm_row.addWidget(bgm_label)
        bgm_row.addStretch()
        bgm_row.addWidget(self.lbl_bgm_val)
        audio_layout.addLayout(bgm_row)

        self.slider_bgm = QSlider(Qt.Orientation.Horizontal)
        self.slider_bgm.setRange(0, 150)
        self.slider_bgm.setValue(30)
        self.slider_bgm.setSingleStep(5)
        self.slider_bgm.valueChanged.connect(self.on_bgm_changed)
        audio_layout.addWidget(self.slider_bgm)

        # Vocal Boost Slider
        vocal_row = QHBoxLayout()
        vocal_label = QLabel("កម្រិតសំឡេង AI និយាយ (Vocal Boost):")
        self.lbl_vocal_val = QLabel("🗣️ 150%")
        self.lbl_vocal_val.setStyleSheet("color: #a855f7; font-weight: 700;")
        vocal_row.addWidget(vocal_label)
        vocal_row.addStretch()
        vocal_row.addWidget(self.lbl_vocal_val)
        audio_layout.addLayout(vocal_row)

        self.slider_vocal = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal.setRange(50, 200)
        self.slider_vocal.setValue(150)
        self.slider_vocal.setSingleStep(5)
        self.slider_vocal.valueChanged.connect(self.on_vocal_changed)
        audio_layout.addWidget(self.slider_vocal)

        # Echo Slider
        echo_row = QHBoxLayout()
        echo_label = QLabel("កម្រិត Echo សំឡេង AI (Studio Reverb 0% - 50%):")
        self.lbl_echo_val = QLabel("🎙️ Echo 15%")
        self.lbl_echo_val.setStyleSheet("color: #38bdf8; font-weight: 700;")
        echo_row.addWidget(echo_label)
        echo_row.addStretch()
        echo_row.addWidget(self.lbl_echo_val)
        audio_layout.addLayout(echo_row)

        self.slider_echo = QSlider(Qt.Orientation.Horizontal)
        self.slider_echo.setRange(0, 50)
        self.slider_echo.setValue(15)
        self.slider_echo.setSingleStep(5)
        self.slider_echo.valueChanged.connect(self.on_echo_changed)
        audio_layout.addWidget(self.slider_echo)

        layout.addWidget(audio_group)

        # -------------------------------------------------------------
        # 6. AI Thumbnail Generator (16:9 YouTube & 9:16 TikTok)
        # -------------------------------------------------------------
        thumb_group = QGroupBox("៦. បង្កើតរូបភាព Cover / Thumbnail ស្វ័យប្រវត្តិ (AI Thumbnail)")
        thumb_group.setStyleSheet("QGroupBox { font-weight: 700; color: #f43f5e; border: 1px solid #232738; border-radius: 8px; margin-top: 8px; padding-top: 14px; }")
        thumb_layout = QVBoxLayout(thumb_group)
        thumb_layout.setSpacing(8)

        self.check_gen_thumbnail = QCheckBox("បង្កើត Thumbnail 16:9 (YouTube) & 9:16 (TikTok) ស្វ័យប្រវត្តិ")
        self.check_gen_thumbnail.setChecked(True)
        thumb_layout.addWidget(self.check_gen_thumbnail)

        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("ចំណងជើងលើ Thumbnail:"))
        self.txt_thumb_title = QLineEdit()
        self.txt_thumb_title.setPlaceholderText("ស្វ័យប្រវត្តិតាម Nisay AI Recap ឬឈ្មោះរឿង (Auto Title)")
        title_row.addWidget(self.txt_thumb_title)
        thumb_layout.addLayout(title_row)

        tag_row = QHBoxLayout()
        tag_row.addWidget(QLabel("ស្លាកលើរូប (Ribbon Tag):"))
        self.combo_thumb_tag = QComboBox()
        self.combo_thumb_tag.addItem("🔥 រឿងពេញ HD", "🔥 រឿងពេញ HD")
        self.combo_thumb_tag.addItem("🎬 សម្រាយរឿង", "🎬 សម្រាយរឿង")
        self.combo_thumb_tag.addItem("🌟 ភាគពិសេស (Special Episode)", "🌟 ភាគពិសេស")
        self.combo_thumb_tag.addItem("📱 TIKTOK RECAP", "📱 TIKTOK RECAP")
        tag_row.addWidget(self.combo_thumb_tag)
        thumb_layout.addLayout(tag_row)

        layout.addWidget(thumb_group)

        layout.addStretch()

        # Action Buttons
        btn_layout = QHBoxLayout()
        self.btn_save = QPushButton("  រក្សាទុកការកំណត់ (Save Preset)")
        self.btn_save.setObjectName("PrimaryBtn")
        self.btn_save.setIcon(qta.icon("fa5s.check", color="#ffffff"))
        self.btn_save.clicked.connect(self.save_and_close)

        self.btn_cancel = QPushButton("បោះបង់")
        self.btn_cancel.clicked.connect(self.reject)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

    def on_bgm_changed(self, val: int):
        if val == 0:
            self.lbl_bgm_val.setText("🔇 0% (បិទភ្លេង)")
            self.lbl_bgm_val.setStyleSheet("color: #ef4444; font-weight: 700;")
        elif val > 100:
            self.lbl_bgm_val.setText(f"🔥 {val}% (Boost)")
            self.lbl_bgm_val.setStyleSheet("color: #f59e0b; font-weight: 700;")
        else:
            self.lbl_bgm_val.setText(f"🎵 {val}%")
            self.lbl_bgm_val.setStyleSheet("color: #38bdf8; font-weight: 700;")

    def on_vocal_changed(self, val: int):
        self.lbl_vocal_val.setText(f"🗣️ {val}%")

    def browse_wm_font(self):
        fpath, _ = QFileDialog.getOpenFileName(
            self, "ជ្រើសរើស Font (.ttf / .otf)", "C:/Windows/Fonts", "Fonts (*.ttf *.otf)"
        )
        if fpath:
            if self.combo_wm_font.findData(fpath) < 0:
                self.combo_wm_font.addItem(f"Custom: {Path(fpath).stem}", fpath)
            self.combo_wm_font.setCurrentIndex(self.combo_wm_font.findData(fpath))

    def on_echo_changed(self, val: int):
        self.lbl_echo_val.setText("🎙️ Off (0%)" if val == 0 else f"🎙️ Echo {val}%")

    def load_settings(self):
        aspect = self.settings.get("aspect_ratio", "Original")
        idx = self.combo_aspect.findData(aspect)
        if idx != -1:
            self.combo_aspect.setCurrentIndex(idx)

        self.check_blur_mask.setChecked(self.settings.get("blur_mask", False))
        
        wm_text = self.settings.get("watermark_text", "")
        self.check_watermark.setChecked(bool(wm_text))
        if wm_text:
            self.txt_watermark.setText(wm_text)

        wm_pos = self.settings.get("watermark_pos", "top_right")
        idx_pos = self.combo_wm_pos.findData(wm_pos)
        if idx_pos != -1:
            self.combo_wm_pos.setCurrentIndex(idx_pos)

        wm_font = str(self.settings.get("watermark_font", "") or "")
        if wm_font and self.combo_wm_font.findData(wm_font) < 0:
            self.combo_wm_font.addItem(f"Custom: {Path(wm_font).stem}", wm_font)
        idx_f = self.combo_wm_font.findData(wm_font)
        if idx_f >= 0:
            self.combo_wm_font.setCurrentIndex(idx_f)

        idx_ws = self.combo_wm_style.findData(self.settings.get("watermark_style", "glass_box"))
        if idx_ws >= 0:
            self.combo_wm_style.setCurrentIndex(idx_ws)

        idx_wc = self.combo_wm_color.findData(self.settings.get("watermark_color", "white"))
        if idx_wc >= 0:
            self.combo_wm_color.setCurrentIndex(idx_wc)

        wm_sz = max(10, min(220, int(self.settings.get("watermark_size", 24))))
        self.slider_wm_size.setValue(wm_sz)
        self.lbl_wm_size.setText(f"{wm_sz}px")

        self.check_burn_sub.setChecked(self.settings.get("burn_subtitles", True))
        sub_color = self.settings.get("subtitle_color", "&H00FFFFFF")
        idx_c = self.combo_sub_color.findData(sub_color)
        if idx_c != -1:
            self.combo_sub_color.setCurrentIndex(idx_c)

        bgm_val = int(float(self.settings.get("bgm_volume", 0.30)) * 100)
        self.slider_bgm.setValue(bgm_val)
        self.on_bgm_changed(bgm_val)

        vocal_val = int(float(self.settings.get("vocal_volume", 1.50)) * 100)
        self.slider_vocal.setValue(vocal_val)
        self.on_vocal_changed(vocal_val)

        echo_val = int(float(self.settings.get("echo_level", 0.15)) * 100)
        self.slider_echo.setValue(echo_val)
        self.on_echo_changed(echo_val)

        # AI Thumbnail settings
        self.check_gen_thumbnail.setChecked(self.settings.get("generate_thumbnail", True))
        self.txt_thumb_title.setText(self.settings.get("thumbnail_title", ""))
        tag = self.settings.get("thumbnail_tag", "🔥 រឿងពេញ HD")
        idx_tag = self.combo_thumb_tag.findData(tag)
        if idx_tag != -1:
            self.combo_thumb_tag.setCurrentIndex(idx_tag)

    def save_and_close(self):
        saved_data = dict(self.settings)
        aspect = self.combo_aspect.currentData()
        blur_mask = self.check_blur_mask.isChecked()
        saved_data.update({
            "aspect_ratio": aspect,
            "blur_mask": blur_mask,
            "blur_height": self.settings.get("blur_height", 0.18),
            "watermark_text": self.txt_watermark.text().strip() if self.check_watermark.isChecked() else "",
            "watermark_pos": self.combo_wm_pos.currentData(),
            "watermark_font": self.combo_wm_font.currentData() or "",
            "watermark_style": self.combo_wm_style.currentData() or "glass_box",
            "watermark_color": self.combo_wm_color.currentData() or "white",
            "watermark_size": self.slider_wm_size.value(),
            "burn_subtitles": self.check_burn_sub.isChecked(),
            "subtitle_color": self.combo_sub_color.currentData(),
            "bgm_volume": self.slider_bgm.value() / 100.0,
            "vocal_volume": self.slider_vocal.value() / 100.0,
            "echo_level": self.slider_echo.value() / 100.0,
            "generate_thumbnail": self.check_gen_thumbnail.isChecked(),
            "thumbnail_title": self.txt_thumb_title.text().strip(),
            "thumbnail_tag": self.combo_thumb_tag.currentData() or "🔥 រឿងពេញ HD"
        })
        if aspect == "9:16_blur_bg" and blur_mask:
            saved_data["preset_profile"] = "TikTok"
        elif aspect == "16:9" and not blur_mask:
            saved_data["preset_profile"] = "YouTube"
        elif aspect == "Original" and not blur_mask:
            saved_data["preset_profile"] = "Original"
        else:
            saved_data["preset_profile"] = "Custom"

        self.settings = saved_data
        self.settings_saved.emit(saved_data)
        self.accept()
