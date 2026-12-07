"""
App background image: built-in designs or the user's own picture, drawn behind the whole window
with an adjustable darkness so text stays readable. Panels turn see-through while it is on
(see theme_manager.get_theme_stylesheet(translucent=True)).

Settings live in config/ui_background.json (user file: never shipped, never overwritten by updates).
A custom picture is copied into workspace/backgrounds/ so it keeps working if the original moves.
"""
import json
import shutil
from pathlib import Path

from PyQt6.QtCore import Qt, QRectF, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSlider,
    QVBoxLayout
)

from config.settings import BASE_DIR, WORKSPACE_DIR, get_app_icon

CONFIG_FILE = BASE_DIR / "config" / "ui_background.json"
BUILTIN_DIR = BASE_DIR / "assets" / "backgrounds"
CUSTOM_DIR = WORKSPACE_DIR / "backgrounds"
BUILTIN = {
    "h_red_waves": "🔴 H Red Waves",
    "midnight_blue": "🌌 Midnight Blue",
    "golden_cinema": "🌟 Golden Cinema",
}
DEFAULT = {"mode": "none", "name": "h_red_waves", "path": "", "dim": 0.30}


def load_config() -> dict:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return {**DEFAULT, **data}
    except Exception:
        return dict(DEFAULT)


def save_config(cfg: dict):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")


def image_path(cfg: dict):
    """The picture to draw, or None when the background is off / the file is gone."""
    if cfg.get("mode") == "builtin":
        p = BUILTIN_DIR / f"{cfg.get('name', '')}.jpg"
    elif cfg.get("mode") == "custom":
        p = Path(cfg.get("path") or "")
    else:
        return None
    return p if p.is_file() else None


class BackgroundPainter:
    """Draws the picture 'cover'-scaled (fills the window, keeps proportions) plus a dark overlay."""

    def __init__(self):
        self.cfg = load_config()
        self._src = None
        self._src_path = None
        self._cache_key = None
        self._cache = None

    def set_config(self, cfg: dict):
        self.cfg = dict(cfg)
        self._cache_key = None

    @property
    def active(self) -> bool:
        return image_path(self.cfg) is not None

    def paint(self, painter: QPainter, rect):
        path = image_path(self.cfg)
        if path is None:
            return False
        if self._src_path != str(path):
            self._src = QPixmap(str(path))
            self._src_path = str(path)
            self._cache_key = None
        if self._src is None or self._src.isNull():
            return False
        key = (rect.width(), rect.height(), round(float(self.cfg.get("dim", 0.45)), 2), self._src_path)
        if key != self._cache_key:
            w, h = max(1, rect.width()), max(1, rect.height())
            scaled = self._src.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                      Qt.TransformationMode.SmoothTransformation)
            pm = QPixmap(w, h)
            pm.fill(QColor(0, 0, 0))
            p = QPainter(pm)
            p.drawPixmap(int((w - scaled.width()) / 2), int((h - scaled.height()) / 2), scaled)
            p.fillRect(0, 0, w, h, QColor(0, 0, 0, int(255 * max(0.0, min(0.9, float(self.cfg.get("dim", 0.45)))))))
            p.end()
            self._cache, self._cache_key = pm, key
        painter.drawPixmap(rect.topLeft(), self._cache)
        return True


def _thumb(path: Path, size=QSize(192, 108)) -> QIcon:
    pm = QPixmap(str(path))
    if pm.isNull():
        return QIcon()
    return QIcon(pm.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation).copy(0, 0, size.width(), size.height()))


class BackgroundDialog(QDialog):
    """Pick a background; changes are previewed live on the main window."""
    preview = pyqtSignal(dict)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.original = dict(cfg)
        self.cfg = dict(cfg)
        self.setWindowTitle("🖼 ផ្ទៃខាងក្រោយកម្មវិធី")
        icon = get_app_icon()
        if icon:
            self.setWindowIcon(icon)
        self.setMinimumSize(680, 600)
        self.setStyleSheet(
            "QDialog { background-color: #140c10; }"
            "QLabel { color: #fbf4f5; background: transparent; }"
            "QListWidget { background-color: #1c1116; border: 1px solid #2c1a21; border-radius: 8px; color: #fbf4f5; }"
            "QListWidget::item { padding: 6px; border-radius: 8px; }"
            "QListWidget::item:selected { background-color: #4a1a26; border: 2px solid #ff2d46; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(QLabel("<b style='font-size:15px'>ជ្រើសរើសផ្ទៃខាងក្រោយ</b><br>"
                             "<span style='color:#a8868c'>ធ្វើឲ្យកម្មវិធីរបស់អ្នក មើលទៅប្លែក និងស្អាតតាមចិត្ត</span>"))

        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(QSize(192, 108))
        self.list.setGridSize(QSize(210, 140))
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setWordWrap(True)
        none_pm = QPixmap(192, 108)
        none_pm.fill(QColor("#0b0709"))
        self._add_item("⛔ គ្មាន (ធម្មតា)", QIcon(none_pm), {"mode": "none"})
        for key, label in BUILTIN.items():
            p = BUILTIN_DIR / f"{key}_thumb.jpg"
            self._add_item(label, _thumb(p if p.exists() else BUILTIN_DIR / f"{key}.jpg"),
                           {"mode": "builtin", "name": key})
        custom = Path(self.cfg.get("path") or "")
        self.custom_item = None
        if self.cfg.get("mode") == "custom" and custom.is_file():
            self.custom_item = self._add_item("🖼 រូបភាពរបស់ខ្ញុំ", _thumb(custom), {"mode": "custom", "path": str(custom)})
        self.list.itemClicked.connect(self._on_pick)
        lay.addWidget(self.list, stretch=1)

        btn_own = QPushButton("📂  ជ្រើសរូបភាពរបស់ខ្ញុំ (JPG / PNG)...")
        btn_own.clicked.connect(self._choose_own)
        lay.addWidget(btn_own)

        dim_row = QHBoxLayout()
        dim_row.addWidget(QLabel("🌓 ភាពងងឹត (ឲ្យអក្សរងាយមើល):"))
        self.dim = QSlider(Qt.Orientation.Horizontal)
        self.dim.setRange(0, 90)
        self.dim.setValue(int(round(float(self.cfg.get("dim", 0.45)) * 100)))
        self.dim_lbl = QLabel(f"{self.dim.value()}%")
        self.dim.valueChanged.connect(self._on_dim)
        dim_row.addWidget(self.dim, stretch=1)
        dim_row.addWidget(self.dim_lbl)
        lay.addLayout(dim_row)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton("បោះបង់")
        b_ok = QPushButton("  រក្សាទុក")
        b_ok.setObjectName("PrimaryBtn")
        b_cancel.clicked.connect(self.reject)
        b_ok.clicked.connect(self.accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        lay.addLayout(btns)
        self._select_current()

    def _add_item(self, label, icon, data) -> QListWidgetItem:
        it = QListWidgetItem(icon, label)
        it.setData(Qt.ItemDataRole.UserRole, data)
        it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.list.addItem(it)
        return it

    def _select_current(self):
        for i in range(self.list.count()):
            d = self.list.item(i).data(Qt.ItemDataRole.UserRole)
            if d.get("mode") == self.cfg.get("mode") and (
                    d.get("mode") == "none" or d.get("name") == self.cfg.get("name") or d.get("path") == self.cfg.get("path")):
                self.list.setCurrentRow(i)
                return

    def _on_pick(self, item):
        self.cfg.update(item.data(Qt.ItemDataRole.UserRole))
        self.preview.emit(dict(self.cfg))

    def _on_dim(self, v):
        self.dim_lbl.setText(f"{v}%")
        self.cfg["dim"] = v / 100.0
        self.preview.emit(dict(self.cfg))

    def _choose_own(self):
        f, _ = QFileDialog.getOpenFileName(self, "ជ្រើសរូបភាព", str(Path.home() / "Pictures"),
                                           "Images (*.jpg *.jpeg *.png *.webp *.bmp)")
        if not f:
            return
        src = Path(f)
        if QPixmap(str(src)).isNull():
            return
        CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
        dst = CUSTOM_DIR / f"custom{src.suffix.lower()}"
        for old in CUSTOM_DIR.glob("custom.*"):
            try:
                old.unlink()
            except Exception:
                pass
        shutil.copy2(src, dst)
        data = {"mode": "custom", "path": str(dst)}
        if self.custom_item is None:
            self.custom_item = self._add_item("🖼 រូបភាពរបស់ខ្ញុំ", _thumb(dst), data)
        else:
            self.custom_item.setIcon(_thumb(dst))
            self.custom_item.setData(Qt.ItemDataRole.UserRole, data)
        self.list.setCurrentItem(self.custom_item)
        self._on_pick(self.custom_item)

    def reject(self):
        self.preview.emit(dict(self.original))  # undo the live preview
        super().reject()
