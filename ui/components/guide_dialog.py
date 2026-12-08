"""
User Guide Dialog ("របៀបប្រើប្រាស់") for H Dubbing Studio
Displays clear step-by-step instructions in Khmer for new and power users.
"""
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QWidget, QFrame
)
from PyQt6.QtCore import Qt
import qtawesome as qta
from config.settings import get_app_icon


class GuideDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("📖 របៀបប្រើប្រាស់ H Dubbing Studio")
        self.resize(620, 620)
        self.setMinimumSize(520, 500)
        self.setModal(True)
        icon = get_app_icon()
        if icon:
            self.setWindowIcon(icon)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Header
        header = QHBoxLayout()
        h_icon = QLabel()
        h_icon.setPixmap(qta.icon("fa5s.book-open", color="#38bdf8").pixmap(24, 24))
        h_title = QLabel("📖 មគ្គុទ្ទេសក៍ណែនាំការប្រើប្រាស់ (User Guide)")
        h_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #f8fafc;")
        header.addWidget(h_icon)
        header.addWidget(h_title)
        header.addStretch()
        layout.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(0, 0, 6, 0)
        c_layout.setSpacing(10)

        sections = [
            (
                "១. បញ្ចូលវីដេអូ ឬ Folder រឿង (Media Bin)",
                "#818cf8",
                "• អូសទម្លាក់ឯកសារវីដេអូ (MP4, MKV, MOV...) ឬអូស Folder រឿងច្រើនភាគចូលផ្ទាំង Media Bin ខាងឆ្វេង។\n"
                "• ឬចុចប៊ូតុង + File / + Folder ដើម្បីបន្ថែមវីដេអូច្រើនភាគព្រមគ្នា។"
            ),
            (
                "២. ជ្រើសរើសម៉ូឌែល AI & សំឡេងខ្មែរ (Top Bar)",
                "#38bdf8",
                "• STT: ជ្រើសរើស Local Whisper (0 Token - ឥតគិតថ្លៃ) ដើម្បីទុក Token សម្រាប់តែការបកប្រែ។\n"
                "• Translate: ជ្រើស Nisay ChatGPT 5.6 Luna (ណែនាំ) ឬ Claude Haiku 5.5។\n"
                "• Voice: ជ្រើស Auto Multi-Voice ដើម្បីឱ្យ AI ប្ដូរសំឡេងតួអង្គ ប្រុស (Piseth) / ស្រី (Sreymom) ស្វ័យប្រវត្តិ។"
            ),
            (
                "៣. ប្រើ 1-Click Presets & មុខងារ Inline Grid",
                "#f59e0b",
                "• ចុចប៊ូតុង TikTok (9:16), YouTube (16:9), ឬ Original ដើម្បីកំណត់ទម្រង់ភ្លាមៗ។\n"
                "• ចុចលើប្រអប់ Frame, Voice, Demucs, Subtitle, Blur Mask, Text Logo, Multi Logo, Effect, ឬ Output ដើម្បីបើកផ្ទាំងកែសម្រួលភ្លាមៗនៅខាងក្រោម Grid ។\n"
                "• បិទ Demucs (Off) បើវីដេអូគ្មានភ្លេង ឬចង់បានល្បឿនលឿនជាងមុន ៥-១០ ដង!\n"
                "• គ្រប់ការកំណត់ត្រូវបានរក្សាទុកស្វ័យប្រវត្តិ (✓ បានចងចាំស្រាប់)។"
            ),
            (
                "៤. ដំណើរការលឿនបំផុតជាមួយ Split Pipeline (AI & Render)",
                "#10b981",
                "• បើក '⚡ បំបែក AI & Render (Pipeline)' ដើម្បីឱ្យ AI & TTS រត់ច្រើនភាគព្រមគ្នា (3-20 ភាគ) ខណៈ Render & Demucs រត់ម្ដងត្រឹម ១ វីដេអូ ការពារកុំឱ្យគាំង PC ។"
            ),
            (
                "៥. រួមបញ្ចូលគ្រប់ភាគ & បង្កើត AI Thumbnail",
                "#ec4899",
                "• បើក 'តគ្រប់ភាគចូលគ្នាជា ១ វីដេអូពេញ' បើចង់ឱ្យកម្មវិធីតភាគទាំងអស់ចេញជា Full_Movie_Merged.mp4 ពេលចប់។\n"
                "• លទ្ធផលនឹងបែងចែក Folder ស្អាតក្នុង 'H_Dubbed/' នៅជាប់រឿងដើម៖ Videos/ (វីដេអូ MP4), Subtitles/ (ឯកសារ .srt), និង Thumbnails/ (រូបភាព 16:9 & 9:16)។"
            ),
        ]

        for title, color, body in sections:
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background-color: #161926; border: 1px solid #262c42; border-radius: 8px; padding: 8px; }"
            )
            cl = QVBoxLayout(card)
            cl.setSpacing(4)
            t_lbl = QLabel(title)
            t_lbl.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {color}; border: none;")
            b_lbl = QLabel(body)
            b_lbl.setWordWrap(True)
            b_lbl.setStyleSheet("font-size: 12px; color: #cbd5e1; line-height: 1.4; border: none;")
            cl.addWidget(t_lbl)
            cl.addWidget(b_lbl)
            c_layout.addWidget(card)

        c_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)

        btn_row = QHBoxLayout()
        from config.version import APP_AUTHOR, APP_AUTHOR_LATIN
        credit = QLabel(f"👨‍💻 បង្កើតដោយ <b>{APP_AUTHOR}</b> ({APP_AUTHOR_LATIN})")
        credit.setStyleSheet("color: #94a3b8; font-size: 12px; border: none;")
        btn_row.addWidget(credit)
        btn_row.addStretch()
        btn_ok = QPushButton("  យល់ព្រម (Got It)")
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.setIcon(qta.icon("fa5s.check", color="#ffffff"))
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)
