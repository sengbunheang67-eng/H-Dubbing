"""
Per-Video Log Viewer Dialog ("មើល Log") for H Dubbing Studio
Displays execution logs, current configuration tags, and copy button for a single video.
"""
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QApplication
)
import qtawesome as qta
from config.settings import get_app_icon


class VideoLogDialog(QDialog):
    def __init__(self, file_path: str, log_lines: list = None, meta_summary: str = "", parent=None):
        super().__init__(parent)
        self.file_name = Path(file_path).name if file_path else "Video"
        self.log_lines = log_lines or []
        self.meta_summary = meta_summary
        self.setWindowTitle(f"📄 Log ដំណើរការ៖ {self.file_name}")
        self.resize(660, 480)
        self.setMinimumSize(500, 380)
        self.setModal(True)
        icon = get_app_icon()
        if icon:
            self.setWindowIcon(icon)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        header = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(qta.icon("fa5s.file-alt", color="#818cf8").pixmap(22, 22))
        title_lbl = QLabel(f"📄 {self.file_name}")
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 800; color: #f8fafc;")
        header.addWidget(icon_lbl)
        header.addWidget(title_lbl)
        header.addStretch()
        layout.addLayout(header)

        if self.meta_summary:
            meta_lbl = QLabel(self.meta_summary)
            meta_lbl.setStyleSheet("font-size: 11px; color: #94a3b8; font-weight: 600;")
            layout.addWidget(meta_lbl)

        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setStyleSheet("""
            QTextEdit {
                background-color: #0c0e15;
                border: 1px solid #23283d;
                border-radius: 8px;
                color: #a5b4fc;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
                padding: 10px;
            }
        """)
        if self.log_lines:
            self.txt_log.setPlainText("\n".join(self.log_lines))
        else:
            self.txt_log.setPlainText(
                "⏳ វីដេអូនេះកំពុងរង់ចាំក្នុងជួរ (Pending) — មិនទាន់មាន Log ដំណើរការនៅឡើយទេ។\n"
                "សូមចុច 'ចាប់ផ្តើម Auto Dubbing' ដើម្បីតាមដានដំណើរការគ្រប់ជំហាននៅទីនេះ!"
            )
        layout.addWidget(self.txt_log)

        btn_row = QHBoxLayout()
        btn_copy = QPushButton("📋 ចម្លង Log (Copy)")
        btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.txt_log.toPlainText()))

        btn_close = QPushButton("បិទ (Close)")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.clicked.connect(self.accept)

        btn_row.addWidget(btn_copy)
        btn_row.addStretch()
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)
