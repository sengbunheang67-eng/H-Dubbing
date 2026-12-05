"""
API Key & Gateway Configuration Dialog for H Dubbing
Supports:
- Nisay Store AI Gateway (https://api.nisay.store/v1)
- Google Gemini API Key
- Direct connection test and models verification
"""
import json
import urllib.request
import urllib.error
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
    QPushButton, QLineEdit, QFrame, QMessageBox, 
    QApplication, QGroupBox
)
from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
import qtawesome as qta
from config.settings import (
    get_nisay_api_key, get_nisay_api_base, 
    get_gemini_api_key, save_api_credentials, get_app_icon
)

class ApiKeyDialog(QDialog):
    key_saved = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("កំណត់ API Key & AI Gateway")
        self.resize(560, 480)
        self.setMinimumSize(500, 420)
        self.setModal(True)

        app_icon = get_app_icon()
        if app_icon:
            self.setWindowIcon(app_icon)

        self.init_ui()
        self.load_existing_keys()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)

        # Header Title
        header_layout = QHBoxLayout()
        header_icon = QLabel()
        header_icon.setPixmap(qta.icon("fa5s.key", color="#f59e0b").pixmap(24, 24))

        title = QLabel("កំណត់ប្រព័ន្ធ AI Translation & Gateway")
        title.setStyleSheet("font-size: 17px; font-weight: 800; color: #ffffff;")

        header_layout.addWidget(header_icon)
        header_layout.addWidget(title)
        header_layout.addStretch()
        layout.addLayout(header_layout)

        # -------------------------------------------------------------
        # 1. Nisay Store AI Gateway (Recommended)
        # -------------------------------------------------------------
        nisay_group = QGroupBox("១. Nisay Store Gateway (ផ្ដល់អនុសាសន៍សម្រាប់ភាសាខ្មែរ)")
        nisay_group.setStyleSheet("QGroupBox { font-weight: 700; color: #818cf8; border: 1px solid #282d44; border-radius: 8px; margin-top: 6px; padding-top: 14px; }")
        nisay_layout = QVBoxLayout(nisay_group)
        nisay_layout.setSpacing(8)

        # Base URL input
        url_row = QHBoxLayout()
        url_row.addWidget(QLabel("API Base URL:"))
        self.txt_nisay_base = QLineEdit()
        self.txt_nisay_base.setPlaceholderText("https://api.nisay.store/v1")
        url_row.addWidget(self.txt_nisay_base)
        nisay_layout.addLayout(url_row)

        # Key input with Show/Hide and Paste
        key_label = QLabel("Nisay API Key:")
        key_label.setStyleSheet("color: #cbd5e1; font-weight: 600; font-size: 12px;")
        nisay_layout.addWidget(key_label)

        key_row = QHBoxLayout()
        self.txt_nisay_key = QLineEdit()
        self.txt_nisay_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_nisay_key.setPlaceholderText("nisay-int-shop-...")
        self.txt_nisay_key.setStyleSheet("padding: 7px 10px; font-family: monospace;")

        self.btn_toggle_nisay = QPushButton()
        self.btn_toggle_nisay.setIcon(qta.icon("fa5s.eye", color="#94a3b8"))
        self.btn_toggle_nisay.setFixedWidth(36)
        self.btn_toggle_nisay.clicked.connect(lambda: self.toggle_echo(self.txt_nisay_key, self.btn_toggle_nisay))

        self.btn_paste_nisay = QPushButton()
        self.btn_paste_nisay.setIcon(qta.icon("fa5s.paste", color="#94a3b8"))
        self.btn_paste_nisay.setFixedWidth(36)
        self.btn_paste_nisay.clicked.connect(lambda: self.paste_to(self.txt_nisay_key))

        key_row.addWidget(self.txt_nisay_key)
        key_row.addWidget(self.btn_toggle_nisay)
        key_row.addWidget(self.btn_paste_nisay)
        nisay_layout.addLayout(key_row)

        layout.addWidget(nisay_group)

        # -------------------------------------------------------------
        # 2. Google Gemini Direct Key (Optional)
        # -------------------------------------------------------------
        gemini_group = QGroupBox("២. Google Gemini Direct Key (ជម្រើសបន្ថែម)")
        gemini_group.setStyleSheet("QGroupBox { font-weight: 700; color: #38bdf8; border: 1px solid #232738; border-radius: 8px; margin-top: 6px; padding-top: 14px; }")
        gemini_layout = QVBoxLayout(gemini_group)
        gemini_layout.setSpacing(8)

        gkey_row = QHBoxLayout()
        self.txt_gemini_key = QLineEdit()
        self.txt_gemini_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_gemini_key.setPlaceholderText("AIzaSy... (ទុកទទេបើប្រើ Nisay API)")

        self.btn_toggle_gemini = QPushButton()
        self.btn_toggle_gemini.setIcon(qta.icon("fa5s.eye", color="#94a3b8"))
        self.btn_toggle_gemini.setFixedWidth(36)
        self.btn_toggle_gemini.clicked.connect(lambda: self.toggle_echo(self.txt_gemini_key, self.btn_toggle_gemini))

        gkey_row.addWidget(self.txt_gemini_key)
        gkey_row.addWidget(self.btn_toggle_gemini)
        gemini_layout.addLayout(gkey_row)

        layout.addWidget(gemini_group)

        # Status text
        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("font-size: 11px; font-weight: 600;")
        layout.addWidget(self.lbl_status)

        layout.addStretch()

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self.btn_test = QPushButton("  សាកល្បង Nisay API (Test)")
        self.btn_test.setIcon(qta.icon("fa5s.vial", color="#cbd5e1"))
        self.btn_test.clicked.connect(self.test_nisay_connection)

        self.btn_save = QPushButton("  រក្សាទុក (Save)")
        self.btn_save.setObjectName("PrimaryBtn")
        self.btn_save.setIcon(qta.icon("fa5s.check", color="#ffffff"))
        self.btn_save.clicked.connect(self.save_keys)

        self.btn_cancel = QPushButton("បិទ")
        self.btn_cancel.clicked.connect(self.reject)

        btn_layout.addWidget(self.btn_test)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

    def load_existing_keys(self):
        self.txt_nisay_base.setText(get_nisay_api_base())
        self.txt_nisay_key.setText(get_nisay_api_key())
        
        gemini = get_gemini_api_key()
        if gemini and not gemini.startswith("nisay-"):
            self.txt_gemini_key.setText(gemini)

        if get_nisay_api_key():
            self.lbl_status.setText("● Nisay API Key ត្រូវបានភ្ជាប់រួចរាល់")
            self.lbl_status.setStyleSheet("color: #10b981; font-size: 11px; font-weight: 600;")
        else:
            self.lbl_status.setText("● មិនទាន់មាន API Key នៅឡើយទេ")
            self.lbl_status.setStyleSheet("color: #f59e0b; font-size: 11px; font-weight: 600;")

    def toggle_echo(self, line_edit: QLineEdit, btn: QPushButton):
        if line_edit.echoMode() == QLineEdit.EchoMode.Password:
            line_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            btn.setIcon(qta.icon("fa5s.eye-slash", color="#818cf8"))
        else:
            line_edit.setEchoMode(QLineEdit.EchoMode.Password)
            btn.setIcon(qta.icon("fa5s.eye", color="#94a3b8"))

    def paste_to(self, line_edit: QLineEdit):
        clipboard = QApplication.clipboard()
        text = clipboard.text().strip()
        if text:
            line_edit.setText(text)

    def test_nisay_connection(self):
        base_url = self.txt_nisay_base.text().strip() or "https://api.nisay.store/v1"
        key = self.txt_nisay_key.text().strip()

        if not key:
            self.lbl_status.setText("❌ សូមបញ្ចូល Nisay API Key ជាមុនសិន!")
            self.lbl_status.setStyleSheet("color: #ef4444; font-size: 11px; font-weight: 600;")
            return

        self.lbl_status.setText("⏳ កំពុងតភ្ជាប់ទៅកាន់ Nisay Store API...")
        self.lbl_status.setStyleSheet("color: #818cf8; font-size: 11px; font-weight: 600;")
        QApplication.processEvents()

        url = f"{base_url.rstrip('/')}/models"
        headers = {
            "Authorization": f"Bearer {key}",
            "User-Agent": "H-Dubbing/1.0"
        }

        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=12) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    models = [m.get("id") for m in data.get("data", [])]
                    models_summary = ", ".join(models[:3])
                    self.lbl_status.setText(f"✅ ជោគជ័យ! Nisay API ដំណើរការល្អ (Models: {models_summary})")
                    self.lbl_status.setStyleSheet("color: #10b981; font-size: 11px; font-weight: 700;")
                else:
                    self.lbl_status.setText(f"⚠️ ឆ្លើយតប Code: {resp.status}")
                    self.lbl_status.setStyleSheet("color: #f59e0b; font-size: 11px; font-weight: 600;")
        except urllib.error.HTTPError as e:
            self.lbl_status.setText(f"❌ កំហុស API Key (HTTP {e.code}): គ្មានសិទ្ធិ ឬ Key ខុស!")
            self.lbl_status.setStyleSheet("color: #ef4444; font-size: 11px; font-weight: 600;")
        except Exception as e:
            self.lbl_status.setText(f"⚠️ មិនអាចតភ្ជាប់ ({e.__class__.__name__})")
            self.lbl_status.setStyleSheet("color: #f59e0b; font-size: 11px; font-weight: 600;")

    def save_keys(self):
        nisay_base = self.txt_nisay_base.text().strip() or "https://api.nisay.store/v1"
        nisay_key = self.txt_nisay_key.text().strip()
        gemini_key = self.txt_gemini_key.text().strip() or nisay_key

        if not nisay_key and not gemini_key:
            QMessageBox.warning(self, "H Dubbing", "សូមបញ្ចូល API Key យ៉ាងហោចណាស់មួយ!")
            return

        save_api_credentials(
            nisay_key=nisay_key,
            nisay_base=nisay_base,
            gemini_key=gemini_key
        )
        self.key_saved.emit(nisay_key)
        QMessageBox.information(self, "H Dubbing", "✅ បានរក្សាទុកការកំណត់ API Key ជោគជ័យ!")
        self.accept()
