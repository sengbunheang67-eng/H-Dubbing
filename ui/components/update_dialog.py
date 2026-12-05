"""
Update UI: background check worker, download worker and the "new version" dialog.
"""
from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QProgressBar
)
import qtawesome as qta

from config.version import APP_VERSION
from config.settings import get_app_icon
from core import updater


class UpdateCheckWorker(QThread):
    found = pyqtSignal(object)      # UpdateInfo
    up_to_date = pyqtSignal()
    failed = pyqtSignal(str)

    def run(self):
        try:
            info = updater.check_for_update()
            if info:
                self.found.emit(info)
            else:
                self.up_to_date.emit()
        except Exception as e:
            self.failed.emit(str(e))


class UpdateDownloadWorker(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.info = info
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            path = updater.download(self.info, progress_cb=lambda d, t: self.progress.emit(d, t),
                                    is_cancelled=lambda: self._cancel)
            self.done.emit(str(path))
        except InterruptedError:
            self.failed.emit("បានបោះបង់")
        except Exception as e:
            self.failed.emit(str(e))


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):.1f} MB"


class UpdateDialog(QDialog):
    """Shows the new version + changelog; downloads and hands over to the installer."""
    install_ready = pyqtSignal(str, str)  # zip_path, version -> MainWindow quits and launches installer

    def __init__(self, info, busy_reason: str = "", parent=None):
        super().__init__(parent)
        self.info = info
        self.worker = None
        self.setWindowTitle("🔄 មានកំណែថ្មី — H Dubbing")
        icon = get_app_icon()
        if icon:
            self.setWindowIcon(icon)
        self.setMinimumSize(520, 440)
        self.setStyleSheet(
            "QDialog { background-color: #140c10; color: #fbf4f5; }"
            "QLabel { color: #fbf4f5; background: transparent; }"
            "QTextBrowser { background-color: #1c1116; color: #fbf4f5; border: 1px solid #2c1a21;"
            " border-radius: 8px; padding: 8px; font-size: 13px; }"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(qta.icon("fa5s.cloud-download-alt", color="#ff4d63").pixmap(34, 34))
        title = QLabel(f"<b style='font-size:17px'>H Dubbing v{info.version}</b><br>"
                       f"<span style='color:#a8868c'>កំណែបច្ចុប្បន្ន: v{APP_VERSION}"
                       f"{'  •  ចេញថ្ងៃ ' + info.published if info.published else ''}"
                       f"{'  •  ' + _mb(info.size) if info.size else ''}</span>")
        head.addWidget(ic)
        head.addWidget(title, stretch=1)
        lay.addLayout(head)

        lay.addWidget(QLabel("✨ អ្វីដែលថ្មី:"))
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(info.notes or "_មិនមានការពិពណ៌នា_")
        lay.addWidget(notes, stretch=1)

        safe = QLabel("🔒 API Key, Preset, Theme និង workspace របស់អ្នក មិនត្រូវបានប៉ះទេ។ "
                      "ឯកសារចាស់ត្រូវបាន Backup ហើយបើបរាជ័យ នឹងត្រឡប់ទៅកំណែចាស់វិញដោយស្វ័យប្រវត្តិ។")
        safe.setWordWrap(True)
        safe.setObjectName("MutedText")
        lay.addWidget(safe)

        self.busy_lbl = QLabel(busy_reason)
        self.busy_lbl.setWordWrap(True)
        self.busy_lbl.setStyleSheet("color: #fbbf24; font-weight: 700;")
        self.busy_lbl.setVisible(bool(busy_reason))
        lay.addWidget(self.busy_lbl)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setObjectName("MutedText")
        lay.addWidget(self.status)

        btns = QHBoxLayout()
        self.btn_skip = QPushButton("រំលងកំណែនេះ")
        self.btn_later = QPushButton("ពេលក្រោយ")
        self.btn_update = QPushButton("  Update ឥឡូវនេះ")
        self.btn_update.setObjectName("PrimaryBtn")
        self.btn_update.setIcon(qta.icon("fa5s.download", color="#ffffff"))
        self.btn_update.setEnabled(not busy_reason)
        btns.addWidget(self.btn_skip)
        btns.addStretch()
        btns.addWidget(self.btn_later)
        btns.addWidget(self.btn_update)
        lay.addLayout(btns)

        self.btn_skip.clicked.connect(self._skip)
        self.btn_later.clicked.connect(self.reject)
        self.btn_update.clicked.connect(self._start_download)

    def _skip(self):
        updater.save_state(skipped_version=self.info.version)
        self.reject()

    def _start_download(self):
        self.btn_update.setEnabled(False)
        self.btn_skip.setEnabled(False)
        self.btn_later.setText("បោះបង់")
        self.bar.show()
        self.status.setText("កំពុងទាញយក...")
        self.worker = UpdateDownloadWorker(self.info, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_progress(self, done: int, total: int):
        if total > 0:
            self.bar.setValue(int(done * 100 / total))
            self.status.setText(f"កំពុងទាញយក... {_mb(done)} / {_mb(total)}")
        else:
            self.bar.setRange(0, 0)
            self.status.setText(f"កំពុងទាញយក... {_mb(done)}")

    def _on_done(self, path: str):
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.status.setText("✅ ទាញយករួច — កម្មវិធីនឹងបិទ ដំឡើង ហើយបើកឡើងវិញដោយស្វ័យប្រវត្តិ...")
        self.install_ready.emit(path, self.info.version)
        self.accept()

    def _on_failed(self, msg: str):
        self.bar.hide()
        self.status.setText(f"❌ Update មិនបានសម្រេច: {msg}")
        self.btn_update.setEnabled(True)
        self.btn_update.setText("  ព្យាយាមម្ដងទៀត")
        self.btn_skip.setEnabled(True)
        self.btn_later.setText("ពេលក្រោយ")

    def reject(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(3000)
        super().reject()
