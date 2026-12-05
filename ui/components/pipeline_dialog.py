"""
Multithreaded Batch Pipeline Progress Dialog
Features:
- Live monitoring of concurrent workers (QThreadPool)
- Overall batch progress bar (0% - 100%)
- Per-video live progress cards with real-time status pills
- Real-time unified log console
- Action buttons: Cancel All, Preview Output, Open Output Folder
"""
import os
import subprocess
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
    QPushButton, QProgressBar, QTextEdit, QFrame, 
    QScrollArea, QWidget
)
from PyQt6.QtCore import Qt, pyqtSignal
import qtawesome as qta
from config.settings import get_app_icon


class VideoProgressRow(QFrame):
    """Row widget showing live progress for an individual video in the batch"""
    def __init__(self, file_name: str, parent=None):
        super().__init__(parent)
        self.file_name = file_name
        self.setObjectName("PanelContainer")
        self.setStyleSheet("""
            QFrame#PanelContainer {
                background-color: #171a26;
                border: 1px solid #252a3d;
                border-radius: 8px;
                padding: 6px;
            }
        """)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Header row: Video Name + Status Badge
        top_row = QHBoxLayout()
        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(qta.icon("fa5s.film", color="#818cf8").pixmap(16, 16))

        self.name_lbl = QLabel(self.file_name)
        self.name_lbl.setStyleSheet("font-weight: 700; color: #f1f5f9; font-size: 12px;")

        self.status_pill = QLabel("⏳ កំពុងរង់ចាំ (Queued)")
        self.status_pill.setStyleSheet("""
            background-color: #212538;
            color: #94a3b8;
            border: 1px solid #333a54;
            border-radius: 5px;
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 600;
        """)

        top_row.addWidget(self.icon_lbl)
        top_row.addWidget(self.name_lbl)
        top_row.addStretch()
        top_row.addWidget(self.status_pill)
        layout.addLayout(top_row)

        # Progress bar
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFixedHeight(12)
        layout.addWidget(self.bar)

        # Subtitle message
        self.sub_msg = QLabel("នៅក្នុងជួររង់ចាំ Worker...")
        self.sub_msg.setObjectName("MutedText")
        self.sub_msg.setStyleSheet("color: #717b96; font-size: 11px;")
        layout.addWidget(self.sub_msg)

    def set_step(self, step_idx: int, step_desc: str):
        self.status_pill.setText(f"🔄 ជំហានទី {step_idx}៖ {step_desc}")
        self.status_pill.setStyleSheet("""
            background-color: #2a2c4e;
            color: #c7d2fe;
            border: 1px solid #6366f1;
            border-radius: 5px;
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 600;
        """)

    def set_pending_render(self):
        self.status_pill.setText("⏳ Pending Render (រង់ចាំ Demucs/FFmpeg)")
        self.status_pill.setStyleSheet("""
            background-color: #362614;
            color: #fcd34d;
            border: 1px solid #f59e0b;
            border-radius: 5px;
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 600;
        """)

    def set_progress(self, percent: int, msg: str):
        self.bar.setValue(percent)
        self.sub_msg.setText(msg)

    def set_completed(self, success: bool, output_path: str):
        if success:
            self.bar.setValue(100)
            self.status_pill.setText("✅ សម្រេច ១០០%")
            self.status_pill.setStyleSheet("""
                background-color: #143528;
                color: #6ee7b7;
                border: 1px solid #10b981;
                border-radius: 5px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 700;
            """)
            self.sub_msg.setText(f"រក្សាទុក៖ {Path(output_path).name if output_path else ''}")
        else:
            self.status_pill.setText("❌ បរាជ័យ (Failed)")
            self.status_pill.setStyleSheet("""
                background-color: #3b1820;
                color: #fca5a5;
                border: 1px solid #ef4444;
                border-radius: 5px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 700;
            """)
            self.sub_msg.setText("មានបញ្ហាក្នុងការដំណើរការ")


class PipelineDialog(QDialog):
    preview_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("H Dubbing - Multithreaded Batch Dubbing")
        self.resize(760, 680)
        self.setMinimumSize(640, 560)
        self.setModal(True)
        app_icon = get_app_icon()
        if app_icon:
            self.setWindowIcon(app_icon)
        self.manager = None
        self.output_video_paths = []
        self.video_rows = {}

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Header Title with Worker Concurrency Badge
        header_layout = QHBoxLayout()
        header_icon = QLabel()
        header_icon.setPixmap(qta.icon("fa5s.layer-group", color="#6366f1").pixmap(24, 24))

        header_title = QLabel("ដំណើរការ Auto Dubbing (Multithreading)")
        header_title.setStyleSheet("font-size: 17px; font-weight: 800; color: #ffffff;")

        self.badge_workers = QLabel("⚡ 3 Workers Active")
        self.badge_workers.setObjectName("AccentBadge")

        header_layout.addWidget(header_icon)
        header_layout.addWidget(header_title)
        header_layout.addStretch()
        header_layout.addWidget(self.badge_workers)
        layout.addLayout(header_layout)

        # Overall Batch Progress
        overall_box = QFrame()
        overall_box.setStyleSheet("background-color: #141722; border: 1px solid #23283a; border-radius: 10px; padding: 8px;")
        overall_layout = QVBoxLayout(overall_box)
        overall_layout.setSpacing(6)

        self.lbl_overall = QLabel("វីដេអូ 0/0 សម្រេច (0%)")
        self.lbl_overall.setStyleSheet("font-size: 13px; font-weight: 700; color: #f8fafc;")

        self.overall_bar = QProgressBar()
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)
        self.overall_bar.setFixedHeight(18)

        self.lbl_queue_telemetry = QLabel("🧠 AI/TTS កំពុងរត់: 0 | ⏳ រង់ចាំ Render: 0 | 🎬 កំពុង Render: 0")
        self.lbl_queue_telemetry.setStyleSheet("font-size: 11px; color: #94a3b8; font-weight: 600;")

        overall_layout.addWidget(self.lbl_overall)
        overall_layout.addWidget(self.overall_bar)
        overall_layout.addWidget(self.lbl_queue_telemetry)
        layout.addWidget(overall_box)

        # Video Tasks Scrollable List
        list_label = QLabel("បញ្ជីរាយវីដេអូកំពុងដំណើរការស្របគ្នា (Concurrent Tasks):")
        list_label.setObjectName("MutedText")
        layout.addWidget(list_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        
        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(8)
        self.rows_layout.addStretch()
        scroll.setWidget(self.rows_container)
        scroll.setFixedHeight(220)
        layout.addWidget(scroll)

        # Live Execution Log Console
        log_label = QLabel("កំណត់ហេតុផ្ទាល់ (Live System Logs):")
        log_label.setObjectName("MutedText")
        layout.addWidget(log_label)

        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.document().setMaximumBlockCount(1500)
        self.log_console.setStyleSheet("""
            QTextEdit {
                background-color: #0c0e15;
                border: 1px solid #1f2334;
                border-radius: 8px;
                color: #a5b4fc;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
                padding: 8px;
            }
        """)
        self.log_console.setFixedHeight(130)
        layout.addWidget(self.log_console)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self.btn_preview = QPushButton("  មើលវីដេអូសម្រេច (Live Preview)")
        self.btn_preview.setObjectName("PrimaryBtn")
        self.btn_preview.setIcon(qta.icon("fa5s.play", color="#ffffff"))
        self.btn_preview.clicked.connect(self.on_preview_clicked)
        self.btn_preview.hide()

        self.btn_open_folder = QPushButton("  បើក Folder លទ្ធផល")
        self.btn_open_folder.setIcon(qta.icon("fa5s.folder-open", color="#ffffff"))
        self.btn_open_folder.clicked.connect(self.open_output_folder)
        self.btn_open_folder.hide()

        self.btn_cancel = QPushButton("បោះបង់ទាំងអស់ (Cancel All)")
        self.btn_cancel.clicked.connect(self.cancel_or_close)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_preview)
        btn_layout.addWidget(self.btn_open_folder)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

    def attach_manager(self, manager, video_paths: list):
        self.manager = manager
        if getattr(self.manager, "split_pipeline", False):
            self.badge_workers.setText(
                f"⚡ AI: {self.manager.ai_concurrency} | 🎬 Render: {self.manager.render_concurrency}"
            )
        else:
            self.badge_workers.setText(f"⚡ Unified: {self.manager.ai_concurrency} Workers")

        # Create row widgets for each video
        for p in video_paths:
            name = Path(p).name
            row = VideoProgressRow(name, self)
            self.video_rows[name] = row
            # Insert before the stretch at the end
            self.rows_layout.insertWidget(self.rows_layout.count() - 1, row)

        # Connect manager signals
        self.manager.overall_progress.connect(self.on_overall_progress)
        self.manager.pipeline_stats_changed.connect(self.on_pipeline_stats_changed)
        self.manager.video_pending_render.connect(self.on_video_pending_render)
        self.manager.video_step_changed.connect(self.on_video_step_changed)
        self.manager.video_progress_changed.connect(self.on_video_progress_changed)
        self.manager.video_completed.connect(self.on_video_completed)
        self.manager.batch_finished.connect(self.on_batch_finished)
        self.manager.log_emitted.connect(self.append_log)

    def on_pipeline_stats_changed(self, stats: dict):
        if stats.get("split_pipeline"):
            self.lbl_queue_telemetry.setText(
                f"🧠 AI/TTS កំពុងរត់: {stats['ai_running']}/{stats['ai_concurrency']} (រង់ចាំ {stats['ai_queued']})  |  "
                f"⏳ Pending Render: {stats['render_pending']}  |  "
                f"🎬 កំពុង Render: {stats['render_running']}/{stats['render_concurrency']}"
            )
        else:
            self.lbl_queue_telemetry.setText(
                f"⚡ Unified Active: {stats['ai_running'] + stats['render_running']}/{stats['ai_concurrency']}  |  "
                f"⏳ រង់ចាំ: {stats['ai_queued']}"
            )

    def on_video_pending_render(self, file_name: str):
        if file_name in self.video_rows:
            self.video_rows[file_name].set_pending_render()

    def on_overall_progress(self, percent: int, text: str):
        self.overall_bar.setValue(percent)
        self.lbl_overall.setText(text)

    def on_video_step_changed(self, file_name: str, step_idx: int, step_desc: str):
        if file_name in self.video_rows:
            self.video_rows[file_name].set_step(step_idx, step_desc)

    def on_video_progress_changed(self, file_name: str, percent: int, status_msg: str):
        if file_name in self.video_rows:
            self.video_rows[file_name].set_progress(percent, status_msg)

    def on_video_completed(self, file_name: str, success: bool, output_path: str):
        if file_name in self.video_rows:
            self.video_rows[file_name].set_completed(success, output_path)
        if success and output_path:
            self.output_video_paths.append(output_path)

    def on_batch_finished(self, completed: int, failed: int, output_paths: list):
        self.btn_cancel.setText("បិទ (Close)")
        self.lbl_overall.setText(f"🎉 ដំណើរការសម្រេច {completed}/{completed + failed} វីដេអូ (១០០%)")
        self.lbl_overall.setStyleSheet("font-size: 13px; font-weight: 700; color: #10b981;")

        if self.output_video_paths:
            self.btn_preview.show()
            self.btn_open_folder.show()

    def append_log(self, text: str):
        self.log_console.append(text)
        self.log_console.verticalScrollBar().setValue(
            self.log_console.verticalScrollBar().maximum()
        )

    def on_preview_clicked(self):
        if self.output_video_paths and os.path.exists(self.output_video_paths[0]):
            self.preview_requested.emit(self.output_video_paths[0])
            self.accept()

    def open_output_folder(self):
        if self.output_video_paths and os.path.exists(self.output_video_paths[0]):
            p = Path(self.output_video_paths[0]).parent
            target_folder = p.parent if p.name in ("Videos", "Subtitles", "Thumbnails") else p
        else:
            from config.settings import OUTPUT_DIR
            target_folder = OUTPUT_DIR
        target_folder.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(f'explorer "{os.path.normpath(target_folder)}"')

    def cancel_or_close(self):
        if self.manager and self.manager.completed_videos + self.manager.failed_videos < self.manager.total_videos:
            self.manager.cancel_all()
            self.btn_cancel.setText("បិទ (Close)")
            self.lbl_overall.setText("⚠️ បានស្នើសុំបោះបង់ដំណើរការ (Cancelled)...")
        else:
            self.close()
