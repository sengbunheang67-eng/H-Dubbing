"""
Auto Dubbing Pipeline Worker (QThread)
Orchestrates the 5 automated dubbing steps:
1. Extract Audio (FFmpeg)
2. Vocal Separation (Demucs)
3. Transcribe (Whisper STT -> original.srt)
4. Translate (Gemini API -> khmer.srt)
5. TTS & Audio Sync (Edge-TTS + FFmpeg -> output_dubbed.mp4)
"""
import time
import shutil
from pathlib import Path
from PyQt6.QtCore import QThread, pyqtSignal

from core.video_processor import VideoProcessor
from core.separator import AudioSeparator
from core.transcriber import AudioTranscriber
from core.translator import ContentTranslator
from core.tts_engine import TTSEngine
from core.thumbnail_generator import ThumbnailGenerator
from config.settings import TEMP_DIR, OUTPUT_DIR
from utils.logger import setup_logger

logger = setup_logger("DubbingPipeline")

class DubbingPipelineWorker(QThread):
    # Signals to communicate with UI
    step_started = pyqtSignal(int, str)       # step_idx (1-5), step_name
    step_finished = pyqtSignal(int, str)      # step_idx (1-5), message
    progress_updated = pyqtSignal(int, str)   # progress percentage (0-100), status_text
    log_message = pyqtSignal(str)             # raw log line for UI console
    pipeline_finished = pyqtSignal(bool, str, dict) # success, output_path, details

    def __init__(
        self, 
        video_paths: list, 
        tts_voice: str = "auto_detect",
        gemini_model: str = "gemini-1.5-flash",
        whisper_model: str = "base",
        auto_merge: bool = True,
        bgm_volume: float = 0.30,
        vocal_volume: float = 1.50,
        parent=None
    ):
        super().__init__(parent)
        self.video_paths = [Path(p) for p in video_paths]
        self.tts_voice = tts_voice
        self.gemini_model = gemini_model
        self.whisper_model = whisper_model
        self.auto_merge = auto_merge
        self.bgm_volume = bgm_volume
        self.vocal_volume = vocal_volume
        self.is_cancelled = False

        # Initialize engines
        self.video_processor = VideoProcessor()
        self.separator = AudioSeparator()
        self.transcriber = AudioTranscriber(model_size=self.whisper_model)
        self.translator = ContentTranslator(model_name=self.gemini_model)
        self.tts_engine = TTSEngine(voice=self.tts_voice)
        self.thumb_gen = ThumbnailGenerator()

    def cancel(self):
        """Cancels pipeline execution cleanly"""
        self.is_cancelled = True
        self.log("⚠️ Pipeline cancellation requested by user...")

    def log(self, text: str):
        logger.info(text)
        self.log_message.emit(text)

    def run(self):
        total_videos = len(self.video_paths)
        self.log(f"🚀 ចាប់ផ្តើមដំណើរការ Auto Dubbing សម្រាប់ {total_videos} វីដេអូ...")

        last_output_video = None
        stats = {"completed": 0, "failed": 0}

        for vid_idx, video_path in enumerate(self.video_paths, start=1):
            if self.is_cancelled:
                self.log("Pipeline ត្រូវបានបោះបង់ (Cancelled).")
                break

            try:
                self.log(f"\n==========================================")
                self.log(f"📹 កំពុងដំណើរការវីដេអូ [{vid_idx}/{total_videos}]: {video_path.name}")
                self.log(f"==========================================")

                # Set up working directory for this video
                from core.batch_manager import make_work_dir_name
                video_work_dir = TEMP_DIR / make_work_dir_name(video_path)
                video_work_dir.mkdir(parents=True, exist_ok=True)

                # -------------------------------------------------------------
                # STEP 1: Extract Audio (10% - 20%)
                # -------------------------------------------------------------
                self.step_started.emit(1, "ទាញយកសំឡេងចេញពីវីដេអូដើម (Extract Audio)")
                self.progress_updated.emit(10, "កំពុងទាញយកសំឡេងពីវីដេអូ...")
                self.log("[Step 1/5] Extracting audio track (video.mp4 -> audio.wav)...")

                extracted_audio = video_work_dir / "audio.wav"
                self.video_processor.extract_audio(video_path, extracted_audio)
                total_duration = self.video_processor.get_media_duration(video_path)
                
                self.step_finished.emit(1, f"បានទាញយកសំឡេងជោគជ័យ (Duration: {total_duration:.1f}s)")
                self.progress_updated.emit(20, "បានទាញយកសំឡេងរួចរាល់")

                if self.is_cancelled:
                    break

                # -------------------------------------------------------------
                # STEP 2: Vocal Separation (Demucs) (20% - 40%)
                # -------------------------------------------------------------
                self.step_started.emit(2, "បំបែកសំឡេងមនុស្ស និងភ្លេង Background (Demucs)")
                self.progress_updated.emit(25, "កំពុងផ្តាច់សំឡេងនិយាយចេញពីភ្លេង...")
                self.log("[Step 2/5] Running Demucs separation (vocals.wav & no_vocals.wav)...")

                stems = self.separator.separate_vocals(extracted_audio, video_work_dir)
                vocals_path = stems["vocals"]
                bgm_path = stems["background"]

                self.step_finished.emit(2, "បានបំបែកសំឡេង និងភ្លេងជោគជ័យ")
                self.progress_updated.emit(40, "បានបំបែកសំឡេងរួចរាល់")

                if self.is_cancelled:
                    break

                # -------------------------------------------------------------
                # STEP 3: Transcribe (Whisper STT) (40% - 60%)
                # -------------------------------------------------------------
                self.step_started.emit(3, "បម្លែងសំឡេងទៅជាអក្សរ និងម៉ោង (Whisper STT)")
                self.progress_updated.emit(45, "កំពុងបម្លែងសំឡេងទៅជាអក្សរ (STT)...")
                self.log(f"[Step 3/5] Transcribing vocals using Whisper ({self.whisper_model})...")

                original_srt = video_work_dir / "original.srt"
                segments = self.transcriber.transcribe(vocals_path, srt_output_path=original_srt)
                self.log(f"បានរកឃើញចំនួន {len(segments)} ឃ្លា (Subtitle Segments).")

                # Analyze real actor voice pitch (Male vs Female) on separated vocals before translation
                try:
                    from core.voice_gender_detector import VoiceGenderDetector
                    VoiceGenderDetector().analyze_segments(vocals_path, segments)
                    m_cnt = sum(1 for s in segments if s.get("acoustic_gender") == "male")
                    f_cnt = sum(1 for s in segments if s.get("acoustic_gender") == "female")
                    self.log(f"🎭 [Voice Pitch AI] វិភាគសំឡេងតួអង្គពិត៖ ប្រុស {m_cnt} ឃ្លា | ស្រី {f_cnt} ឃ្លា")
                except Exception as vg_err:
                    self.log(f"⚠️ Voice gender analysis skipped: {vg_err}")

                self.step_finished.emit(3, f"បានបម្លែងអក្សរជោគជ័យ ({len(segments)} ឃ្លា)")
                self.progress_updated.emit(60, "បានបម្លែងអក្សររួចរាល់")

                if self.is_cancelled:
                    break

                # -------------------------------------------------------------
                # STEP 4: Translate (Gemini API) (60% - 80%)
                # -------------------------------------------------------------
                self.step_started.emit(4, "បកប្រែជាភាសាខ្មែរ រក្សាទម្រង់ម៉ោង (Gemini API)")
                self.progress_updated.emit(65, "កំពុងបកប្រែជាភាសាខ្មែរតាមរយៈ AI...")
                self.log(f"[Step 4/5] Translating to Khmer using {self.gemini_model}...")

                khmer_srt = video_work_dir / "khmer.srt"
                translated_segments = self.translator.translate_segments(
                    segments, target_lang="km", khmer_srt_path=khmer_srt
                )

                self.step_finished.emit(4, "បានបកប្រែជាភាសាខ្មែរជោគជ័យ (khmer.srt)")
                self.progress_updated.emit(80, "បានបកប្រែរួចរាល់")

                if self.is_cancelled:
                    break

                # -------------------------------------------------------------
                # STEP 5: TTS & Audio Sync (Edge-TTS + FFmpeg) (80% - 100%)
                # -------------------------------------------------------------
                self.step_started.emit(5, "បង្កើតសំឡេងខ្មែរ & Sync វីដេអូ (Edge-TTS + FFmpeg)")
                self.progress_updated.emit(85, f"កំពុងបង្កើតសំឡេងខ្មែរ ({self.tts_voice})...")
                self.log(f"[Step 5/5] Generating Khmer speech using Edge-TTS ({self.tts_voice})...")

                dubbed_vocals_path = video_work_dir / "dubbed_vocals.wav"
                tts_temp_dir = video_work_dir / "tts_snippets"
                
                self.tts_engine.generate_dubbed_vocal_track(
                    translated_segments, total_duration, dubbed_vocals_path, tts_temp_dir
                )

                self.progress_updated.emit(92, "កំពុងបញ្ចូលសំឡេងជាមួយភ្លេង និងវីដេអូដើម...")
                self.log("[Step 5/5] Mixing dubbed vocals with BGM and muxing with video...")

                # Create separated output folders inside the movie's source directory
                source_output_dir = video_path.parent / "H_Dubbed"
                videos_dir = source_output_dir / "Videos"
                subtitles_dir = source_output_dir / "Subtitles"
                thumbnails_dir = source_output_dir / "Thumbnails"
                for d in (source_output_dir, videos_dir, subtitles_dir, thumbnails_dir):
                    d.mkdir(parents=True, exist_ok=True)

                # Copy subtitles to dedicated Subtitles folder
                try:
                    if khmer_srt.exists():
                        from core.video_processor import write_clean_srt
                        write_clean_srt(khmer_srt, subtitles_dir / f"{video_path.stem}_khmer.srt")
                    if original_srt.exists():
                        shutil.copy2(original_srt, subtitles_dir / f"{video_path.stem}_original.srt")
                except Exception as srt_err:
                    self.log(f"⚠️ ចម្លង SRT មិនបានសម្រេច៖ {srt_err}")

                output_video_path = videos_dir / f"{video_path.stem}_dubbed.mp4"
                self.video_processor.mix_and_merge(
                    video_path=video_path,
                    dubbed_vocals_path=dubbed_vocals_path,
                    bgm_path=bgm_path,
                    output_video_path=output_video_path,
                    vocal_volume=self.vocal_volume,
                    bgm_volume=self.bgm_volume
                )

                # Generate AI Thumbnails into dedicated Thumbnails folder
                try:
                    self.log("🖼️ [AI Thumbnail] កំពុងស្កេនចាប់ប្លង់ស្អាត និងបង្កើតរូបភាព Cover 16:9 & 9:16...")
                    thumb_res = self.thumb_gen.generate_thumbnails(
                        video_path=video_path,
                        title=f"«រឿង {video_path.stem}»",
                        output_dir=thumbnails_dir
                    )
                    self.log(f"🖼️ [YouTube 16:9] បានបង្កើត Thumbnail៖ {thumb_res['thumb_16x9'].name}")
                    self.log(f"📱 [TikTok 9:16] បានបង្កើត Cover៖ {thumb_res['thumb_9x16'].name}")
                except Exception as th_err:
                    self.log(f"⚠️ Thumbnail generation notice: {th_err}")

                self.step_finished.emit(5, "បានផលិតវីដេអូ Dubbing សម្រេច!")
                self.progress_updated.emit(100, "ផលិតវីដេអូសម្រេច ១០០%")
                self.log(f"🎉 វីដេអូសម្រេចត្រូវបានរក្សាទុកនៅ៖ {output_video_path}")

                last_output_video = str(output_video_path)
                stats["completed"] += 1

            except Exception as e:
                logger.error(f"Error processing {video_path.name}: {e}", exc_info=True)
                self.log(f"❌ កំហុសឆ្គង៖ {e}")
                stats["failed"] += 1

        success = (stats["completed"] > 0)
        self.pipeline_finished.emit(success, last_output_video or "", stats)
