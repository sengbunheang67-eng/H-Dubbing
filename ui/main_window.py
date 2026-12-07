"""
H Dubbing Studio - Main Application Window
3-Column Layout:
- Top Bar & Sub-toolbar (Mode selection, API selection, Export)
- Left Panel: Media Bin / Playlist (Drag & Drop, +Folder, +File, Search, Context Menu)
- Center Panel: Live Video Preview (QMediaPlayer, Play/Pause, Ratio options, Clickable seek)
- Right Panel: Control & Settings (3x3 Grid, Workers slider, Auto Merge, Start Button)
- Bottom Status Bar: CPU, GPU, RAM live telemetry
- Multithreaded Background QThreadPool Pipeline Manager
"""
import os
import sys
import subprocess
from pathlib import Path
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QSplitter, QMessageBox, QApplication
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPainter

from ui.components.top_bar import TopBar
from ui.components.media_bin import MediaBin
from ui.components.video_preview import VideoPreviewPanel
from ui.components.control_panel import ControlPanel
from ui.components.status_bar import SystemStatusBar
from ui.components.pipeline_dialog import PipelineDialog
from ui.components.post_processing_dialog import PostProcessingDialog
from ui.components.api_key_dialog import ApiKeyDialog
from ui.components.guide_dialog import GuideDialog
from ui.components.video_log_dialog import VideoLogDialog
from ui.styles.theme_manager import (
    get_theme_stylesheet, load_saved_theme, save_theme_preference, THEMES
)
from core.batch_manager import BatchDubbingManager
from config.settings import (
    DEFAULT_VOICE, OUTPUT_DIR, ONE_CLICK_PRESETS,
    get_app_icon, load_user_presets, save_user_presets, reset_user_presets
)
from utils.logger import setup_logger
from config.version import APP_NAME, APP_VERSION, UPDATE_REPO
from core import updater
from ui.components.update_dialog import UpdateCheckWorker, UpdateDialog
from ui.components.speaker_review_dialog import SpeakerReviewDialog
from ui.components.app_background import BackgroundPainter, BackgroundDialog, save_config as save_bg_config

logger = setup_logger("MainWindow")

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} - AI Auto Video Dubbing")
        self.resize(1340, 840)
        self.setMinimumSize(1080, 700)
        self.setAcceptDrops(True)

        app_icon = get_app_icon()
        if app_icon:
            self.setWindowIcon(app_icon)

        self.batch_manager = None
        self.last_output_dir = None
        self.session_completed_count = 0
        self.video_logs = {}
        self.video_warnings = {}
        self.post_processing_settings = load_user_presets()
        self.init_ui()
        self.control_panel.apply_saved_presets(self.post_processing_settings)
        self.top_bar.apply_saved_presets(self.post_processing_settings)
        self._sync_preview()
        self.refresh_media_cards_metadata()
        self.load_stylesheet()

    def init_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Bar & Sub-toolbar
        self.top_bar = TopBar(self)
        self.top_bar.btn_export.clicked.connect(self.open_output_directory)
        root_layout.addWidget(self.top_bar)

        # 2. Main 3-Column Workspace using QSplitter for smooth resizing
        workspace_container = QWidget()
        workspace_layout = QHBoxLayout(workspace_container)
        workspace_layout.setContentsMargins(12, 12, 12, 12)
        workspace_layout.setSpacing(12)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(8)

        # Left Column: Media Bin
        self.media_bin = MediaBin(self)
        self.media_bin.setMinimumWidth(260)

        # Center Column: Live Video Preview
        self.video_preview = VideoPreviewPanel(self)
        self.video_preview.setMinimumWidth(420)

        # Right Column: Control & Settings
        self.control_panel = ControlPanel(self)
        self.control_panel.mount_dubbing_form(self.top_bar.dubbing_form)
        self.control_panel.setMinimumWidth(380)
        self.control_panel.setMaximumWidth(520)

        # Add to Splitter
        self.splitter.addWidget(self.media_bin)
        self.splitter.addWidget(self.video_preview)
        self.splitter.addWidget(self.control_panel)

        # Set initial column proportions
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 5)
        self.splitter.setStretchFactor(2, 4)
        self.splitter.setSizes([290, 560, 420])

        workspace_layout.addWidget(self.splitter)
        root_layout.addWidget(workspace_container, stretch=1)

        # 3. Bottom Status Bar with Live System Telemetry
        self.status_bar = SystemStatusBar(self)
        self.setStatusBar(self.status_bar)

        # Connect Inter-Component Signals
        self.media_bin.video_selected.connect(self.on_video_selected)
        self.media_bin.count_changed.connect(self.on_media_count_changed)
        self.media_bin.view_log_requested.connect(self.open_video_log_dialog)
        self.control_panel.start_dubbing_clicked.connect(self.on_start_dubbing_clicked)
        self.control_panel.open_preset_requested.connect(self.open_preset_dialog)
        self.top_bar.advanced_settings_requested.connect(lambda: self.open_preset_dialog("Advanced Settings"))
        self.top_bar.guide_clicked.connect(self.open_guide_dialog)
        self.top_bar.check_updates_requested.connect(lambda: self.check_for_updates(manual=True))
        self._update_worker = None
        self._pending_update = None
        QTimer.singleShot(1500, self._show_last_install_result)
        QTimer.singleShot(4000, lambda: self.check_for_updates(manual=False))
        self.top_bar.api_key_clicked.connect(self.open_api_key_dialog)
        self.top_bar.theme_changed.connect(self.apply_theme)
        self.top_bar.background_requested.connect(self.open_background_dialog)
        self.top_bar.preferences_changed.connect(self.persist_all_presets)
        self.control_panel.bgm_volume_changed.connect(self.on_bgm_volume_changed)
        self.control_panel.generate_thumbnail_requested.connect(self.on_manual_generate_thumbnail)
        self.control_panel.preset_profile_selected.connect(self.on_one_click_preset_selected)
        self.control_panel.reset_presets_requested.connect(self.on_reset_presets_requested)
        self.control_panel.settings_changed.connect(self.persist_all_presets)
        self.video_preview.overlay_edited.connect(self.control_panel.apply_overlay_edit)

    # =====================================================================
    # Updates (GitHub Releases)
    # =====================================================================
    def _is_batch_running(self) -> bool:
        m = self.batch_manager
        return bool(m and not m.is_cancelled and m.total_videos
                    and (m.completed_videos + m.failed_videos) < m.total_videos)

    def check_for_updates(self, manual: bool = False):
        if self._update_worker and self._update_worker.isRunning():
            return
        if not UPDATE_REPO:
            if manual:
                QMessageBox.information(
                    self, "Update",
                    "មិនទាន់កំណត់កន្លែង Update ទេ។\n\n"
                    "សូមបន្ថែមបន្ទាត់នេះក្នុងឯកសារ .env:\n  UPDATE_REPO=owner/repo\n"
                    "(ឈ្មោះ GitHub repository ដែលអ្នកដាក់ Release)"
                )
            return
        if manual and self._pending_update:
            self._open_update_dialog(self._pending_update)
            return
        w = UpdateCheckWorker(self)
        w.found.connect(lambda info: self._on_update_found(info, manual))
        if manual:
            w.up_to_date.connect(lambda: QMessageBox.information(
                self, "Update", f"✅ អ្នកកំពុងប្រើកំណែចុងក្រោយហើយ (v{APP_VERSION})"))
            w.failed.connect(lambda msg: QMessageBox.warning(
                self, "Update", f"មិនអាចពិនិត្យ Update បានទេ (អ៊ីនធឺណិត?)\n\n{msg}"))
        else:
            w.failed.connect(lambda msg: logger.info(f"Update check skipped: {msg}"))
        self._update_worker = w
        w.start()

    def _on_update_found(self, info, manual: bool):
        self._pending_update = info
        self.top_bar.set_update_available(info.version)
        logger.info(f"Update available: v{info.version}")
        skipped = updater.load_state().get("skipped_version")
        if manual or skipped != info.version:
            self._open_update_dialog(info)

    def _open_update_dialog(self, info):
        busy = "⏳ កំពុង Dub វីដេអូ — សូមរង់ចាំឲ្យចប់សិន ទើប Update បាន។" if self._is_batch_running() else ""
        dlg = UpdateDialog(info, busy_reason=busy, parent=self)
        dlg.install_ready.connect(self._install_update)
        dlg.exec()

    def _install_update(self, zip_path: str, version: str):
        try:
            self.persist_all_presets()
            updater.launch_installer(Path(zip_path), version)
        except Exception as e:
            QMessageBox.critical(self, "Update", f"មិនអាចចាប់ផ្ដើមការដំឡើងបានទេ:\n{e}")
            return
        logger.info(f"Quitting to install update v{version}")
        QApplication.instance().quit()

    def _show_last_install_result(self):
        res = updater.pop_install_result()
        if not res:
            return
        if res.get("ok"):
            self.status_bar.showMessage(f"🎉 បាន Update ទៅ v{res.get('version')} ដោយជោគជ័យ!", 8000)
        else:
            QMessageBox.warning(
                self, "Update",
                f"Update ទៅ v{res.get('version')} មិនបានសម្រេច ហើយបានត្រឡប់ទៅកំណែចាស់វិញ។\n\n"
                f"មូលហេតុ: {res.get('error')}\n(មើល workspace/logs/update.log)"
            )

    def _sync_preview(self):
        """Frame shape + Watermark/Logo/Blur overlays on the preview follow the current settings"""
        self.video_preview.set_aspect_ratio_preview(self.post_processing_settings.get("aspect_ratio", "Original"))
        self.video_preview.set_overlay_settings(self.post_processing_settings)

    def on_media_count_changed(self, total: int):
        self.control_panel.update_video_counts(total, self.session_completed_count)

    def open_guide_dialog(self):
        dlg = GuideDialog(self)
        dlg.exec()

    def refresh_media_cards_metadata(self):
        """Syncs Preset, Voice, Echo % and BGM % tags onto all MediaBin video cards"""
        preset_name = self.post_processing_settings.get("preset_profile", "ORIGINAL")
        voice_data = self.top_bar.combo_tts.currentData() or "auto_detect"
        voice_map = {
            "auto_detect": "Auto Voice",
            "km-KH-PisethNeural": "Piseth",
            "km-KH-SreymomNeural": "Sreymom",
        }
        voice_label = voice_map.get(voice_data, "Auto Voice")
        echo_pct = int(float(self.post_processing_settings.get("echo_level", 0.15)) * 100)
        bgm_pct = int(float(self.post_processing_settings.get("bgm_volume", 0.30)) * 100)
        self.media_bin.update_cards_metadata(preset_name, voice_label, echo_pct, bgm_pct)

    def open_video_log_dialog(self, file_path: str):
        file_name = Path(file_path).name
        logs = self.video_logs.get(file_name, [])
        preset_name = str(self.post_processing_settings.get("preset_profile", "ORIGINAL")).upper()
        echo_pct = int(float(self.post_processing_settings.get("echo_level", 0.15)) * 100)
        bgm_pct = int(float(self.post_processing_settings.get("bgm_volume", 0.30)) * 100)
        meta = f"Preset: {preset_name}  •  Echo: {echo_pct}%  •  BGM: {bgm_pct}%"
        dlg = VideoLogDialog(file_path, log_lines=logs, meta_summary=meta, parent=self)
        dlg.exec()

    def on_batch_log_emitted(self, line: str):
        if line.startswith("[") and "] " in line:
            end_idx = line.find("] ")
            file_name = line[1:end_idx]
            self.video_logs.setdefault(file_name, []).append(line)

    def on_bgm_volume_changed(self, pct: int):
        self.post_processing_settings["bgm_volume"] = pct / 100.0

    def persist_all_presets(self):
        """Syncs all UI controls into post_processing_settings and persists to disk"""
        self.post_processing_settings.update(self.control_panel.collect_inline_settings())

        self.post_processing_settings["stt_engine"] = self.top_bar.combo_stt.currentData() or "whisper_local"
        self.post_processing_settings["whisper_model"] = self.top_bar.combo_whisper.currentData() or "turbo"
        self.post_processing_settings["translator_model"] = self.top_bar.combo_translator.currentData() or "gemini-3.8-flash-high"
        self.post_processing_settings["tts_voice"] = self.top_bar.combo_tts.currentData() or DEFAULT_VOICE
        self.post_processing_settings["recap_mode"] = self.top_bar.btn_recap.isChecked()

        if save_user_presets(self.post_processing_settings):
            self.control_panel.mark_preset_saved("✓ បានចងចាំស្រាប់")
        self._sync_preview()
        self.refresh_media_cards_metadata()

    def on_one_click_preset_selected(self, profile_name: str):
        """Applies TikTok / YouTube / Original 1-Click preset and auto-saves"""
        preset_patch = ONE_CLICK_PRESETS.get(profile_name)
        if not preset_patch:
            return
        self.post_processing_settings.update(preset_patch)
        self.control_panel.apply_saved_presets(self.post_processing_settings)
        self._sync_preview()
        self.persist_all_presets()

        desc_map = {
            "TikTok": "📱 Preset TikTok (9:16 Blur BG + Blur Mask + Subtitle)",
            "YouTube": "📺 Preset YouTube (16:9 Landscape + Subtitle + Cover)",
            "Original": "⚡ Preset Original (រក្សាទំហំដើម + Auto Dubbing)",
        }
        msg = desc_map.get(profile_name, f"Preset: {profile_name}")
        self.status_bar.showMessage(f"✅ {msg} — បានរក្សាទុកស្វ័យប្រវត្តិ!", 4500)
        logger.info(f"1-Click Preset applied & saved: {profile_name}")

    def on_reset_presets_requested(self):
        """Resets all user presets back to factory defaults and updates UI"""
        self.post_processing_settings = reset_user_presets()
        self.control_panel.apply_saved_presets(self.post_processing_settings)
        self.top_bar.apply_saved_presets(self.post_processing_settings)
        self._sync_preview()
        self.control_panel.mark_preset_saved("✓ បានចងចាំស្រាប់")
        self.status_bar.showMessage("↺ បានកំណត់ការកំណត់ទាំងអស់ត្រឡប់ទៅលំនាំដើមវិញ (Reset Complete)!", 4500)
        logger.info("User presets reset to factory defaults.")

    def on_manual_generate_thumbnail(self):
        """Generates 16:9 and 9:16 AI Thumbnails on-demand for the current video"""
        count = self.media_bin.list_widget.count()
        selected_item = self.media_bin.list_widget.currentItem()
        target_path = None
        if selected_item:
            target_path = selected_item.data(Qt.ItemDataRole.UserRole)
        elif count > 0:
            target_path = self.media_bin.list_widget.item(0).data(Qt.ItemDataRole.UserRole)

        if not target_path or not Path(target_path).exists():
            QMessageBox.warning(
                self, "AI Thumbnail Generator",
                "សូមបន្ថែម ឬជ្រើសរើសវីដេអូនៅក្នុង Media Bin ជាមុនសិន ដើម្បីបង្កើត Thumbnail!"
            )
            return

        vid_path = Path(target_path)
        root_out_dir = vid_path.parent / "H_Dubbed"
        thumb_out_dir = root_out_dir / "Thumbnails"
        thumb_out_dir.mkdir(parents=True, exist_ok=True)
        self.status_bar.showMessage(f"🖼️ កំពុងស្កេន និងបង្កើត Thumbnail សម្រាប់៖ {vid_path.name}...", 5000)

        from core.thumbnail_generator import ThumbnailGenerator
        try:
            tg = ThumbnailGenerator()
            title = self.post_processing_settings.get("thumbnail_title") or f"«រឿង {vid_path.stem}»"
            tag = self.post_processing_settings.get("thumbnail_tag", "🔥 រឿងពេញ HD")
            res = tg.generate_thumbnails(
                video_path=vid_path,
                title=title,
                output_dir=thumb_out_dir,
                tag_text=tag
            )
            self.last_output_dir = root_out_dir
            self.status_bar.showMessage(f"✅ បានបង្កើត Thumbnail 16:9 & 9:16 ជោគជ័យ៖ {res['thumb_16x9'].name}", 7000)
            QMessageBox.information(
                self, "AI Thumbnail រួចរាល់!",
                f"🎉 បានបង្កើតរូបភាព Cover ជោគជ័យ!\n\n"
                f"1. 📺 YouTube (16:9): {res['thumb_16x9'].name}\n"
                f"2. 📱 TikTok (9:16): {res['thumb_9x16'].name}\n\n"
                f"រក្សាទុកនៅ៖\n{thumb_out_dir}"
            )
        except Exception as e:
            logger.error(f"Manual thumbnail error: {e}", exc_info=True)
            QMessageBox.critical(self, "កំហុស Thumbnail", f"មិនអាចបង្កើត Thumbnail បានឡើយ៖ {e}")

    # Global window drag & drop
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
            self.media_bin.add_paths(paths)

    def on_video_selected(self, video_path: str):
        logger.info(f"Loaded video into preview: {video_path}")
        self.video_preview.load_video(video_path)
        self.status_bar.showMessage(f"កំពុងមើលវីដេអូ៖ {Path(video_path).name}", 4000)

    def on_start_dubbing_clicked(self):
        count = self.media_bin.list_widget.count()
        if count == 0:
            QMessageBox.warning(
                self, "H Dubbing", 
                "សូមបន្ថែមវីដេអូទៅកាន់ Media Bin ជាមុនសិន មុននឹងចាប់ផ្ដើម Auto Dubbing!"
            )
            return

        # Extract all video paths from Media Bin
        video_paths = []
        for i in range(count):
            item = self.media_bin.list_widget.item(i)
            path_str = item.data(Qt.ItemDataRole.UserRole)
            if path_str and Path(path_str).exists():
                video_paths.append(path_str)

        if not video_paths:
            QMessageBox.warning(self, "H Dubbing", "មិនមានឯកសារវីដេអូត្រឹមត្រូវនៅក្នុង Media Bin ទេ។")
            return

        # Read selected options from UI
        selected_model = self.top_bar.combo_translator.currentData() or "gemini-3.8-flash-high"
        stt_engine = self.top_bar.combo_stt.currentData() or "whisper_local"
        whisper_model = self.top_bar.combo_whisper.currentData() or "turbo"
        is_recap_mode = self.top_bar.btn_recap.isChecked()
        auto_merge = self.control_panel.check_auto_merge.isChecked()
        tts_voice = self.top_bar.combo_tts.currentData() or DEFAULT_VOICE
        split_pipeline = self.control_panel.is_split_pipeline_enabled()
        ai_concurrency = self.control_panel.get_ai_concurrency()
        render_concurrency = self.control_panel.get_render_concurrency()
        use_demucs = self.control_panel.is_demucs_enabled()
        merge_all_episodes = self.control_panel.is_merge_all_episodes_enabled()

        # Sync latest inline settings and reset card statuses before launching
        self.persist_all_presets()
        self.media_bin.reset_all_statuses()
        for vp in video_paths:
            self.video_logs[Path(vp).name] = []

        # Initialize Batch Manager with Split Pipeline QThreadPools
        self.batch_manager = BatchDubbingManager(
            ai_concurrency=ai_concurrency,
            render_concurrency=render_concurrency,
            split_pipeline=split_pipeline,
            parent=self
        )
        self.batch_manager.overall_progress.connect(self.on_batch_progress_update)
        self.batch_manager.log_emitted.connect(self.on_batch_log_emitted)
        self.batch_manager.video_started.connect(
            lambda fn: self.media_bin.set_video_status(fn, "កំពុងដំណើរការ AI/TTS...", "running")
        )
        self.batch_manager.video_pending_render.connect(
            lambda fn: self.media_bin.set_video_status(fn, "Pending Render (រង់ចាំ Render)", "pending_render")
        )
        self.batch_manager.video_progress_changed.connect(
            lambda fn, pct, msg: self.media_bin.set_video_status(
                fn, f"{pct}% • {msg}", "pending_render" if pct == 58 else "running"
            )
        )
        self.video_warnings = {}
        self.batch_manager.video_warnings.connect(self.on_video_warnings)
        self.batch_manager.speaker_review_requested.connect(self.on_speaker_review_requested)
        self.batch_manager.video_completed.connect(self.on_video_dubbed_completed)

        # Open Multithreaded Pipeline Progress Dialog
        dialog = PipelineDialog(self)
        dialog.attach_manager(self.batch_manager, video_paths)
        dialog.preview_requested.connect(self.on_video_selected)

        # Start batch processing across Split Pipeline pools
        self.batch_manager.start_batch(
            video_paths=video_paths,
            tts_voice=tts_voice,
            gemini_model=selected_model,
            whisper_model=whisper_model,
            auto_merge=auto_merge,
            post_processing=self.post_processing_settings,
            stt_engine=stt_engine,
            is_recap_mode=is_recap_mode,
            use_demucs=use_demucs,
            merge_all_episodes=merge_all_episodes
        )

        dialog.exec()

    def open_preset_dialog(self, source: str = ""):
        dialog = PostProcessingDialog(self.post_processing_settings, self)
        dialog.settings_saved.connect(self.on_preset_settings_saved)
        dialog.exec()

    def on_preset_settings_saved(self, new_settings: dict):
        self.post_processing_settings = new_settings
        self.control_panel.apply_saved_presets(self.post_processing_settings)
        self._sync_preview()
        self.persist_all_presets()
        ratio = new_settings.get("aspect_ratio", "Original")
        blur = "On" if new_settings.get("blur_mask") else "Off"
        wm = new_settings.get("watermark_text") or "Off"
        sub = "Burn" if new_settings.get("burn_subtitles") else "Off"
        bgm_pct = int(new_settings.get("bgm_volume", 0.30) * 100)
        thumb = "On" if new_settings.get("generate_thumbnail") else "Off"
        msg = f"Preset បានកំណត់ & រក្សាទុក៖ {ratio} | Blur: {blur} | WM: {wm} | Sub: {sub} | BGM: {bgm_pct}% | Thumb: {thumb}"
        self.status_bar.showMessage(msg, 5000)
        logger.info(msg)

    def open_api_key_dialog(self):
        dialog = ApiKeyDialog(self)
        dialog.key_saved.connect(self.on_api_key_saved)
        dialog.exec()

    def on_api_key_saved(self, key: str):
        self.top_bar.update_api_key_status()
        self.status_bar.showMessage("✅ បានរក្សាទុក Gemini API Key ជោគជ័យ!", 4000)

    def on_batch_progress_update(self, percent: int, status_text: str):
        self.status_bar.showMessage(f"⚡ Concurrency Workers: {status_text}", 3000)

    # ---- Speaker review (one dialog at a time; AI workers wait on ctx.speaker_review_event) ----
    def on_speaker_review_requested(self, ctx):
        if not hasattr(self, "_speaker_queue"):
            self._speaker_queue, self._speaker_dialog = [], None
        self._speaker_queue.append(ctx)
        self._show_next_speaker_review()

    def _show_next_speaker_review(self):
        if getattr(self, "_speaker_dialog", None) is not None:
            return
        while self._speaker_queue:
            ctx = self._speaker_queue.pop(0)
            if ctx.is_cancelled:
                if ctx.speaker_review_event:
                    ctx.speaker_review_event.set()
                continue
            dlg = SpeakerReviewDialog(ctx, self)
            self._speaker_dialog = dlg
            dlg.finished.connect(lambda _r, d=dlg, c=ctx: self._on_speaker_review_done(d, c))
            dlg.show()  # not modal: Stop/Cancel in the main window stays usable
            dlg.raise_()
            dlg.activateWindow()
            return

    def _on_speaker_review_done(self, dlg, ctx):
        ctx.speaker_review_result = dict(dlg.result_map) or None
        ctx.speaker_review_names = dict(dlg.names) if dlg.result_map else None
        if ctx.speaker_review_event:
            ctx.speaker_review_event.set()
        self._speaker_dialog = None
        dlg.deleteLater()
        self._show_next_speaker_review()

    def on_video_warnings(self, file_name: str, warnings: list):
        self.video_warnings[file_name] = list(warnings)

    def on_video_dubbed_completed(self, file_name: str, success: bool, output_path: str):
        warns = self.video_warnings.get(file_name, [])
        tip = ("⚠️ ការព្រមាន:\n• " + "\n• ".join(warns)) if warns else ""
        if success and warns:
            self.media_bin.set_video_status(
                file_name, f"⚠️ រួចរាល់ • {len(warns)} ការព្រមាន", "done_warn", tooltip=tip
            )
            self.session_completed_count += 1
            self.control_panel.update_video_counts(self.media_bin.list_widget.count(), self.session_completed_count)
        elif success:
            self.media_bin.set_video_status(file_name, "✅ រួចរាល់ (100%)", "done")
            self.session_completed_count += 1
            self.control_panel.update_video_counts(self.media_bin.list_widget.count(), self.session_completed_count)
        else:
            self.media_bin.set_video_status(file_name, "❌ បរាជ័យ (Failed) — មើល Log", "failed", tooltip=tip)
        if success and output_path and Path(output_path).exists():
            path_obj = Path(output_path)
            self.last_output_dir = (
                path_obj.parent.parent
                if path_obj.parent.name in ("Videos", "Subtitles", "Thumbnails")
                else path_obj.parent
            )
            # Only auto-add & trigger QMediaPlayer hardware decode when batch is small (prevents decoder overload on 50-200+ batches)
            total_in_batch = getattr(self.batch_manager, "total_videos", 0) or 0
            if total_in_batch <= 5:
                self.media_bin.add_single_video(path_obj)
                self.on_video_selected(str(path_obj))
            self.status_bar.showMessage(f"🎉 បានផ្គុំវីដេអូ និងសំឡេងសម្រេច៖ {path_obj.name}", 6000)

    def open_output_directory(self):
        target = self.last_output_dir if (self.last_output_dir and self.last_output_dir.exists()) else OUTPUT_DIR
        target.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(f'explorer "{os.path.normpath(target)}"')

    # ---- background image ----------------------------------------------------------------------
    def _bg(self) -> BackgroundPainter:
        if not hasattr(self, "_bg_painter"):
            self._bg_painter = BackgroundPainter()
        return self._bg_painter

    def paintEvent(self, event):
        p = QPainter(self)
        drawn = self._bg().paint(p, self.rect())
        p.end()
        if not drawn:
            super().paintEvent(event)

    def _apply_background(self, cfg: dict):
        was = self._bg().active
        self._bg().set_config(cfg)
        if self._bg().active != was:
            self.load_stylesheet()  # panels see-through only while a picture is shown
        self.update()

    def open_background_dialog(self):
        dlg = BackgroundDialog(self._bg().cfg, self)
        dlg.preview.connect(self._apply_background)
        if dlg.exec() == BackgroundDialog.DialogCode.Accepted:
            self._apply_background(dlg.cfg)
            try:
                save_bg_config(dlg.cfg)
            except Exception as e:
                logger.warning(f"Could not save background: {e}")
            self.status_bar.showMessage("🖼 បានរក្សាទុកផ្ទៃខាងក្រោយ", 4000)

    def load_stylesheet(self, theme_key: str = None):
        theme = theme_key or load_saved_theme()
        try:
            qss = get_theme_stylesheet(theme, translucent=self._bg().active)
            app = QApplication.instance()
            if app:
                app.setStyleSheet(qss)
            else:
                self.setStyleSheet(qss)
        except Exception as e:
            logger.error(f"Error loading theme stylesheet: {e}")

    def apply_theme(self, theme_key: str):
        save_theme_preference(theme_key)
        self.load_stylesheet(theme_key)
        theme_name = THEMES.get(theme_key, {}).get("name", theme_key)
        self.status_bar.showMessage(f"🎨 Theme បានផ្លាស់ប្ដូរទៅជា៖ {theme_name}", 4000)
        logger.info(f"Theme switched to: {theme_key} ({theme_name})")
