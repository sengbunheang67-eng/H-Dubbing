"""
Media Bin & Playlist Component for H Dubbing
Features:
- Drag & Drop of video files and whole folders
- Recursive folder scanning for media files (.mp4, .mkv, .avi, .mov, etc.)
- Rich Video Queue Cards showing:
  * Episode Index Badge [1], [2], ...
  * Duration in seconds (172s) + Live Status (Pending / Running / Done)
  * Per-video "មើល Log" button
  * Active Preset, Voice & Echo/BGM summary tags ([ORIGINAL] • Auto Voice • Echo 15%)
- Search / Filter bar & Right-click Context Menu
"""
import re
import os
import subprocess
from pathlib import Path
from PyQt6.QtWidgets import (
    QProgressBar,
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QPushButton, QListWidget, QListWidgetItem, QFileDialog, 
    QFrame, QLineEdit, QMenu
)
from PyQt6.QtCore import Qt, pyqtSignal, QPoint, QSize
import qtawesome as qta

SUPPORTED_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".flv", 
    ".webm", ".wmv", ".m4v", ".ts", ".3gp"
}


def get_video_duration_seconds(file_path: Path) -> int:
    """Fast header-only video duration lookup via OpenCV (~3ms)"""
    try:
        import cv2
        cap = cv2.VideoCapture(str(file_path))
        if cap.isOpened():
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
            cap.release()
            if fps > 0 and frames > 0:
                return max(1, int(round(frames / fps)))
        cap.release()
    except Exception:
        pass
    return 0


class DropArea(QFrame):
    """Visual drag & drop area"""
    files_dropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)
        layout.setContentsMargins(10, 12, 10, 12)

        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setPixmap(qta.icon("fa5s.cloud-upload-alt", color="#818cf8").pixmap(32, 32))

        self.text_label = QLabel("អូសទម្លាក់វីដេអូ ឬ Folder ទីនេះ")
        self.text_label.setStyleSheet("font-weight: 700; color: #f1f5f9; font-size: 13px;")
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.sub_label = QLabel("ទាញទម្លាក់ MP4, MKV, AVI, MOV, WebM...")
        self.sub_label.setObjectName("MutedText")
        self.sub_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self.icon_label)
        layout.addWidget(self.text_label)
        layout.addWidget(self.sub_label)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet("border: 2px dashed #818cf8; background-color: #262c44;")

    def dragLeaveEvent(self, event):
        self.setStyleSheet("")

    def dropEvent(self, event):
        self.setStyleSheet("")
        paths = []
        for url in event.mimeData().urls():
            local_path = url.toLocalFile()
            if local_path:
                paths.append(Path(local_path))
        if paths:
            self.files_dropped.emit(paths)


class MediaItemWidget(QFrame):
    """Rich Video Queue Card rendered inside QListWidgetItem"""
    remove_requested = pyqtSignal(str)
    view_log_requested = pyqtSignal(str)

    def __init__(self, file_path: Path, index_num: int = 1, duration_sec: int = None, parent=None):
        super().__init__(parent)
        self.file_path = file_path
        self.index_num = index_num
        self.duration_sec = duration_sec if duration_sec is not None else get_video_duration_seconds(file_path)
        self.status_text = "រង់ចាំក្នុងជួរ (Pending)"
        self.setStyleSheet("""
            MediaItemWidget {
                background-color: #161824;
                border: 1px solid #282e46;
                border-radius: 10px;
            }
            MediaItemWidget:hover {
                border-color: #6366f1;
                background-color: #1a1d2d;
            }
        """)
        self.init_ui()

    def init_ui(self):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 9, 10, 9)
        outer.setSpacing(10)

        # Left Episode Index Badge [ 1 ]
        left_col = QVBoxLayout()
        left_col.setContentsMargins(0, 2, 0, 0)
        self.index_lbl = QLabel(str(self.index_num))
        self.index_lbl.setFixedSize(26, 26)
        self.index_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.index_lbl.setStyleSheet(
            "background-color: #7dd3fc; color: #0b1322; border-radius: 6px; "
            "font-weight: 800; font-size: 12px; border: none;"
        )
        left_col.addWidget(self.index_lbl)
        left_col.addStretch()
        outer.addLayout(left_col)

        # Middle Content Column
        mid = QVBoxLayout()
        mid.setSpacing(5)

        # Top line: Filename + Delete Trash icon
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.name_lbl = QLabel(self.file_path.name)
        self.name_lbl.setStyleSheet("font-weight: 700; color: #93c5fd; font-size: 13px; border: none;")
        self.name_lbl.setWordWrap(False)
        self.name_lbl.setToolTip(str(self.file_path))

        btn_del = QPushButton()
        btn_del.setIcon(qta.icon("fa5s.trash-alt", color="#64748b"))
        btn_del.setFixedSize(22, 22)
        btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del.setStyleSheet("""
            QPushButton { background: transparent; border: none; border-radius: 6px; padding: 0px; }
            QPushButton:hover { background-color: #3b1c24; }
        """)
        btn_del.setToolTip("លុបចេញពីបញ្ជី (Remove)")
        btn_del.clicked.connect(lambda: self.remove_requested.emit(str(self.file_path)))

        top_row.addWidget(self.name_lbl, stretch=1)
        top_row.addWidget(btn_del)
        mid.addLayout(top_row)

        # Second line: Duration • Status
        self.sub_lbl = QLabel()
        self.sub_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; border: none;")
        self._refresh_status_label()
        mid.addWidget(self.sub_lbl)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        # Reserve the bar's space even while hidden so the list row height never changes
        sp = self.progress.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(sp)
        self.progress.hide()
        mid.addWidget(self.progress)

        # Third line: View Log button
        log_row = QHBoxLayout()
        self.btn_log = QPushButton(" មើល Log")
        self.btn_log.setIcon(qta.icon("fa5s.file-alt", color="#a5b4fc"))
        self.btn_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_log.setFixedHeight(24)
        self.btn_log.setStyleSheet("""
            QPushButton {
                background-color: #242146;
                color: #c7d2fe;
                border: 1px solid #4338ca;
                border-radius: 12px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #312e81;
                color: #ffffff;
            }
        """)
        self.btn_log.clicked.connect(lambda: self.view_log_requested.emit(str(self.file_path)))
        log_row.addWidget(self.btn_log)
        log_row.addStretch()
        mid.addLayout(log_row)

        # Fourth line: Preset Pill • Voice • Echo/BGM tags
        tags_row = QHBoxLayout()
        tags_row.setSpacing(6)
        self.preset_pill = QLabel("ORIGINAL")
        self.preset_pill.setStyleSheet(
            "background-color: #1b1f30; color: #cbd5e1; border: 1px solid #353c59; "
            "border-radius: 4px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
        )
        self.meta_lbl = QLabel("Auto Voice • Echo 15%")
        self.meta_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 600; border: none;")

        tags_row.addWidget(self.preset_pill)
        tags_row.addWidget(self.meta_lbl)
        tags_row.addStretch()
        mid.addLayout(tags_row)

        outer.addLayout(mid, stretch=1)

    def set_index(self, num: int):
        self.index_num = num
        self.index_lbl.setText(str(num))

    def _refresh_status_label(self):
        if self.duration_sec > 0:
            prefix = f"{self.duration_sec}s"
        else:
            size_str = self.format_size(self.file_path.stat().st_size if self.file_path.exists() else 0)
            prefix = size_str
        self.sub_lbl.setText(f"{prefix}  •  {self.status_text}")

    def set_status(self, status_text: str, state: str = "pending", tooltip: str = ""):
        self.status_text = status_text
        self._refresh_status_label()
        self.sub_lbl.setToolTip(tooltip or "")
        self.setToolTip(tooltip or str(self.file_path))
        color_map = {
            "pending": "#94a3b8",
            "running": "#38bdf8",
            "pending_render": "#fcd34d",
            "done": "#34d399",
            "done_warn": "#fbbf24",
            "failed": "#f87171",
        }
        color = color_map.get(state, "#94a3b8")
        self.sub_lbl.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600; border: none;")

        # Progress bar: visible while a video is processing, full when done
        m = re.match(r"\s*(\d{1,3})%", status_text or "")
        if state in ("done", "done_warn"):
            pct = 100
        elif m:
            pct = min(100, int(m.group(1)))
        elif state in ("running", "pending_render"):
            pct = max(self.progress.value(), 5)
        else:
            pct = None
        if pct is None:
            self.progress.hide()
            self.progress.setValue(0)
        else:
            self.progress.setValue(pct)
            self.progress.setStyleSheet(
                "QProgressBar { background-color: #241a1e; border: none; border-radius: 2px; }"
                f"QProgressBar::chunk {{ background-color: {color}; border-radius: 2px; }}"
            )
            self.progress.show()

    def update_metadata(self, preset_name: str, voice_label: str, echo_pct: int, bgm_pct: int):
        p_upper = (preset_name or "ORIGINAL").upper()
        self.preset_pill.setText(p_upper)
        if p_upper == "TIKTOK":
            self.preset_pill.setStyleSheet(
                "background-color: #2b1428; color: #f472b6; border: 1px solid #9d174d; "
                "border-radius: 4px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
            )
        elif p_upper == "YOUTUBE":
            self.preset_pill.setStyleSheet(
                "background-color: #2b1518; color: #fca5a5; border: 1px solid #b91c1c; "
                "border-radius: 4px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
            )
        else:
            self.preset_pill.setStyleSheet(
                "background-color: #1b1f30; color: #cbd5e1; border: 1px solid #353c59; "
                "border-radius: 4px; padding: 1px 6px; font-size: 10px; font-weight: 700;"
            )

        parts = [voice_label]
        if echo_pct > 0:
            parts.append(f"Echo {echo_pct}%")
        parts.append(f"BGM {bgm_pct}%")
        self.meta_lbl.setText("  •  ".join(parts))

    @staticmethod
    def format_size(bytes_size: int) -> str:
        for unit in ['B', 'KB', 'MB', 'GB']:
            if bytes_size < 1024:
                return f"{bytes_size:.1f} {unit}"
            bytes_size /= 1024
        return f"{bytes_size:.1f} TB"


class MediaBin(QFrame):
    """Left Panel Media Bin & Playlist"""
    video_selected = pyqtSignal(str)
    count_changed = pyqtSignal(int)
    view_log_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PanelContainer")
        self.setAcceptDrops(True)
        self._current_meta = ("ORIGINAL", "Auto Voice", 15, 30)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # --- Header ---
        header_layout = QHBoxLayout()
        header_icon = QLabel()
        header_icon.setPixmap(qta.icon("fa5s.photo-video", color="#f59e0b").pixmap(18, 18))
        
        header_title = QLabel("Media Bin (បញ្ជីរាយវីដេអូ)")
        header_title.setObjectName("SectionTitle")

        self.count_badge = QLabel("0")
        self.count_badge.setObjectName("AccentBadge")

        header_layout.addWidget(header_icon)
        header_layout.addWidget(header_title)
        header_layout.addStretch()
        header_layout.addWidget(self.count_badge)
        layout.addLayout(header_layout)

        # --- Visual Drop Zone ---
        self.drop_area = DropArea()
        self.drop_area.files_dropped.connect(self.add_paths)
        layout.addWidget(self.drop_area)

        # --- Search / Filter bar ---
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 ស្វែងរកវីដេអូក្នុងបញ្ជី (Filter videos)...")
        self.search_input.textChanged.connect(self.filter_list)
        layout.addWidget(self.search_input)

        # --- Action Buttons: +File, +Folder, Clear ---
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        self.btn_add_file = QPushButton("+ File")
        self.btn_add_file.setIcon(qta.icon("fa5s.file-video", color="#ffffff"))
        self.btn_add_file.setToolTip("ជ្រើសរើសឯកសារវីដេអូមួយ ឬច្រើន")
        self.btn_add_file.clicked.connect(self.browse_files)

        self.btn_add_folder = QPushButton("+ Folder")
        self.btn_add_folder.setIcon(qta.icon("fa5s.folder-plus", color="#ffffff"))
        self.btn_add_folder.setToolTip("ជ្រើសរើស Folder ទាំងមូលដែលមានវីដេអូ")
        self.btn_add_folder.clicked.connect(self.browse_folder)

        self.btn_clear = QPushButton()
        self.btn_clear.setIcon(qta.icon("fa5s.trash-alt", color="#ef4444"))
        self.btn_clear.setToolTip("លុបទាំងអស់ចេញពីបញ្ជី (Clear all)")
        self.btn_clear.setFixedWidth(36)
        self.btn_clear.clicked.connect(self.clear_list)

        btn_layout.addWidget(self.btn_add_file)
        btn_layout.addWidget(self.btn_add_folder)
        btn_layout.addWidget(self.btn_clear)
        layout.addLayout(btn_layout)

        # --- QListWidget for items ---
        self.list_widget = QListWidget()
        self.list_widget.setSpacing(6)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self.show_context_menu)
        self.list_widget.itemClicked.connect(self.on_item_clicked)
        self.list_widget.itemDoubleClicked.connect(self.on_item_clicked)
        layout.addWidget(self.list_widget)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = []
        for url in event.mimeData().urls():
            local_path = url.toLocalFile()
            if local_path:
                paths.append(Path(local_path))
        if paths:
            self.add_paths(paths)

    def browse_files(self):
        filter_str = "Video Files (*" + " *".join(SUPPORTED_EXTENSIONS) + ");;All Files (*.*)"
        files, _ = QFileDialog.getOpenFileNames(
            self, "ជ្រើសរើសឯកសារវីដេអូ", "", filter_str
        )
        if files:
            self.add_paths([Path(f) for f in files])

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "ជ្រើសរើស Folder ទាំងមូលដែលមានវីដេអូ"
        )
        if folder:
            self.add_paths([Path(folder)])

    def add_paths(self, paths: list):
        """Processes list of files or folders recursively without UI stutter on large batches"""
        first_added_path = None
        self.list_widget.setUpdatesEnabled(False)
        try:
            for path in paths:
                if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                    if self.add_single_video(path):
                        if first_added_path is None:
                            first_added_path = str(path)
                elif path.is_dir():
                    for root, _, files in os.walk(path):
                        for file in sorted(files):
                            file_path = Path(root) / file
                            if file_path.suffix.lower() in SUPPORTED_EXTENSIONS:
                                if self.add_single_video(file_path):
                                    if first_added_path is None:
                                        first_added_path = str(file_path)
        finally:
            self.list_widget.setUpdatesEnabled(True)

        self.update_count()
        if first_added_path and self.list_widget.currentRow() == -1:
            self.list_widget.setCurrentRow(0)
            self.video_selected.emit(first_added_path)

    def add_single_video(self, file_path: Path) -> bool:
        # Avoid duplicate paths
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == str(file_path):
                return False

        item = QListWidgetItem(self.list_widget)
        item.setData(Qt.ItemDataRole.UserRole, str(file_path))
        item.setData(Qt.ItemDataRole.DisplayRole, file_path.name)

        next_idx = self.list_widget.count()
        custom_widget = MediaItemWidget(file_path, index_num=next_idx)
        custom_widget.update_metadata(*self._current_meta)
        custom_widget.remove_requested.connect(self.remove_item_by_path)
        custom_widget.view_log_requested.connect(self.view_log_requested.emit)

        # Polish first so stylesheet fonts/paddings (Khmer glyphs are tall) count in the height;
        # use a tiny width hint so the card follows the list width instead of overflowing it.
        custom_widget.ensurePolished()
        for child in custom_widget.findChildren(QWidget):
            child.ensurePolished()
        if custom_widget.layout():
            custom_widget.layout().activate()
        hint = custom_widget.sizeHint().expandedTo(custom_widget.minimumSizeHint())
        item.setSizeHint(QSize(10, hint.height() + 14))
        self.list_widget.addItem(item)
        self.list_widget.setItemWidget(item, custom_widget)
        self.update_count()
        return True

    def on_item_clicked(self, item: QListWidgetItem):
        file_path = item.data(Qt.ItemDataRole.UserRole)
        if file_path and os.path.exists(file_path):
            self.video_selected.emit(file_path)

    def remove_item_by_path(self, path: str):
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == path:
                self.list_widget.takeItem(i)
                break
        self._renumber_items()
        self.update_count()

    def clear_list(self):
        self.list_widget.clear()
        self.update_count()

    def filter_list(self, query: str):
        query = query.strip().lower()
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            name = item.data(Qt.ItemDataRole.DisplayRole) or ""
            item.setHidden(query not in name.lower())

    def _renumber_items(self):
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            w = self.list_widget.itemWidget(item)
            if isinstance(w, MediaItemWidget):
                w.set_index(i + 1)

    def update_cards_metadata(self, preset_name: str, voice_label: str, echo_pct: int, bgm_pct: int):
        """Updates Preset, Voice, Echo % and BGM % tags on all cards"""
        self._current_meta = (preset_name, voice_label, echo_pct, bgm_pct)
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            w = self.list_widget.itemWidget(item)
            if isinstance(w, MediaItemWidget):
                w.update_metadata(preset_name, voice_label, echo_pct, bgm_pct)

    def set_video_status(self, file_name: str, status_text: str, state: str = "pending", tooltip: str = ""):
        """Updates the live status text on the card matching file_name"""
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.data(Qt.ItemDataRole.DisplayRole) == file_name:
                w = self.list_widget.itemWidget(item)
                if isinstance(w, MediaItemWidget):
                    w.set_status(status_text, state=state, tooltip=tooltip)

    def reset_all_statuses(self):
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            w = self.list_widget.itemWidget(item)
            if isinstance(w, MediaItemWidget):
                w.set_status("រង់ចាំក្នុងជួរ (Pending)", state="pending")

    def update_count(self):
        count = self.list_widget.count()
        self.count_badge.setText(str(count))
        self.count_changed.emit(count)

    def show_context_menu(self, pos: QPoint):
        item = self.list_widget.itemAt(pos)
        if not item:
            return

        file_path = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #1a1d2b;
                border: 1px solid #2d3348;
                border-radius: 8px;
                padding: 6px;
                color: #e2e8f0;
            }
            QMenu::item {
                padding: 6px 18px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #312e81;
                color: #ffffff;
            }
        """)

        act_play = menu.addAction(qta.icon("fa5s.play", color="#818cf8"), "▶ ចាក់វីដេអូ (Play Preview)")
        act_log = menu.addAction(qta.icon("fa5s.file-alt", color="#38bdf8"), "📄 មើល Log វីដេអូនេះ")
        act_open_dir = menu.addAction(qta.icon("fa5s.folder-open", color="#f59e0b"), "📂 បើកទីតាំងឯកសារ (Open Location)")
        menu.addSeparator()
        act_remove = menu.addAction(qta.icon("fa5s.trash-alt", color="#ef4444"), "🗑️ លុបចេញពីបញ្ជី (Remove)")

        action = menu.exec(self.list_widget.mapToGlobal(pos))
        if action == act_play:
            self.video_selected.emit(file_path)
        elif action == act_log:
            self.view_log_requested.emit(file_path)
        elif action == act_open_dir:
            if os.path.exists(file_path):
                subprocess.Popen(f'explorer /select,"{os.path.normpath(file_path)}"')
        elif action == act_remove:
            self.remove_item_by_path(file_path)
