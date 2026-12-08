"""
Multithreaded Split-Pipeline Batch Dubbing Manager
Features:
- Split Pipeline Architecture (Two independent QThreadPools):
  1. AI & TTS Pool (1 - 20 Workers): Audio Extract -> Whisper/Cloud STT -> AI Translate -> Recap -> Edge-TTS
     * Runs lightweight network/API & STT tasks quickly; once TTS finishes, immediately moves to the next video!
  2. Render & Remove Vocal Pool (1 - 4 Workers, Recommended: 1): Demucs Vocal Separation -> FFmpeg Mux -> AI Thumbnail
     * Caps heavy GPU/RAM/CPU rendering at 1-2 jobs at a time to prevent PC freezes or OOM!
- Unified Pipeline Mode (fallback when Split Pipeline is disabled)
- Real-time queue telemetry, per-video progress tracking, and clean cancellation
"""
import time
import threading
import hashlib
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from core.video_processor import VideoProcessor, write_clean_srt
from core.separator import AudioSeparator
from core.transcriber import AudioTranscriber
from core.translator import ContentTranslator
from core.tts_engine import TTSEngine
from core.recap_generator import StoryRecapGenerator
from core.thumbnail_generator import ThumbnailGenerator
from core.voice_gender_detector import VoiceGenderDetector
from core import speaker_cluster
from config.settings import TEMP_DIR, NISAY_STT_MODELS, NISAY_DEFAULT_MODEL
from utils.logger import setup_logger

logger = setup_logger("BatchManager")


@dataclass
class VideoJobContext:
    """Shared context passed from Stage 1 (AI & TTS) to Stage 2 (Render & Demucs)"""
    video_path: Path
    file_name: str
    tts_voice: str = "auto_detect"
    gemini_model: str = NISAY_DEFAULT_MODEL
    whisper_model: str = "base"
    auto_merge: bool = True
    post_processing: dict = field(default_factory=dict)
    stt_engine: str = "whisper_local"
    is_recap_mode: bool = False
    use_demucs: bool = True

    # Populated during Stage 1
    video_work_dir: Path = None
    source_output_dir: Path = None
    videos_dir: Path = None
    subtitles_dir: Path = None
    thumbnails_dir: Path = None
    extracted_audio: Path = None
    total_duration: float = 0.0
    original_srt: Path = None
    khmer_srt: Path = None
    segments: list = field(default_factory=list)
    translated_segments: list = field(default_factory=list)
    recap: dict = None
    dubbed_vocals_path: Path = None
    stage: str = "queued"  # queued -> ai -> pending_render -> render -> done
    is_cancelled: bool = False
    vocals_path: Path = None          # Demucs vocals (STT listens to this when Demucs is on)
    bgm_path: Path = None             # Demucs background, reused by the render stage
    warnings: list = field(default_factory=list)  # user-facing quality warnings shown on the video card
    # Speakers (voice-prints): group lines per character, one male/female decision per character
    speaker_grouping: bool = True
    review_speakers: bool = False                  # pause before TTS so the user can check each character
    speaker_table: list = field(default_factory=list)
    speaker_samples: dict = field(default_factory=dict)
    speaker_review_event: object = None            # threading.Event set by the UI when the review is done
    speaker_review_result: dict = None             # {"A": "male", ...} chosen in the review dialog
    speaker_review_names: dict = None              # {"A": "នាងទី៦", ...} names typed in the review dialog
    speaker_memory: bool = True                    # remember characters across episodes of one series
    speaker_emb: object = None                     # per-line voice-prints (numpy array)
    speaker_known: dict = field(default_factory=dict)  # {"A": character from earlier episodes}

    def warnings_demucs_failed(self) -> bool:
        return any(w.startswith("Demucs បរាជ័យ") for w in self.warnings)


class VideoTaskSignals(QObject):
    """Signals for an individual video processing task"""
    started = pyqtSignal(str)                       # video_name
    ai_completed = pyqtSignal(object)               # VideoJobContext
    render_started = pyqtSignal(str)                # video_name
    step_changed = pyqtSignal(str, int, str)        # video_name, step_idx (1-5), step_description
    progress_updated = pyqtSignal(str, int, str)    # video_name, percent (0-100), status_msg
    log_emitted = pyqtSignal(str)                   # log_line
    finished = pyqtSignal(str, bool, str)           # video_name, success, output_path
    error = pyqtSignal(str, str)                    # video_name, error_message
    speaker_review = pyqtSignal(object)             # VideoJobContext waiting for the speaker review dialog


# Demucs is GPU/CPU heavy. It now runs in the AI stage (so Whisper hears clean vocals), but never more
# copies at once than the user's "Render (Demucs)" setting. Sized in BatchDubbingManager.start_batch.
_DEMUCS_GATE = threading.BoundedSemaphore(1)


def _set_demucs_gate(n: int):
    global _DEMUCS_GATE
    _DEMUCS_GATE = threading.BoundedSemaphore(max(1, int(n)))


def _run_demucs(ctx: "VideoJobContext", log_fn):
    """Separates vocals/background once per job and stores them on ctx (no-op if already done)."""
    if ctx.bgm_path and Path(ctx.bgm_path).exists():
        return
    with _DEMUCS_GATE:
        if ctx.is_cancelled:
            return
        stems = AudioSeparator().separate_vocals(ctx.extracted_audio, ctx.video_work_dir)
    ctx.vocals_path = stems.get("vocals")
    ctx.bgm_path = stems.get("background")
    if stems.get("fallback"):
        # Same behaviour as before: original mix is used as background, but STT gets no "clean" vocals
        ctx.vocals_path = None
        msg = "Demucs បរាជ័យ — ភ្លេងខាងក្រោយនៅមានសំឡេងតួអង្គដើមលាយ"
        ctx.warnings.append(msg)
        log_fn(f"⚠️ {msg}")


def make_work_dir_name(video_path: Path) -> str:
    """
    Temp folder name unique per source file: '<stem>_<8-char hash of full path>'.
    Two videos named e.g. S01E001.mp4 in different folders no longer share (and overwrite) one temp dir.
    """
    try:
        full = str(Path(video_path).resolve()).lower()
    except Exception:
        full = str(video_path).lower()
    digest = hashlib.sha1(full.encode("utf-8", errors="ignore")).hexdigest()[:8]
    return f"{Path(video_path).stem}_{digest}"


def cleanup_work_dir(ctx: "VideoJobContext", log_fn=None):
    """Deletes a job's intermediate temp folder (audio/stems/TTS snippets); safe to call repeatedly."""
    work_dir = getattr(ctx, "video_work_dir", None)
    if not work_dir:
        return
    try:
        if Path(work_dir).exists():
            shutil.rmtree(work_dir, ignore_errors=True)
            if log_fn:
                log_fn("🧹 បានសម្អាតឯកសារបណ្ដោះអាសន្ន (Temp)")
    except Exception:
        pass


def purge_stale_temp_dirs(max_age_hours: float = 24.0) -> tuple:
    """
    Removes leftover job folders in workspace/temp that were not touched for max_age_hours
    (left behind by failed / cancelled / crashed runs). Returns (folders_removed, bytes_freed).
    Only called at app start-up, when no batch is running.
    """
    removed, freed = 0, 0
    if not TEMP_DIR.exists():
        return removed, freed
    cutoff = time.time() - max_age_hours * 3600
    for d in TEMP_DIR.iterdir():
        try:
            if not d.is_dir() or d.stat().st_mtime > cutoff:
                continue
            size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            shutil.rmtree(d, ignore_errors=True)
            if not d.exists():
                removed += 1
                freed += size
        except Exception as e:
            logger.warning(f"Temp purge skipped {d.name}: {e}")
    if removed:
        logger.info(f"🧹 Purged {removed} stale temp folders ({freed / (1024 ** 3):.2f} GB) from {TEMP_DIR}")
    return removed, freed


def _run_ai_stage(ctx: VideoJobContext, signals: VideoTaskSignals, log_fn) -> bool:
    """
    Executes Stage 1 (AI & TTS):
    1. Extract Audio (FFmpeg)
    2. Transcribe (Whisper / Nisay Cloud)
    3. Translate (Nisay AI / Gemini) + Recap Mode + Copy SRTs
    4. Generate Dubbed Vocals (Edge-TTS)
    Returns True if ready for Stage 2, False if cancelled.
    """
    if ctx.is_cancelled:
        return False

    video_processor = VideoProcessor()
    transcriber = AudioTranscriber(model_size=ctx.whisper_model, engine=ctx.stt_engine)
    translator = ContentTranslator(model_name=ctx.gemini_model)
    tts_engine = TTSEngine(voice=ctx.tts_voice)
    recap_gen = StoryRecapGenerator(model_name=ctx.gemini_model)

    ctx.video_work_dir = TEMP_DIR / make_work_dir_name(ctx.video_path)
    ctx.video_work_dir.mkdir(parents=True, exist_ok=True)
    ctx.source_output_dir = ctx.video_path.parent / "H_Dubbed"
    ctx.videos_dir = ctx.source_output_dir / "Videos"
    ctx.subtitles_dir = ctx.source_output_dir / "Subtitles"
    ctx.thumbnails_dir = ctx.source_output_dir / "Thumbnails"
    for d in (ctx.source_output_dir, ctx.videos_dir, ctx.subtitles_dir, ctx.thumbnails_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Extract Audio (5% -> 15%)
    if ctx.is_cancelled:
        return False
    signals.step_changed.emit(ctx.file_name, 1, "[AI] ទាញយកសំឡេងពីវីដេអូ...")
    signals.progress_updated.emit(ctx.file_name, 8, "ជំហាន ១៖ កំពុងទាញយកសំឡេង (Extract Audio)...")
    log_fn("ជំហានទី ១ [AI Stage]៖ កំពុងទាញយកសំឡេង audio.wav...")

    ctx.extracted_audio = ctx.video_work_dir / "audio.wav"
    video_processor.extract_audio(ctx.video_path, ctx.extracted_audio)
    ctx.total_duration = video_processor.get_media_duration(ctx.video_path)
    signals.progress_updated.emit(ctx.file_name, 15, "បានទាញយកសំឡេងរួចរាល់")

    # 1b. Demucs BEFORE speech-to-text so Whisper hears dialogue without music (15% -> 22%)
    if ctx.use_demucs:
        if ctx.is_cancelled:
            return False
        signals.step_changed.emit(ctx.file_name, 1, "[AI] បំបែកភ្លេង Demucs...")
        signals.progress_updated.emit(ctx.file_name, 17, "កំពុងផ្តាច់សំឡេងនិយាយចេញពីភ្លេង (Demucs)...")
        log_fn("ជំហានទី ១b [AI Stage]៖ Demucs បំបែកសំឡេងនិយាយ ដើម្បីឲ្យ STT ស្ដាប់បានច្បាស់...")
        _run_demucs(ctx, log_fn)
        signals.progress_updated.emit(ctx.file_name, 22, "បានបំបែកភ្លេងរួចរាល់")

    stt_audio = ctx.vocals_path if (ctx.vocals_path and Path(ctx.vocals_path).exists()) else ctx.extracted_audio

    # 2. Transcribe (22% -> 35%)
    if ctx.is_cancelled:
        return False
    stt_title = "Nisay Cloud STT" if ctx.stt_engine in NISAY_STT_MODELS else f"Local Whisper {ctx.whisper_model}"
    signals.step_changed.emit(ctx.file_name, 2, f"[AI] បម្លែងសំឡេង ({stt_title})...")
    signals.progress_updated.emit(ctx.file_name, 20, f"ជំហាន ២៖ កំពុងបម្លែងសំឡេង ({stt_title})...")
    log_fn(f"ជំហានទី ២ [AI Stage]៖ កំពុងបម្លែងសំឡេង ({stt_title})...")

    ctx.original_srt = ctx.video_work_dir / "original.srt"
    ctx.segments = transcriber.transcribe(
        stt_audio, srt_output_path=ctx.original_srt, prefer_engine=ctx.stt_engine
    )
    log_fn(f"បានរកឃើញចំនួន {len(ctx.segments)} ឃ្លា (Subtitle Segments) — ស្ដាប់ពី "
           f"{'សំឡេងនិយាយសុទ្ធ (Demucs)' if stt_audio != ctx.extracted_audio else 'សំឡេងដើម'}.")
    if not ctx.segments:
        msg = "STT រកមិនឃើញការនិយាយសោះ — វីដេអូនឹងគ្មានសំឡេងខ្មែរ"
        ctx.warnings.append(msg)
        log_fn(f"⚠️ {msg}")
    signals.progress_updated.emit(ctx.file_name, 35, f"បានបម្លែងអក្សរជោគជ័យ ({len(ctx.segments)} ឃ្លា)")

    # 2b. Acoustic Male/Female Voice Pitch Detection from Real Audio
    try:
        VoiceGenderDetector().analyze_segments(stt_audio, ctx.segments)
        m_cnt = sum(1 for s in ctx.segments if s.get("acoustic_gender") == "male")
        f_cnt = sum(1 for s in ctx.segments if s.get("acoustic_gender") == "female")
        log_fn(f"🎭 [Voice Pitch AI] វិភាគសំឡេងតួអង្គពិត៖ ប្រុស {m_cnt} ឃ្លា | ស្រី {f_cnt} ឃ្លា")
    except Exception as vg_err:
        log_fn(f"⚠️ Voice gender audio analysis skipped: {vg_err}")

    # 2b+. Gendered self-references in the original text (老子 = man, 老娘 = woman ...)
    try:
        n_kw = speaker_cluster.tag_keyword_genders(ctx.segments)
        if n_kw:
            log_fn(f"🔤 រកឃើញពាក្យហៅខ្លួនឯង (老子/老娘...) {n_kw} ឃ្លា — ប្រើកំណត់ ប្រុស/ស្រី")
    except Exception:
        pass

    # 2c. Who is speaking: voice-print every line and group lines by character
    if ctx.speaker_grouping and ctx.segments and not ctx.is_cancelled:
        signals.progress_updated.emit(ctx.file_name, 36, "កំពុងស្គាល់សំឡេងតួអង្គ (Voice-print)...")
        try:
            emb = speaker_cluster.extract_embeddings(stt_audio, ctx.segments, ctx.video_work_dir)
            ctx.speaker_emb = emb
            n_spk = speaker_cluster.assign_speakers(ctx.segments, emb)
            if n_spk:
                grouped = sum(1 for s in ctx.segments if s.get("speaker"))
                log_fn(f"👥 [Voice-print] រកឃើញតួអង្គ {n_spk} នាក់ ({grouped}/{len(ctx.segments)} ឃ្លា)")
                _pre_speaker_genders(ctx, log_fn)
            else:
                log_fn("ℹ️ [Voice-print] មិនអាចចែកតួអង្គបាន — ប្រើការសម្រេច ប្រុស/ស្រី ម្ដងមួយឃ្លា")
        except Exception as sp_err:
            log_fn(f"⚠️ [Voice-print] រំលង៖ {sp_err}")

    # 3. Translate + Recap Mode (35% -> 48%)
    if ctx.is_cancelled:
        return False
    signals.step_changed.emit(ctx.file_name, 3, f"[AI] បកប្រែជាភាសាខ្មែរ ({ctx.gemini_model})...")
    signals.progress_updated.emit(ctx.file_name, 38, "ជំហាន ៣៖ កំពុងបកប្រែជាភាសាខ្មែរ...")
    log_fn(f"ជំហានទី ៣ [AI Stage]៖ កំពុងបកប្រែជាភាសាខ្មែរតាមរយៈ {ctx.gemini_model}...")

    ctx.khmer_srt = ctx.video_work_dir / "khmer.srt"
    ctx.translated_segments = translator.translate_segments(
        ctx.segments, target_lang="km", khmer_srt_path=ctx.khmer_srt
    )
    engine_used = getattr(translator, "last_engine", "")
    khmer_ratio = float(getattr(translator, "last_khmer_ratio", 1.0) or 0.0)
    if ctx.segments and khmer_ratio < 0.5:
        # Khmer voices cannot read Chinese: rendering now would give a video with no speech
        raise RuntimeError(
            f"បកប្រែបរាជ័យ (បានខ្មែរតែ {int(khmer_ratio * 100)}%) — Server AI បកប្រែប្រហែលរវល់/អស់ Token។ "
            "សូមរង់ចាំបន្តិច រួច Render ភាគនេះម្ដងទៀត")
    if ctx.segments and engine_used == "deep-translator":
        msg = "AI បកប្រែ (Nisay/Gemini) បរាជ័យ — បានប្រើ Deep Translator ជំនួស (គុណភាពទាប)"
        ctx.warnings.append(msg)
        log_fn(f"⚠️ {msg}")
    if ctx.segments and khmer_ratio < 0.8:
        msg = f"មានតែ {int(khmer_ratio * 100)}% នៃឃ្លា ដែលបកប្រែជាខ្មែរ"
        ctx.warnings.append(msg)
        log_fn(f"⚠️ {msg}")

    # 3b. One male/female decision per character (+ optional review by the user)
    if any(s.get("speaker") for s in ctx.translated_segments or []):
        _apply_speaker_genders(ctx, signals, log_fn, stt_audio, translator)
        if ctx.is_cancelled:
            return False

    try:
        sub_dir = ctx.subtitles_dir or (ctx.source_output_dir / "Subtitles")
        sub_dir.mkdir(parents=True, exist_ok=True)
        if ctx.khmer_srt.exists():
            write_clean_srt(ctx.khmer_srt, sub_dir / f"{ctx.video_path.stem}_khmer.srt")  # no [ប្រុស]/[ស្រី]
        if ctx.original_srt.exists():
            shutil.copy2(ctx.original_srt, sub_dir / f"{ctx.video_path.stem}_original.srt")
    except Exception as srt_err:
        log_fn(f"⚠️ ចម្លង SRT មិនបានសម្រេច៖ {srt_err}")

    if ctx.is_recap_mode:
        try:
            log_fn("🎬 [Recap Mode] កំពុងបង្កើតចំណងជើង និងសេចក្តីសង្ខេបដោយ Nisay AI...")
            sub_dir = ctx.subtitles_dir or (ctx.source_output_dir / "Subtitles")
            ctx.recap = recap_gen.generate_recap(
                ctx.translated_segments or ctx.segments, ctx.file_name, output_dir=sub_dir
            )
            log_fn(f"🎬 ចំណងជើងរឿងខ្មែរ៖ {ctx.recap.get('title')}")
        except Exception as e:
            log_fn(f"⚠️ Recap generation error: {e}")

    signals.progress_updated.emit(ctx.file_name, 48, "បានបកប្រែជាភាសាខ្មែររួចរាល់")

    # 4. Generate Khmer TTS (48% -> 58%)
    if ctx.is_cancelled:
        return False
    signals.step_changed.emit(ctx.file_name, 4, "[AI] បង្កើតសំឡេងខ្មែរ (Edge-TTS)...")
    signals.progress_updated.emit(ctx.file_name, 50, f"ជំហាន ៤៖ កំពុងបង្កើតសំឡេងខ្មែរ ({ctx.tts_voice})...")
    log_fn(f"ជំហានទី ៤ [AI Stage]៖ កំពុងបង្កើតសំឡេងខ្មែរ ({ctx.tts_voice})...")

    ctx.dubbed_vocals_path = ctx.video_work_dir / "dubbed_vocals.wav"
    tts_temp_dir = ctx.video_work_dir / "tts_snippets"
    tts_engine.generate_dubbed_vocal_track(
        ctx.translated_segments, ctx.total_duration, ctx.dubbed_vocals_path, tts_temp_dir
    )
    failed = list(getattr(tts_engine, "failed_segments", []) or [])
    if failed:
        shown = ", ".join(f"#{n}" for n in sorted(failed)[:8]) + (" ..." if len(failed) > 8 else "")
        msg = f"{len(failed)} ឃ្លាគ្មានសំឡេង (TTS បរាជ័យ: {shown})"
        ctx.warnings.append(msg)
        log_fn(f"⚠️ {msg}")

    signals.progress_updated.emit(ctx.file_name, 58, "ចប់ AI & TTS — រង់ចាំ Render Queue...")
    log_fn("✅ ចប់ដំណើរការ AI & TTS! កំពុងបញ្ជូនទៅ Render Queue...")
    return not ctx.is_cancelled


def _pre_speaker_genders(ctx: VideoJobContext, log_fn):
    """Before translation: decide each character's gender (pitch + 老子-words + memory) so the
    translator writes the right Khmer particles (បាទ / ចាស) and the TTS gets the right voice."""
    try:
        table = speaker_cluster.speaker_table(ctx.segments)
        known = {}
        if ctx.speaker_memory:
            cents = speaker_cluster.speaker_centroids(ctx.segments, ctx.speaker_emb)
            known = speaker_cluster.match_library(speaker_cluster.series_library_path(ctx.video_path), cents)
        for row in table:
            k = known.get(row["speaker"]) or {}
            g = k.get("gender") if k.get("confirmed") else (row["gender"] if row["sure"] else None)
            if g not in ("male", "female"):
                continue
            for i in row["lines"]:
                ctx.segments[i]["speaker_gender"] = g
    except Exception as e:
        log_fn(f"⚠️ [តួអង្គ] {e}")


def _apply_speaker_genders(ctx: VideoJobContext, signals: VideoTaskSignals, log_fn, audio_path, translator):
    segs = ctx.translated_segments
    known, lib_path, centroids = {}, None, {}
    try:
        centroids = speaker_cluster.speaker_centroids(segs, ctx.speaker_emb)
        if ctx.speaker_memory and centroids:
            lib_path = speaker_cluster.series_library_path(ctx.video_path)
            known = speaker_cluster.match_library(lib_path, centroids)
        ctx.speaker_known = known
        # 1st pass: what this episode says on its own
        table = speaker_cluster.speaker_table(segs)
        # memory: user-confirmed characters always; auto-learned ones only where this episode is unsure
        overrides = speaker_cluster.library_overrides(known)
        for row in table:
            k = known.get(row["speaker"])
            if k and row["speaker"] not in overrides and not row["sure"] and k.get("gender") in ("male", "female"):
                overrides[row["speaker"]] = k["gender"]
        ctx.speaker_table = speaker_cluster.decide_genders(segs, overrides)
        for row in ctx.speaker_table:
            if row["speaker"] in overrides:
                row["by_user"] = False
                row["from_memory"] = True
            if row["speaker"] in known:
                row["known"] = known[row["speaker"]]
        if known:
            log_fn(f"🧠 [ចងចាំតួអង្គ] ស្គាល់តួពីភាគមុន {len(known)} នាក់")
    except Exception as e:
        log_fn(f"⚠️ [តួអង្គ] រំលងការបោះឆ្នោត៖ {e}")
        return

    # Ask the user unless every character was already confirmed in an earlier episode
    all_confirmed = bool(ctx.speaker_table) and all(
        (row.get("known") or {}).get("confirmed") for row in ctx.speaker_table)
    names = {}
    if ctx.review_speakers and ctx.speaker_table and all_confirmed:
        log_fn("🧠 តួអង្គទាំងអស់ធ្លាប់បានពិនិត្យនៅភាគមុនរួច — មិនបាច់ឈប់សួរទៀត")
    elif ctx.review_speakers and ctx.speaker_table:
        try:
            ctx.speaker_samples = speaker_cluster.make_samples(audio_path, segs, ctx.speaker_table, ctx.video_work_dir)
        except Exception:
            ctx.speaker_samples = {}
        ctx.speaker_review_event = threading.Event()
        ctx.speaker_review_result = None
        ctx.speaker_review_names = None
        signals.progress_updated.emit(ctx.file_name, 47, "⏸ រង់ចាំអ្នកពិនិត្យតួអង្គ ប្រុស/ស្រី...")
        log_fn("👥 រង់ចាំអ្នកពិនិត្យតួអង្គ ប្រុស/ស្រី (ផ្ទាំង តួអង្គ)...")
        signals.speaker_review.emit(ctx)
        while not ctx.speaker_review_event.wait(0.3):
            if ctx.is_cancelled:
                return
        if ctx.speaker_review_result:
            ctx.speaker_table = speaker_cluster.decide_genders(segs, ctx.speaker_review_result)
            for row in ctx.speaker_table:
                if row["speaker"] in known:
                    row["known"] = known[row["speaker"]]
        names = ctx.speaker_review_names or {}

    for row in ctx.speaker_table:
        g = "👨 ប្រុស" if row["gender"] == "male" else "👩 ស្រី"
        how = ("អ្នកកំណត់" if row.get("by_user") else "ចាំពីភាគមុន" if row.get("from_memory")
               else "ច្បាស់" if row["sure"] else "មិនច្បាស់ — ទុកតាមឃ្លា")
        w = row.get("why") or {}
        if w and not row.get("by_user") and not row.get("from_memory"):
            how += (f" | សំឡេងទាប ~{int(row.get('low_hz') or 0)}Hz:{w.get('pitch', 0):+}"
                    f" ពាក្យ:{w.get('words', 0):+} ឃ្លា:{w.get('voice', 0):+} AI:{w.get('llm', 0):+}")
        nm = names.get(row["speaker"]) or (row.get("known") or {}).get("name") or ""
        log_fn(f"   តួ {row['speaker']}{' (' + nm + ')' if nm else ''}: {len(row['lines'])} ឃ្លា → {g} ({how})")
    changed = speaker_cluster.gender_changes(segs)
    if changed:
        log_fn(f"🎭 [តួអង្គ] បានកែ ប្រុស/ស្រី {changed} ឃ្លា ឲ្យត្រូវតាមតួអង្គ")
        try:
            translator.save_srt(segs, ctx.khmer_srt)  # keep the [ប្រុស]/[ស្រី] tags in step
        except Exception:
            pass

    if lib_path is not None:
        try:
            speaker_cluster.update_library(lib_path, ctx.speaker_table, centroids, known, names,
                                           episode=ctx.video_path.stem)
        except Exception as e:
            log_fn(f"⚠️ [ចងចាំតួអង្គ] រក្សាទុកមិនបាន៖ {e}")


def _run_render_stage(ctx: VideoJobContext, signals: VideoTaskSignals, log_fn) -> str:
    """
    Executes Stage 2 (Render & Remove Vocal):
    1. Demucs Vocal Separation (if enabled)
    2. FFmpeg Audio Mix + Video Merge + Post-Processing
    3. AI Thumbnail Generator (16:9 & 9:16)
    Returns final output path string.
    """
    if ctx.is_cancelled:
        return ""

    video_processor = VideoProcessor()
    thumb_gen = ThumbnailGenerator()

    # 5a. Background music: Demucs already ran in the AI stage; only run it here if that was skipped
    bgm_path = None
    if ctx.use_demucs:
        if not (ctx.bgm_path and Path(ctx.bgm_path).exists()) and not ctx.warnings_demucs_failed():
            signals.step_changed.emit(ctx.file_name, 5, "[Render] បំបែកភ្លេង Demucs...")
            signals.progress_updated.emit(ctx.file_name, 62, "កំពុងផ្តាច់សំឡេងដើមចេញពីភ្លេង (Demucs)...")
            log_fn("ជំហានទី ៥a [Render Stage]៖ កំពុងដំណើរការ Demucs ផ្តាច់សំឡេង (vocals & BGM)...")
            _run_demucs(ctx, log_fn)
        else:
            log_fn("ℹ️ ប្រើភ្លេង BGM ដែល Demucs បានបំបែករួច (មិនបាច់រត់ម្ដងទៀត)")
        bgm_path = ctx.bgm_path
        signals.progress_updated.emit(ctx.file_name, 78, "ភ្លេង BGM រួចរាល់")
    else:
        log_fn("ℹ️ Demucs ត្រូវបានបិទ៖ រំលងការបំបែកសំឡេង (ប្រើសំឡេងខ្មែរសុទ្ធ)")
        signals.progress_updated.emit(ctx.file_name, 78, "រំលង Demucs — កំពុងផ្គុំវីដេអូ...")

    if ctx.is_cancelled:
        return ""

    # 5b. Audio Mix & FFmpeg Video Merge (78% -> 94%)
    videos_dir = ctx.videos_dir or (ctx.source_output_dir / "Videos")
    videos_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir = ctx.thumbnails_dir or (ctx.source_output_dir / "Thumbnails")
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    if ctx.auto_merge:
        bgm_vol = float(ctx.post_processing.get("bgm_volume", 0.30))
        vocal_vol = float(ctx.post_processing.get("vocal_volume", 1.50))
        echo_pct = int(float(ctx.post_processing.get("echo_level", 0.0)) * 100)
        bgm_pct = int(bgm_vol * 100)
        vocal_pct = int(vocal_vol * 100)

        signals.step_changed.emit(ctx.file_name, 5, "[Render] កំពុងផ្គុំវីដេអូ (FFmpeg)...")
        signals.progress_updated.emit(ctx.file_name, 84, f"កំពុង Render FFmpeg (BGM: {bgm_pct}%, Echo: {echo_pct}%)...")
        log_fn(f"ជំហានទី ៥b [Render Stage]៖ កំពុងផ្គុំវីដេអូ និងសំឡេង (BGM={bgm_pct}%, Vocal={vocal_pct}%, Echo={echo_pct}%)...")

        output_video_path = videos_dir / f"{ctx.video_path.stem}_dubbed.mp4"
        video_processor.mix_and_merge(
            video_path=ctx.video_path,
            dubbed_vocals_path=ctx.dubbed_vocals_path,
            bgm_path=bgm_path,
            output_video_path=output_video_path,
            vocal_volume=vocal_vol,
            bgm_volume=bgm_vol,
            post_processing_options=ctx.post_processing,
            srt_path=ctx.khmer_srt
        )
        for w in getattr(video_processor, "last_warnings", []):
            log_fn(f"⚠️ {w}")
            ctx.warnings.append(w)
        final_output_target = str(output_video_path)
        log_fn(f"📁 វីដេអូសម្រេចបានរក្សាទុកនៅ៖ {output_video_path}")
    else:
        output_audio_path = videos_dir / f"{ctx.video_path.stem}_dubbed_vocals.wav"
        try:
            shutil.copy2(ctx.dubbed_vocals_path, output_audio_path)
        except Exception:
            output_audio_path = ctx.dubbed_vocals_path
        final_output_target = str(output_audio_path)
        log_fn(f"ℹ️ Auto Merge ត្រូវបានបិទ៖ រក្សាទុកតែឯកសារសំឡេងនៅ៖ {output_audio_path}")

    if ctx.is_cancelled:
        return ""

    # 5c. Generate AI Thumbnails (94% -> 100%)
    if ctx.post_processing.get("generate_thumbnail", True):
        try:
            signals.progress_updated.emit(ctx.file_name, 95, "កំពុងបង្កើត AI Thumbnail 16:9 & 9:16...")
            log_fn("🖼️ [AI Thumbnail] កំពុងស្កេនចាប់ប្លង់ស្អាត និងបង្កើតរូបភាព Cover 16:9 & 9:16...")
            custom_title = ctx.post_processing.get("thumbnail_title")
            if custom_title and custom_title.strip():
                thumb_title = custom_title.strip()
            elif ctx.recap and ctx.recap.get("title"):
                thumb_title = ctx.recap.get("title")
            else:
                thumb_title = f"«រឿង {ctx.video_path.stem}»"

            thumb_tag = ctx.post_processing.get("thumbnail_tag", "🔥 រឿងពេញ HD")
            thumb_res = thumb_gen.generate_thumbnails(
                video_path=ctx.video_path,
                title=thumb_title,
                output_dir=thumbs_dir,
                tag_text=thumb_tag
            )
            log_fn(f"🖼️ [YouTube 16:9] {thumb_res['thumb_16x9'].name} | [TikTok 9:16] {thumb_res['thumb_9x16'].name}")
        except Exception as th_err:
            log_fn(f"⚠️ Thumbnail generation notice: {th_err}")

    signals.step_changed.emit(ctx.file_name, 5, "សម្រេច ១០០%")
    signals.progress_updated.emit(ctx.file_name, 100, "សម្រេច ១០០%")

    # Free heavy intermediate temp files & memory for large (100+ episode) batches
    try:
        ctx.segments.clear()
        ctx.translated_segments.clear()
        if ctx.video_work_dir and ctx.video_work_dir.exists():
            shutil.rmtree(ctx.video_work_dir, ignore_errors=True)
    except Exception:
        pass

    return final_output_target


class AIStageTask(QRunnable):
    """Stage 1 task executed in ai_pool (Extract Audio -> STT -> Translate -> TTS)"""
    def __init__(self, ctx: VideoJobContext):
        super().__init__()
        self.setAutoDelete(False)
        self.ctx = ctx
        self.signals = VideoTaskSignals()

    def cancel(self):
        self.ctx.is_cancelled = True

    def log(self, text: str):
        full_line = f"[{self.ctx.file_name}] {text}"
        logger.info(full_line)
        self.signals.log_emitted.emit(full_line)

    def run(self):
        if self.ctx.is_cancelled:
            return
        self.signals.started.emit(self.ctx.file_name)
        self.log("🚀 [AI Worker] ចាប់ផ្ដើមដំណើរការ AI & TTS...")
        try:
            ready = _run_ai_stage(self.ctx, self.signals, self.log)
            if ready and not self.ctx.is_cancelled:
                self.signals.ai_completed.emit(self.ctx)
            else:
                cleanup_work_dir(self.ctx, self.log)
        except Exception as e:
            logger.error(f"AI stage error for {self.ctx.file_name}: {e}", exc_info=True)
            self.log(f"❌ កំហុស AI Stage៖ {e}")
            cleanup_work_dir(self.ctx, self.log)
            self.signals.error.emit(self.ctx.file_name, str(e))
            self.signals.finished.emit(self.ctx.file_name, False, "")


class RenderStageTask(QRunnable):
    """Stage 2 task executed in render_pool (Demucs -> FFmpeg Mix/Merge -> AI Thumbnail)"""
    def __init__(self, ctx: VideoJobContext):
        super().__init__()
        self.setAutoDelete(False)
        self.ctx = ctx
        self.signals = VideoTaskSignals()

    def cancel(self):
        self.ctx.is_cancelled = True

    def log(self, text: str):
        full_line = f"[{self.ctx.file_name}] {text}"
        logger.info(full_line)
        self.signals.log_emitted.emit(full_line)

    def run(self):
        if self.ctx.is_cancelled:
            # Cancelled while waiting in the render queue: its AI-stage files are no longer needed
            cleanup_work_dir(self.ctx)
            return
        self.signals.render_started.emit(self.ctx.file_name)
        self.log("🎬 [Render Worker] ចាប់ផ្ដើម Demucs & Render FFmpeg...")
        try:
            output_target = _run_render_stage(self.ctx, self.signals, self.log)
            if not self.ctx.is_cancelled and output_target:
                self.signals.finished.emit(self.ctx.file_name, True, output_target)
        except Exception as e:
            logger.error(f"Render stage error for {self.ctx.file_name}: {e}", exc_info=True)
            self.log(f"❌ កំហុស Render Stage៖ {e}")
            self.signals.error.emit(self.ctx.file_name, str(e))
            self.signals.finished.emit(self.ctx.file_name, False, "")
        finally:
            # Success already cleans up inside _run_render_stage; this covers failure / cancel
            cleanup_work_dir(self.ctx)


class UnifiedDubbingTask(QRunnable):
    """Unified single-stage task when Split Pipeline mode is disabled"""
    def __init__(self, ctx: VideoJobContext):
        super().__init__()
        self.setAutoDelete(False)
        self.ctx = ctx
        self.signals = VideoTaskSignals()

    def cancel(self):
        self.ctx.is_cancelled = True

    def log(self, text: str):
        full_line = f"[{self.ctx.file_name}] {text}"
        logger.info(full_line)
        self.signals.log_emitted.emit(full_line)

    def run(self):
        if self.ctx.is_cancelled:
            return
        self.signals.started.emit(self.ctx.file_name)
        self.log("🚀 [Unified Worker] ចាប់ផ្ដើមដំណើរការកាត់ត និងបញ្ចូលសំឡេង...")
        try:
            self.ctx.stage = "ai"
            ready = _run_ai_stage(self.ctx, self.signals, self.log)
            if not ready or self.ctx.is_cancelled:
                return
            self.ctx.stage = "render"
            self.signals.render_started.emit(self.ctx.file_name)
            output_target = _run_render_stage(self.ctx, self.signals, self.log)
            if not self.ctx.is_cancelled and output_target:
                self.signals.finished.emit(self.ctx.file_name, True, output_target)
        except Exception as e:
            logger.error(f"Unified task error for {self.ctx.file_name}: {e}", exc_info=True)
            self.log(f"❌ កំហុសឆ្គង៖ {e}")
            self.signals.error.emit(self.ctx.file_name, str(e))
            self.signals.finished.emit(self.ctx.file_name, False, "")
        finally:
            cleanup_work_dir(self.ctx)


class ConcatTaskSignals(QObject):
    finished = pyqtSignal(bool, str)
    log_emitted = pyqtSignal(str)


class ConcatEpisodesTask(QRunnable):
    """Background task to concatenate all dubbed episodes into 1 full video"""
    def __init__(self, ordered_paths: list, output_path: Path):
        super().__init__()
        self.setAutoDelete(False)
        self.ordered_paths = ordered_paths
        self.output_path = output_path
        self.signals = ConcatTaskSignals()

    def run(self):
        try:
            self.signals.log_emitted.emit(
                f"🎬 កំពុងតវីដេអូទាំង {len(self.ordered_paths)} ភាគចូលគ្នាជា ១ វីដេអូពេញ ({self.output_path.name})..."
            )
            vp = VideoProcessor()
            merged = vp.concat_videos(self.ordered_paths, self.output_path)
            self.signals.log_emitted.emit(f"✅ បានតគ្រប់ភាគចូលគ្នាជោគជ័យ៖ {merged}")
            self.signals.finished.emit(True, str(merged))
        except Exception as e:
            logger.error(f"Concat episodes failed: {e}", exc_info=True)
            self.signals.log_emitted.emit(f"⚠️ តគ្រប់ភាគមិនបានសម្រេច៖ {e}")
            self.signals.finished.emit(False, "")


class BatchDubbingManager(QObject):
    """
    Two-stage Split Pipeline Manager using separate AI & Render QThreadPools.
    - ai_pool: 1..20 concurrent AI/TTS tasks
    - render_pool: 1..4 concurrent Demucs/FFmpeg render tasks (recommended: 1)
    """
    overall_progress = pyqtSignal(int, str)             # overall_percent, status_summary
    pipeline_stats_changed = pyqtSignal(dict)           # live queue stats dict
    video_started = pyqtSignal(str)                     # file_name
    video_pending_render = pyqtSignal(str)              # file_name
    video_step_changed = pyqtSignal(str, int, str)      # file_name, step_idx, step_desc
    video_progress_changed = pyqtSignal(str, int, str)  # file_name, pct, status_msg
    video_completed = pyqtSignal(str, bool, str)        # file_name, success, output_path
    video_warnings = pyqtSignal(str, list)              # file_name, list of quality warnings (emitted before video_completed)
    batch_finished = pyqtSignal(int, int, list)         # completed_count, failed_count, output_paths
    log_emitted = pyqtSignal(str)                       # log_line
    speaker_review_requested = pyqtSignal(object)       # VideoJobContext paused for the speaker review

    def __init__(
        self,
        ai_concurrency: int = 3,
        render_concurrency: int = 1,
        split_pipeline: bool = True,
        concurrency: int = None,
        parent=None
    ):
        super().__init__(parent)
        if concurrency is not None and ai_concurrency == 3:
            ai_concurrency = concurrency

        self.split_pipeline = split_pipeline
        self.ai_concurrency = max(1, min(20, int(ai_concurrency)))
        self.render_concurrency = max(1, min(4, int(render_concurrency)))
        self.concurrency = self.ai_concurrency  # Backward-compatibility alias

        self.ai_pool = QThreadPool(self)
        self.ai_pool.setMaxThreadCount(self.ai_concurrency)

        self.render_pool = QThreadPool(self)
        self.render_pool.setMaxThreadCount(self.render_concurrency)

        self.tasks = []
        self.contexts = []
        self.is_cancelled = False

        self.total_videos = 0
        self.completed_videos = 0
        self.failed_videos = 0
        self.ai_queued = 0
        self.ai_running = 0
        self.render_pending = 0
        self.render_running = 0
        self.output_paths = []
        self.video_order = []
        self.completed_video_map = {}
        self.merge_all_episodes = False
        self.auto_merge_flag = True
        self.video_progress_map = {}

    def start_batch(
        self, 
        video_paths: list, 
        tts_voice: str = "km-KH-PisethNeural",
        gemini_model: str = NISAY_DEFAULT_MODEL,
        whisper_model: str = "base",
        auto_merge: bool = True,
        post_processing: dict = None,
        stt_engine: str = "whisper_local",
        is_recap_mode: bool = False,
        use_demucs: bool = True,
        merge_all_episodes: bool = False
    ):
        """Starts batch processing across Split Pipeline (or Unified) thread pools"""
        self.tasks.clear()
        self.contexts.clear()
        self.output_paths.clear()
        self.completed_video_map.clear()
        self.is_cancelled = False

        self.video_order = [Path(p).name for p in video_paths]
        self.auto_merge_flag = auto_merge
        self.merge_all_episodes = merge_all_episodes or bool((post_processing or {}).get("merge_all_episodes", False))
        self.total_videos = len(video_paths)
        self.completed_videos = 0
        self.failed_videos = 0
        self.ai_queued = self.total_videos
        self.ai_running = 0
        self.render_pending = 0
        self.render_running = 0
        self.video_progress_map = {Path(p).name: 0 for p in video_paths}

        self.ai_pool.setMaxThreadCount(self.ai_concurrency)
        self.render_pool.setMaxThreadCount(self.render_concurrency)
        _set_demucs_gate(self.render_concurrency)

        stt_mode_str = "Nisay Cloud (Key/Token)" if stt_engine in NISAY_STT_MODELS else "Local Whisper (0 Token - Free)"
        if self.split_pipeline:
            logger.info(
                f"Starting Split Pipeline batch: {self.total_videos} videos "
                f"(AI={self.ai_concurrency}, Render={self.render_concurrency}, Demucs={use_demucs})"
            )
            self.log_emitted.emit(
                f"⚡ បើកដំណើរការ Split Pipeline៖ AI & TTS = {self.ai_concurrency} Workers | "
                f"Render & Demucs = {self.render_concurrency} Worker(s) (STT: {stt_mode_str})..."
            )
        else:
            logger.info(f"Starting Unified batch: {self.total_videos} videos (Workers={self.ai_concurrency})")
            self.log_emitted.emit(
                f"⚡ បើកដំណើរការ Unified Mode៖ {self.ai_concurrency} Workers (STT: {stt_mode_str})..."
            )

        self.emit_pipeline_stats()

        for p in video_paths:
            path_obj = Path(p)
            ctx = VideoJobContext(
                video_path=path_obj,
                file_name=path_obj.name,
                tts_voice=tts_voice,
                gemini_model=gemini_model,
                whisper_model=whisper_model,
                auto_merge=auto_merge,
                post_processing=dict(post_processing or {}),
                stt_engine=stt_engine,
                is_recap_mode=is_recap_mode,
                use_demucs=use_demucs,
                speaker_grouping=bool((post_processing or {}).get("speaker_grouping", True)),
                review_speakers=bool((post_processing or {}).get("review_speakers", False)),
                speaker_memory=bool((post_processing or {}).get("speaker_memory", True)),
            )
            self.contexts.append(ctx)

            if self.split_pipeline:
                task = AIStageTask(ctx)
                task.signals.started.connect(self.on_ai_started)
                task.signals.step_changed.connect(self.video_step_changed.emit)
                task.signals.progress_updated.connect(self.on_task_progress)
                task.signals.log_emitted.connect(self.log_emitted.emit)
                task.signals.ai_completed.connect(self.on_ai_stage_completed)
                task.signals.speaker_review.connect(self.speaker_review_requested.emit)
                task.signals.finished.connect(self.on_ai_task_failed)
                task.signals.error.connect(self.on_task_error)
                self.tasks.append(task)
                self.ai_pool.start(task)
            else:
                task = UnifiedDubbingTask(ctx)
                task.signals.started.connect(self.on_ai_started)
                task.signals.render_started.connect(self.on_render_started)
                task.signals.speaker_review.connect(self.speaker_review_requested.emit)
                task.signals.step_changed.connect(self.video_step_changed.emit)
                task.signals.progress_updated.connect(self.on_task_progress)
                task.signals.log_emitted.connect(self.log_emitted.emit)
                task.signals.finished.connect(
                    lambda fn, ok, out, c=ctx: self.on_unified_task_finished(c, fn, ok, out)
                )
                task.signals.error.connect(self.on_task_error)
                self.tasks.append(task)
                self.ai_pool.start(task)

    def _connect_render_signals(self, render_task: RenderStageTask):
        render_task.signals.render_started.connect(self.on_render_started)
        render_task.signals.step_changed.connect(self.video_step_changed.emit)
        render_task.signals.progress_updated.connect(self.on_task_progress)
        render_task.signals.log_emitted.connect(self.log_emitted.emit)
        render_task.signals.finished.connect(self.on_render_task_finished)
        render_task.signals.error.connect(self.on_task_error)

    def on_ai_started(self, file_name: str):
        if self.ai_queued > 0:
            self.ai_queued -= 1
        self.ai_running += 1
        self.video_started.emit(file_name)
        self.update_overall_progress()
        self.emit_pipeline_stats()

    def on_ai_stage_completed(self, ctx: VideoJobContext):
        if self.ai_running > 0:
            self.ai_running -= 1

        if self.is_cancelled or ctx.is_cancelled:
            self.emit_pipeline_stats()
            return

        self.render_pending += 1
        self.video_pending_render.emit(ctx.file_name)
        self.video_progress_changed.emit(
            ctx.file_name, 58, f"⏳ ចប់ TTS — កំពុង Pending រង់ចាំ Render (Queue: {self.render_pending})"
        )
        self.emit_pipeline_stats()

        render_task = RenderStageTask(ctx)
        self._connect_render_signals(render_task)
        self.tasks.append(render_task)
        self.render_pool.start(render_task)

    def on_render_started(self, file_name: str):
        if self.split_pipeline:
            if self.render_pending > 0:
                self.render_pending -= 1
            self.render_running += 1
        else:
            if self.ai_running > 0:
                self.ai_running -= 1
            self.render_running += 1
        self.emit_pipeline_stats()

    def on_task_progress(self, file_name: str, pct: int, status_msg: str):
        self.video_progress_map[file_name] = pct
        self.video_progress_changed.emit(file_name, pct, status_msg)
        self.update_overall_progress()

    def on_ai_task_failed(self, file_name: str, success: bool, output_path: str):
        if self.ai_running > 0:
            self.ai_running -= 1
        self._finalize_video(file_name, success, output_path)

    def on_render_task_finished(self, file_name: str, success: bool, output_path: str):
        if self.render_running > 0:
            self.render_running -= 1
        self._finalize_video(file_name, success, output_path)

    def on_unified_task_finished(self, ctx: VideoJobContext, file_name: str, success: bool, output_path: str):
        if ctx.stage == "render" and self.render_running > 0:
            self.render_running -= 1
        elif self.ai_running > 0:
            self.ai_running -= 1
        self._finalize_video(file_name, success, output_path)

    def _finalize_video(self, file_name: str, success: bool, output_path: str):
        ctx = next((c for c in self.contexts if c.file_name == file_name), None)
        if ctx is not None and ctx.warnings:
            self.video_warnings.emit(file_name, list(ctx.warnings))
        if success:
            self.completed_videos += 1
            if output_path:
                self.output_paths.append(output_path)
                self.completed_video_map[file_name] = output_path
            self.video_progress_map[file_name] = 100
        else:
            self.failed_videos += 1

        self.video_completed.emit(file_name, success, output_path)
        self.update_overall_progress()
        self.emit_pipeline_stats()

        if (self.completed_videos + self.failed_videos) >= self.total_videos:
            ordered_outputs = [
                self.completed_video_map[name]
                for name in self.video_order
                if name in self.completed_video_map and Path(self.completed_video_map[name]).exists()
            ]
            if self.merge_all_episodes and self.auto_merge_flag and not self.is_cancelled and len(ordered_outputs) >= 2:
                first_dir = Path(ordered_outputs[0]).parent
                merged_path = first_dir / "Full_Movie_Merged.mp4"
                self.overall_progress.emit(98, "🎬 កំពុងតគ្រប់ភាគចូលគ្នាជា ១ វីដេអូពេញ...")
                ctask = ConcatEpisodesTask(ordered_outputs, merged_path)
                ctask.signals.log_emitted.connect(self.log_emitted.emit)
                ctask.signals.finished.connect(self._on_concat_finished)
                self.tasks.append(ctask)
                self.render_pool.start(ctask)
                return

            self.log_emitted.emit(
                f"\n🎉 ដំណើរការ Batch ទាំងមូលបានបញ្ចប់! (ជោគជ័យ: {self.completed_videos}, បរាជ័យ: {self.failed_videos})"
            )
            self.batch_finished.emit(self.completed_videos, self.failed_videos, self.output_paths)

    def _on_concat_finished(self, ok: bool, merged_path: str):
        if ok and merged_path:
            self.output_paths.insert(0, merged_path)
        self.overall_progress.emit(100, f"វីដេអូ {self.completed_videos}/{self.total_videos} សម្រេច (100%)")
        self.log_emitted.emit(
            f"\n🎉 ដំណើរការ Batch ទាំងមូលបានបញ្ចប់! (ជោគជ័យ: {self.completed_videos}, បរាជ័យ: {self.failed_videos})"
        )
        self.batch_finished.emit(self.completed_videos, self.failed_videos, self.output_paths)

    def on_task_error(self, file_name: str, error_msg: str):
        self.log_emitted.emit(f"❌ [{file_name}] Error: {error_msg}")

    def update_overall_progress(self):
        if self.total_videos == 0:
            return
        total_pct = sum(self.video_progress_map.values())
        overall_pct = int(total_pct / self.total_videos)
        status_text = f"វីដេអូ {self.completed_videos}/{self.total_videos} សម្រេច ({overall_pct}%)"
        self.overall_progress.emit(overall_pct, status_text)

    def emit_pipeline_stats(self):
        self.pipeline_stats_changed.emit({
            "split_pipeline": self.split_pipeline,
            "ai_concurrency": self.ai_concurrency,
            "render_concurrency": self.render_concurrency,
            "ai_queued": self.ai_queued,
            "ai_running": self.ai_running,
            "render_pending": self.render_pending,
            "render_running": self.render_running,
            "completed": self.completed_videos,
            "failed": self.failed_videos,
            "total": self.total_videos
        })

    def cancel_all(self):
        """Cancels all active tasks and clears both AI & Render pending queues"""
        logger.info("Cancelling all tasks in Split Pipeline batch...")
        self.is_cancelled = True
        self.log_emitted.emit("⚠️ បានស្នើសុំបោះបង់ដំណើរការ AI & Render Workers ទាំងអស់...")
        for ctx in self.contexts:
            ctx.is_cancelled = True
        for task in self.tasks:
            task.cancel()
        self.ai_pool.clear()
        self.render_pool.clear()
