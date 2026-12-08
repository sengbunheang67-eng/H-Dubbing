"""
Dual Speech-to-Text Transcriber Engine
Supports:
1. Local Whisper STT (Free, 0 Token consumed - preserves 100% of Nisay tokens for translation!)
2. Nisay Cloud Transcribe API (Uses the same Nisay API Key: nisay-transcribe)
"""
import os
import json
import wave
import queue
import threading
import subprocess
import urllib.request
import urllib.error
from pathlib import Path
import numpy as np
from config.settings import NISAY_STT_MODELS
from utils.ffmpeg_helper import get_ffmpeg_path
from utils.logger import setup_logger

logger = setup_logger("AudioTranscriber")

# Dedicated single-thread-affine Whisper executor.
# On Windows + CUDA/cuFFT, invoking whisper.transcribe() from arbitrary rotating
# QThreadPool threads causes native heap corruption (0xc0000374). Running all
# Whisper load + transcribe calls on one persistent worker thread keeps PyTorch/CUDA
# handles thread-safe and allows up to 20 AI workers to overlap FFmpeg, Translate & TTS.
_WHISPER_MODEL_CACHE = {}
_WHISPER_QUEUE = queue.Queue()
_WHISPER_WORKER_STARTED = False
_WHISPER_WORKER_START_LOCK = threading.Lock()
_WHISPER_INFER_COUNT = 0


def _ensure_whisper_worker():
    global _WHISPER_WORKER_STARTED
    if _WHISPER_WORKER_STARTED:
        return
    with _WHISPER_WORKER_START_LOCK:
        if _WHISPER_WORKER_STARTED:
            return
        t = threading.Thread(target=_whisper_worker_loop, name="WhisperDedicatedWorker", daemon=True)
        t.start()
        _WHISPER_WORKER_STARTED = True


def _load_audio_16k_mono_fast(audio_path: Path):
    """Loads WAV directly into 16kHz float32 mono numpy array without spawning extra FFmpeg."""
    if not audio_path or not Path(audio_path).exists() or Path(audio_path).suffix.lower() != ".wav":
        return None
    try:
        from math import gcd
        from scipy.signal import resample_poly
        with wave.open(str(audio_path), "rb") as wf:
            ch = wf.getnchannels()
            sr = wf.getframerate()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw != 2 or not raw:
            return None
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if ch >= 2:
            arr = np.mean(arr.reshape(-1, ch)[:, :2], axis=1)
        if sr != 16000 and len(arr) > 0:
            g = gcd(int(sr), 16000)
            arr = resample_poly(arr, 16000 // g, int(sr) // g).astype(np.float32)
        return np.ascontiguousarray(arr, dtype=np.float32)
    except Exception:
        return None


def _whisper_worker_loop():
    global _WHISPER_INFER_COUNT
    import whisper
    import torch

    while True:
        job = _WHISPER_QUEUE.get()
        if job is None:
            break
        model_size, device_pref, audio_input, options, done_event, box = job
        try:
            device_target = (
                "cuda"
                if (device_pref == "auto" and torch.cuda.is_available())
                else ("cpu" if device_pref == "auto" else device_pref)
            )
            cache_key = (model_size, device_target)
            if cache_key not in _WHISPER_MODEL_CACHE:
                if _WHISPER_MODEL_CACHE:
                    # Only keep one Whisper model resident: free the old one before loading another size
                    _WHISPER_MODEL_CACHE.clear()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                logger.info(f"Loading shared local Whisper model '{model_size}' on {device_target} (0 Token Used)...")
                wm = whisper.load_model(model_size, device=device_target)
                if device_target == "cuda":
                    # Whisper loads fp32 weights (turbo: 3.2 GB, 4.7 GB peak). fp16 weights give identical
                    # text and word timings with 1.6 GB, so Demucs still fits on a 6 GB GPU instead of
                    # falling back to the CPU (which pinned the CPU at ~98% during batches).
                    wm.half()
                    for mod in wm.modules():
                        if isinstance(mod, torch.nn.LayerNorm):
                            mod.float()
                    torch.cuda.empty_cache()
                _WHISPER_MODEL_CACHE[cache_key] = wm
            model = _WHISPER_MODEL_CACHE[cache_key]

            try:
                box["result"] = model.transcribe(audio_input, **options)
            except TypeError:
                safe_opts = {"language": options["language"]} if options.get("language") else {}
                box["result"] = model.transcribe(audio_input, **safe_opts)

            _WHISPER_INFER_COUNT += 1
            if device_target == "cuda" and _WHISPER_INFER_COUNT % 8 == 0:
                torch.cuda.empty_cache()
        except Exception as e:
            box["error"] = e
        finally:
            done_event.set()
            _WHISPER_QUEUE.task_done()

class AudioTranscriber:
    def __init__(
        self, 
        model_size: str = "base", 
        device: str = "auto",
        engine: str = "whisper_local",
        nisay_api_key: str = None,
        nisay_base_url: str = None
    ):
        self.model_size = model_size
        self.device = device
        self.engine = engine  # 'whisper_local' or a key of NISAY_STT_MODELS
        self.nisay_api_key = nisay_api_key or os.getenv("NISAY_API_KEY", "")
        self.nisay_base_url = nisay_base_url or os.getenv("NISAY_API_BASE", "https://api.nisay.store/v1")
        self.whisper_model = None
        self.ffmpeg_bin = get_ffmpeg_path()

    def load_whisper_model(self):
        """Ensures the dedicated single-thread Whisper worker is running."""
        _ensure_whisper_worker()

    def _run_whisper_serialized(self, audio_path: Path, options: dict) -> dict:
        """Runs Whisper load+inference on the single thread-affine worker thread."""
        if self.whisper_model is not None:
            # Supports injected mock whisper_model in unit tests
            try:
                return self.whisper_model.transcribe(str(audio_path), **options)
            except TypeError:
                safe_opts = {"language": options["language"]} if options.get("language") else {}
                return self.whisper_model.transcribe(str(audio_path), **safe_opts)

        _ensure_whisper_worker()
        audio_np = _load_audio_16k_mono_fast(Path(audio_path))
        audio_input = audio_np if audio_np is not None else str(audio_path)

        done_event = threading.Event()
        box = {}
        _WHISPER_QUEUE.put((self.model_size, self.device, audio_input, options, done_event, box))
        done_event.wait()

        if "error" in box:
            raise box["error"]
        return box.get("result", {})

    def transcribe(
        self, 
        audio_path: Path, 
        srt_output_path: Path = None, 
        language: str = None,
        prefer_engine: str = None
    ) -> list:
        """
        Transcribes speech into a list of segments:
        [{'index': 1, 'start': 0.0, 'end': 3.5, 'text': 'Hello world', ...}]
        """
        engine_to_use = prefer_engine or self.engine

        if engine_to_use in NISAY_STT_MODELS and self.nisay_api_key:
            try:
                logger.info(f"Transcribing via Nisay Cloud STT ({self.nisay_base_url})...")
                segments = self._transcribe_with_nisay(audio_path, NISAY_STT_MODELS[engine_to_use])
                if segments:
                    if srt_output_path:
                        self.save_srt(segments, srt_output_path)
                    logger.info(f"Nisay Cloud STT completed: {len(segments)} segments.")
                    return segments
            except Exception as e:
                logger.warning(f"Nisay Cloud STT error ({e}). Auto-falling back to Local Whisper (0 Token)...")

        # Default / Fallback: Local Whisper
        return self._transcribe_with_whisper(audio_path, srt_output_path, language)

    def _transcribe_with_whisper(self, audio_path: Path, srt_output_path: Path = None, language: str = None) -> list:
        """Local Whisper Transcribe (Free, 0 Token consumed)"""
        self.load_whisper_model()
        logger.info(f"Transcribing with Local Whisper (0 Token mode): {audio_path.name}")

        options = {
            "word_timestamps": True,
            "condition_on_previous_text": False,
            "no_speech_threshold": 0.6,
            "hallucination_silence_threshold": 1.5,
        }
        if language:
            options["language"] = language

        result = self._run_whisper_serialized(audio_path, options)
        raw_segments = result.get("segments", [])

        structured_segments = []
        idx_counter = 1
        for seg in raw_segments:
            text = seg.get("text", "").strip()
            if not text:
                continue

            # Filter pure music/silence hallucinations from Whisper
            no_speech_prob = float(seg.get("no_speech_prob", 0.0) or 0.0)
            avg_logprob = float(seg.get("avg_logprob", 0.0) or 0.0)
            if no_speech_prob > 0.78 and avg_logprob < -1.10:
                continue

            start = float(seg.get("start", 0.0))
            end = float(seg.get("end", 0.0))

            # Snap segment boundaries to exact DTW word timestamps to stop early/late drift
            words = seg.get("words") or []
            if words:
                w_starts = [float(w["start"]) for w in words if w.get("start") is not None]
                w_ends = [float(w["end"]) for w in words if w.get("end") is not None]
                if w_starts:
                    start = max(0.0, w_starts[0] - 0.03)
                if w_ends:
                    end = max(start + 0.20, w_ends[-1] + 0.04)

            if end - start < 0.12:
                end = start + 0.25

            # Prevent overlap backwards against previous snapped segment
            if structured_segments and start < structured_segments[-1]["start"]:
                start = structured_segments[-1]["start"]
                if end <= start:
                    end = start + 0.25

            structured_segments.append({
                "index": idx_counter,
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(end - start, 3),
                "start_srt": self.format_timestamp(start),
                "end_srt": self.format_timestamp(end),
                "text": text
            })
            idx_counter += 1

        # 2nd pass: Whisper reads 30 s windows and skips short lines buried in music / fight noise.
        # Re-listen to every stretch that has voice but no subtitle, one stretch at a time.
        if self.whisper_model is None:
            try:
                added = self._fill_speech_gaps(audio_path, structured_segments, result.get("language") or language)
                if added:
                    structured_segments.sort(key=lambda x: x["start"])
                    for n, sg in enumerate(structured_segments, 1):
                        sg["index"] = n
                    logger.info(f"Gap re-listen pass recovered {added} missed line(s).")
            except Exception as e:
                logger.warning(f"Gap re-listen pass skipped: {e}")

        if srt_output_path:
            self.save_srt(structured_segments, srt_output_path)

        logger.info(f"Local Whisper transcribed {len(structured_segments)} segments.")
        return structured_segments

    # ---- 2nd pass ------------------------------------------------------------------------------
    _HALLUCINATIONS = ("字幕", "订阅", "訂閱", "点赞", "點贊", "谢谢观看", "謝謝觀看", "请不吝", "明镜", "Amara",
                       "中文字幕", "感谢收看", "下集", "本期")

    @staticmethod
    def _voiced_regions(audio: "np.ndarray", sr: int = 16000) -> list:
        """(start, end) seconds where the (vocals) track has voice-level energy."""
        hop = int(0.03 * sr)
        n = len(audio) // hop
        if n < 3:
            return []
        frames = audio[:n * hop].reshape(n, hop)
        db = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)
        on = db > -35.0
        regions, start = [], None
        for i, v in enumerate(on):
            if v and start is None:
                start = i
            elif not v and start is not None:
                regions.append([start * 0.03, i * 0.03])
                start = None
        if start is not None:
            regions.append([start * 0.03, n * 0.03])
        merged = []
        for a, b in regions:
            if merged and a - merged[-1][1] < 0.35:
                merged[-1][1] = b
            else:
                merged.append([a, b])
        return [(a, b) for a, b in merged if b - a >= 0.4]

    def _fill_speech_gaps(self, audio_path: Path, segments: list, language: str) -> int:
        audio = _load_audio_16k_mono_fast(Path(audio_path))
        if audio is None or len(audio) < 16000:
            return 0
        covered = [(float(x["start"]) - 0.15, float(x["end"]) + 0.15) for x in segments]
        pieces = []
        for a, b in self._voiced_regions(audio):
            cur = [(a, b)]
            for c0, c1 in covered:  # subtract what pass 1 already has
                nxt = []
                for x0, x1 in cur:
                    if c1 <= x0 or c0 >= x1:
                        nxt.append((x0, x1))
                        continue
                    if c0 > x0:
                        nxt.append((x0, c0))
                    if c1 < x1:
                        nxt.append((c1, x1))
                cur = nxt
            for x0, x1 in cur:
                if x1 - x0 < 0.5:
                    continue
                t = x0
                while t < x1 - 0.3:  # long stretches in 10 s windows
                    pieces.append((t, min(x1, t + 10.0)))
                    t += 10.0
        if not pieces:
            return 0
        opts = {"language": language or None, "temperature": 0.0, "condition_on_previous_text": False,
                "no_speech_threshold": 0.6, "word_timestamps": True}
        known = [(float(x["start"]), x["text"]) for x in segments]
        added = 0
        for a, b in pieces:
            a0, b0 = max(0.0, a - 0.2), min(len(audio) / 16000.0, b + 0.2)
            chunk = np.ascontiguousarray(audio[int(a0 * 16000):int(b0 * 16000)])
            res = self._run_whisper_array(chunk, opts)
            last_text = None
            for sg in res.get("segments", []):
                text = (sg.get("text") or "").strip()
                core_txt = "".join(ch for ch in text if ch.isalnum())
                if (len(core_txt) < 2 or text == last_text
                        or float(sg.get("no_speech_prob", 0) or 0) > 0.5
                        or float(sg.get("avg_logprob", -9) or -9) < -0.85
                        or float(sg.get("compression_ratio", 0) or 0) > 2.2
                        or any(h in text for h in self._HALLUCINATIONS)):
                    continue
                st, en = a0 + float(sg.get("start", 0)), a0 + float(sg.get("end", 0))
                words = sg.get("words") or []
                if words and words[0].get("start") is not None:
                    st = a0 + float(words[0]["start"]) - 0.03
                if words and words[-1].get("end") is not None:
                    en = a0 + float(words[-1]["end"]) + 0.04
                st, en = max(0.0, st), max(st + 0.25, en)
                if any(abs(st - ks) < 8.0 and kt == text for ks, kt in known):
                    continue
                last_text = text
                known.append((st, text))
                segments.append({
                    "index": 0, "start": round(st, 3), "end": round(en, 3), "duration": round(en - st, 3),
                    "start_srt": self.format_timestamp(st), "end_srt": self.format_timestamp(en),
                    "text": text, "recovered": True,
                })
                added += 1
        return added

    def _run_whisper_array(self, audio_np, options: dict) -> dict:
        _ensure_whisper_worker()
        done_event = threading.Event()
        box = {}
        _WHISPER_QUEUE.put((self.model_size, self.device, audio_np, options, done_event, box))
        done_event.wait()
        if "error" in box:
            raise box["error"]
        return box.get("result", {})

    def _transcribe_with_nisay(self, audio_path: Path, model: str = "nisay-transcribe") -> list:
        """Nisay Cloud API Transcribe using the single API key"""
        # Convert audio to compact MP3 for fast upload
        mp3_path = audio_path.parent / f"{audio_path.stem}_upload.mp3"
        subprocess.run([
            self.ffmpeg_bin, "-y",
            "-i", str(audio_path),
            "-ac", "1",
            "-ar", "16000",
            "-b:a", "64k",
            str(mp3_path)
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        file_to_send = mp3_path if mp3_path.exists() else audio_path
        with open(file_to_send, "rb") as f:
            audio_bytes = f.read()

        endpoint = f"{self.nisay_base_url.rstrip('/')}/audio/transcriptions"
        boundary = "----HDubbingBoundary7MA4YW"

        part1 = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="model"\r\n\r\n'
            f"{model}\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="response_format"\r\n\r\n'
            f"verbose_json\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{file_to_send.name}"\r\n'
            f"Content-Type: audio/mpeg\r\n\r\n"
        ).encode("utf-8")

        part2 = f"\r\n--{boundary}--\r\n".encode("utf-8")
        body = part1 + audio_bytes + part2

        headers = {
            "Authorization": f"Bearer {self.nisay_api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json"
        }

        req = urllib.request.Request(endpoint, data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=300) as resp:  # Gemini STT needs ~1 min even for short clips
            data = json.loads(resp.read().decode("utf-8"))

        raw_segments = data.get("segments", [])
        if not raw_segments and data.get("text"):
            # If plain text returned
            raw_segments = [{"start": 0.0, "end": 5.0, "text": data["text"]}]

        structured_segments = []
        idx_counter = 1
        for seg in sorted(raw_segments, key=lambda s: float(s.get("start", 0.0))):
            text = seg.get("text", "").strip()
            if not text:
                continue
            start = max(0.0, float(seg.get("start", 0.0)))
            end = max(start + 0.20, float(seg.get("end", start + 0.5)))
            structured_segments.append({
                "index": idx_counter,
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(end - start, 3),
                "start_srt": self.format_timestamp(start),
                "end_srt": self.format_timestamp(end),
                "text": text
            })
            idx_counter += 1

        # Cleanup upload mp3
        if mp3_path.exists():
            mp3_path.unlink(missing_ok=True)

        return structured_segments

    @staticmethod
    def format_timestamp(seconds: float) -> str:
        total_ms = max(0, int(round(float(seconds) * 1000)))
        hrs = total_ms // 3600000
        mins = (total_ms % 3600000) // 60000
        secs = (total_ms % 60000) // 1000
        millis = total_ms % 1000
        return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"

    @staticmethod
    def save_srt(segments: list, output_path: Path):
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            for seg in segments:
                f.write(f"{seg['index']}\n")
                f.write(f"{seg['start_srt']} --> {seg['end_srt']}\n")
                f.write(f"{seg['text']}\n\n")
