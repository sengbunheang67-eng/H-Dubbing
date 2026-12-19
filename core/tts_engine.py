"""
Text-to-Speech Engine using Edge-TTS
Supports Khmer voices:
- km-KH-PisethNeural (ប្រុស / Male)
- km-KH-SreymomNeural (ស្រី / Female)
- Auto Multi-Voice (ប្រុស Piseth / ស្រី Sreymom based on character detection)
Features:
- High-speed Concurrent Parallel Async Synthesis (asyncio.gather + semaphore)
- Robust In-Memory Audio Duration Calculation
- Concat Demuxer + Silence Padding Timeline (100% Full Volume, Zero Attenuation)
"""
import asyncio
import os
import wave
import shutil
import subprocess
from pathlib import Path
from utils.ffmpeg_helper import get_ffmpeg_path
from utils.logger import setup_logger

logger = setup_logger("TTSEngine")

TTS_TIMEOUT_S = 45.0   # one Edge-TTS request; normal lines finish in 1-5 s
_FAILED = object()     # marker: synthesis failed (None = empty line, nothing to say)

class TTSEngine:
    def __init__(self, voice: str = "auto_detect", ffmpeg_bin: str = None):
        self.voice = voice or "auto_detect"
        self.ffmpeg_bin = ffmpeg_bin or get_ffmpeg_path()
        self.failed_segments = []  # indexes (1-based) of lines that got silence because TTS failed

    def generate_dubbed_vocal_track(
        self, 
        segments: list, 
        total_duration: float, 
        output_vocals_path: Path,
        temp_dir: Path
    ) -> Path:
        """
        1. Synthesizes Khmer TTS for each segment using Edge-TTS in parallel.
        2. Adjusts audio playback speed to fit the target subtitle duration.
        3. Stitches all synchronized snippets into a single continuous dubbed audio track.
        """
        temp_dir.mkdir(parents=True, exist_ok=True)
        output_vocals_path.parent.mkdir(parents=True, exist_ok=True)

        logger.info(f"Synthesizing {len(segments)} segments (Voice setting: {self.voice})...")
        self.failed_segments = []

        # Run async parallel TTS generation
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            snippet_files = loop.run_until_complete(
                self._synthesize_all_segments(segments, temp_dir)
            )
        finally:
            loop.close()

        # Build full continuous vocal timeline with zero volume loss
        return self._composite_timeline(snippet_files, segments, total_duration, output_vocals_path, temp_dir)

    async def _synthesize_all_segments(self, segments: list, temp_dir: Path) -> list:
        """Synthesizes segments concurrently with character gender voice routing"""
        import edge_tts

        async def _synthesize_single(i, seg, semaphore, attempts):
            text = seg.get("text", "").strip()
            # Clean any remaining gender tags from speech
            clean_text = (
                text.replace("[ប្រុស]", "")
                .replace("[ស្រី]", "")
                .replace("[Male]", "")
                .replace("[Female]", "")
                .strip()
            )

            if not clean_text:
                return None
            if (any("一" <= c <= "鿿" for c in clean_text)
                    and not any("ក" <= c <= "៿" for c in clean_text)):
                return _FAILED  # untranslated Chinese: the Khmer voices can never read it

            # Determine Voice: Multi-character Gender vs Fixed Voice
            gender = seg.get("gender", "auto")
            if gender not in ("male", "female"):
                ac_g = seg.get("acoustic_gender", "unknown")
                if ac_g in ("male", "female"):
                    gender = ac_g
            if self.voice in ["auto_detect", "auto_multi_voice", "auto", None, ""]:
                if gender == "female":
                    voice_to_use = "km-KH-SreymomNeural"
                elif gender == "male":
                    voice_to_use = "km-KH-PisethNeural"
                else:
                    voice_to_use = "km-KH-PisethNeural"
            else:
                voice_to_use = self.voice

            out_mp3 = temp_dir / f"seg_{i:04d}.mp3"
            out_wav = temp_dir / f"seg_{i:04d}.wav"

            async with semaphore:
                for attempt in range(attempts):
                    try:
                        communicate = edge_tts.Communicate(text=clean_text, voice=voice_to_use)
                        # A stalled Edge-TTS connection used to wait forever and freeze the whole episode
                        # (0-byte seg_xxxx.mp3, video never rendered). Give up on the attempt instead.
                        await asyncio.wait_for(communicate.save(str(out_mp3)), timeout=TTS_TIMEOUT_S)

                        # Convert MP3 to 44.1kHz Stereo PCM WAV and trim Edge-TTS leading/trailing silence padding
                        trim_filter = (
                            "silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB,"
                            "areverse,silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB,areverse"
                        )
                        cmd = [
                            self.ffmpeg_bin, "-y",
                            "-i", str(out_mp3),
                            "-af", trim_filter,
                            "-ar", "44100",
                            "-ac", "2",
                            str(out_wav)
                        ]
                        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                        # Safety fallback without silence removal if clip became too tiny
                        if not out_wav.exists() or out_wav.stat().st_size <= 1500:
                            cmd_plain = [
                                self.ffmpeg_bin, "-y",
                                "-i", str(out_mp3),
                                "-ar", "44100",
                                "-ac", "2",
                                str(out_wav)
                            ]
                            subprocess.run(cmd_plain, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                        if out_wav.exists() and out_wav.stat().st_size > 500:
                            return out_wav
                    except Exception as e:
                        reason = "timeout" if isinstance(e, asyncio.TimeoutError) else (str(e) or type(e).__name__)
                        logger.warning(f"TTS attempt {attempt+1}/{attempts} failed for segment {i} ({reason})")
                        try:
                            out_mp3.unlink(missing_ok=True)  # never reuse a half-written file
                        except Exception:
                            pass
                        # Edge-TTS intermittently returns NoAudioReceived / throttles; back off 0.6s, 1.2s, 2.4s...
                        await asyncio.sleep(0.6 * (2 ** attempt))
            return _FAILED

        semaphore = asyncio.Semaphore(6)
        tasks = [_synthesize_single(i, seg, semaphore, 4) for i, seg in enumerate(segments)]
        snippet_files = list(await asyncio.gather(*tasks))

        # Second chance for lines that failed: one at a time, after a pause (the server was
        # usually just throttling the burst of parallel requests).
        missing = [i for i, f in enumerate(snippet_files) if f is _FAILED and not self._untranslated(segments[i])]
        if missing:
            logger.warning(f"TTS: {len(missing)} line(s) failed, retrying them slowly...")
            await asyncio.sleep(3.0)
            slow = asyncio.Semaphore(1)
            for i in missing:
                snippet_files[i] = await _synthesize_single(i, segments[i], slow, 3)

        # Third chance: Microsoft's Khmer voices randomly return "No audio" for some longer sentences
        # while short phrases almost always work (measured: whole line 0/6, its two halves 3/6 and 5/6,
        # single words 6/6). Speak the line in shorter pieces and join them.
        missing = [i for i, f in enumerate(snippet_files) if f is _FAILED and not self._untranslated(segments[i])]
        if missing:
            logger.warning(f"TTS: {len(missing)} line(s) still failing, speaking them in shorter pieces...")
            for i in missing:
                got = await self._synthesize_in_parts(edge_tts, i, segments[i], temp_dir)
                if got is not None:
                    snippet_files[i] = got

        for i, f in enumerate(snippet_files):
            if f is _FAILED:
                # Fallback silence if network/tts failed
                seg = segments[i]
                self.failed_segments.append(int(seg.get("index", i + 1)))
                fallback_file = temp_dir / f"seg_{i:04d}_fallback.wav"
                self._generate_silence(max(0.5, seg.get("duration", 1.0)), fallback_file)
                snippet_files[i] = fallback_file
        return snippet_files

    # ---- fallback: speak a failing line in shorter pieces -------------------------------------
    @staticmethod
    def _clean_text(seg) -> str:
        return (seg.get("text", "").strip().replace("[ប្រុស]", "").replace("[ស្រី]", "")
                .replace("[Male]", "").replace("[Female]", "").strip())

    @classmethod
    def _untranslated(cls, seg) -> bool:
        t = cls._clean_text(seg)
        return any("一" <= c <= "鿿" for c in t) and not any("ក" <= c <= "៿" for c in t)

    def _voice_for(self, seg) -> str:
        if self.voice not in ["auto_detect", "auto_multi_voice", "auto", None, ""]:
            return self.voice
        gender = seg.get("gender", "auto")
        if gender not in ("male", "female"):
            ac_g = seg.get("acoustic_gender", "unknown")
            gender = ac_g if ac_g in ("male", "female") else gender
        return "km-KH-SreymomNeural" if gender == "female" else "km-KH-PisethNeural"

    @staticmethod
    def _cluster_starts(text: str) -> list:
        """Indexes where a Khmer syllable cluster (or any non-Khmer char) starts: safe places to cut."""
        out = []
        for k, ch in enumerate(text):
            o = ord(ch)
            prev = ord(text[k - 1]) if k else 0
            khmer_base = 0x1780 <= o <= 0x17B3
            if k == 0 or (khmer_base and prev != 0x17D2) or not (0x1780 <= o <= 0x17FF):
                out.append(k)
        return out

    @classmethod
    def _halve(cls, text: str):
        """Split near the middle: at a space / punctuation if possible, else at a syllable boundary."""
        mid = len(text) / 2
        seps = [k + 1 for k, ch in enumerate(text[:-1]) if ch in " ​។៕!?,.;:"]
        cand = [k for k in seps if 0 < k < len(text)]
        if not cand:
            cand = [k for k in cls._cluster_starts(text) if 0 < k < len(text)]
        if not cand:
            return None
        cut = min(cand, key=lambda k: abs(k - mid))
        a, b = text[:cut].strip(), text[cut:].strip()
        return (a, b) if a and b else None

    async def _tts_to_wav(self, edge_tts, text: str, voice: str, mp3: Path, wav: Path, attempts: int) -> bool:
        for attempt in range(attempts):
            try:
                await asyncio.wait_for(edge_tts.Communicate(text=text, voice=voice).save(str(mp3)), timeout=TTS_TIMEOUT_S)
                subprocess.run([self.ffmpeg_bin, "-y", "-i", str(mp3), "-ar", "44100", "-ac", "2", str(wav)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if wav.exists() and wav.stat().st_size > 500:
                    return True
            except Exception:
                try:
                    mp3.unlink(missing_ok=True)
                except Exception:
                    pass
                await asyncio.sleep(0.5 * (attempt + 1))
        return False

    async def _synthesize_in_parts(self, edge_tts, i: int, seg: dict, temp_dir: Path):
        text, voice = self._clean_text(seg), self._voice_for(seg)
        if len(self._cluster_starts(text)) < 2:
            return None
        parts_out = []

        async def speak(t: str, depth: int) -> bool:
            n = len(parts_out)
            mp3, wav = temp_dir / f"seg_{i:04d}_p{n:02d}.mp3", temp_dir / f"seg_{i:04d}_p{n:02d}.wav"
            if depth > 0 and await self._tts_to_wav(edge_tts, t, voice, mp3, wav, 3):
                parts_out.append(wav)
                return True
            halves = self._halve(t) if depth < 4 else None
            if not halves:
                return False
            return await speak(halves[0], depth + 1) and await speak(halves[1], depth + 1)

        if not await speak(text, 0) or not parts_out:
            logger.warning(f"TTS: segment {i} failed even in short pieces")
            return None
        out_wav = temp_dir / f"seg_{i:04d}.wav"
        trim = ("silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB,areverse,"
                "silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB,areverse")
        inputs, chain = [], ""
        for n, w in enumerate(parts_out):
            inputs += ["-i", str(w)]
            chain += f"[{n}:a]{trim},apad=pad_dur=0.06[p{n}];"
        chain += "".join(f"[p{n}]" for n in range(len(parts_out))) + f"concat=n={len(parts_out)}:v=0:a=1[out]"
        r = subprocess.run([self.ffmpeg_bin, "-y", *inputs, "-filter_complex", chain, "-map", "[out]",
                            "-ar", "44100", "-ac", "2", str(out_wav)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 500:
            logger.info(f"TTS: segment {i} recovered in {len(parts_out)} piece(s)")
            return out_wav
        return None

    def _get_audio_duration(self, audio_file: Path) -> float:
        """Returns audio duration rapidly via wave module or ffmpeg fallback"""
        if not audio_file or not audio_file.exists():
            return 1.0
        try:
            with wave.open(str(audio_file), 'rb') as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return float(frames) / float(rate)
        except Exception:
            pass

        cmd = [self.ffmpeg_bin, "-i", str(audio_file)]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for line in (res.stderr or "").splitlines():
            if "Duration:" in line:
                try:
                    time_str = line.split("Duration:")[1].split(",")[0].strip()
                    parts = time_str.split(":")
                    return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
                except Exception:
                    pass
        return 1.0

    def _generate_silence(self, duration: float, out_path: Path):
        """Generates stereo silent WAV audio of exact duration"""
        out_path.parent.mkdir(parents=True, exist_ok=True)
        dur = max(0.01, duration)
        cmd = [
            self.ffmpeg_bin, "-y",
            "-f", "lavfi",
            "-i", "anullsrc=r=44100:cl=stereo",
            "-t", f"{dur:.3f}",
            "-acodec", "pcm_s16le",
            str(out_path)
        ]
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def _adjust_speed(self, in_file: Path, out_file: Path, speed: float):
        """Adjusts audio speed cleanly with chained FFmpeg atempo"""
        speed_factor = max(0.5, min(2.4, float(speed)))
        filters = []
        rem = speed_factor
        while rem > 2.0:
            filters.append("atempo=2.0")
            rem /= 2.0
        while rem < 0.5:
            filters.append("atempo=0.5")
            rem /= 0.5
        filters.append(f"atempo={rem:.3f}")
        cmd = [
            self.ffmpeg_bin, "-y",
            "-i", str(in_file),
            "-filter:a", ",".join(filters),
            "-ar", "44100",
            "-ac", "2",
            str(out_file)
        ]
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    @staticmethod
    def _read_pcm_stereo_44100(wav_path: Path):
        """Reads a 16-bit 44.1kHz WAV file into a float32 stereo (N, 2) numpy array."""
        import numpy as np
        with wave.open(str(wav_path), "rb") as wf:
            ch = wf.getnchannels()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
        if not raw:
            return np.zeros((0, 2), dtype=np.float32)
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if ch == 2:
            return arr.reshape(-1, 2)
        elif ch == 1:
            return np.column_stack([arr, arr])
        return arr.reshape(-1, ch)[:, :2]

    def _composite_timeline(
        self, 
        snippet_files: list, 
        segments: list, 
        total_duration: float, 
        output_vocals_path: Path,
        temp_dir: Path
    ) -> Path:
        """
        Builds the continuous master vocal track using sample-accurate timeline placement.
        Each snippet is placed at its exact timestamp (`start_sec`), preventing ANY cumulative
        drift across episodes while using look-ahead gap allowance to avoid robotic speedups.
        """
        import numpy as np

        sample_rate = 44100
        output_vocals_path.parent.mkdir(parents=True, exist_ok=True)

        if not any(snippet_files):
            self._generate_silence(max(1.0, total_duration), output_vocals_path)
            return output_vocals_path

        # Collect valid snippets sorted chronologically by original segment start time
        valid_items = []
        for idx, (f, seg) in enumerate(zip(snippet_files, segments)):
            if f and Path(f).exists():
                start_sec = max(0.0, float(seg.get("start", 0.0)))
                end_sec = max(start_sec + 0.35, float(seg.get("end", start_sec + 1.0)))
                valid_items.append((idx, Path(f), start_sec, end_sec))

        if not valid_items:
            self._generate_silence(max(1.0, total_duration), output_vocals_path)
            return output_vocals_path

        valid_items.sort(key=lambda x: (x[2], x[0]))

        placed_clips = []
        max_end_sec = float(total_duration or 0.0)

        for pos, (orig_idx, f, start_sec, end_sec) in enumerate(valid_items):
            actual_dur = self._get_audio_duration(f)
            slot_dur = max(0.35, end_sec - start_sec)

            # Look ahead to next segment start so silent pauses can absorb slight overruns naturally
            if pos + 1 < len(valid_items):
                next_start = valid_items[pos + 1][2]
            else:
                next_start = max(float(total_duration or 0.0), end_sec + 0.8)

            trailing_gap = max(0.0, next_start - end_sec)
            grace = min(0.55, trailing_gap * 0.65)
            # Strict upper limit before next actor speaks
            hard_limit_dur = (
                max(slot_dur, next_start - start_sec - 0.05)
                if next_start > start_sec + 0.25
                else slot_dur
            )
            target_fit_dur = min(hard_limit_dur, slot_dur + grace)

            clip_file = f
            if actual_dur > target_fit_dur + 0.05:
                speed = min(2.25, actual_dur / max(0.35, target_fit_dur))
                if speed > 1.03:
                    adj_file = temp_dir / f"adj_{orig_idx:04d}.wav"
                    self._adjust_speed(f, adj_file, speed)
                    if adj_file.exists() and adj_file.stat().st_size > 500:
                        clip_file = adj_file

            clip_dur = self._get_audio_duration(clip_file)
            placed_clips.append((clip_file, start_sec, hard_limit_dur))
            max_end_sec = max(max_end_sec, start_sec + min(clip_dur, hard_limit_dur + 0.15))

        total_frames = max(sample_rate, int(round(max(float(total_duration or 0.0), max_end_sec) * sample_rate)))
        timeline = np.zeros((total_frames, 2), dtype=np.float32)
        fade_len = int(0.012 * sample_rate)  # 12ms micro fade to prevent clicks

        for clip_file, start_sec, hard_limit_dur in placed_clips:
            samples = self._read_pcm_stereo_44100(clip_file)
            if len(samples) == 0:
                continue

            # Trim overshoot past next speaker cue cleanly with short fade-out
            max_frames = int(round((hard_limit_dur + 0.04) * sample_rate))
            if len(samples) > max_frames > fade_len * 2:
                samples = samples[:max_frames].copy()
                tail_fade = min(int(0.025 * sample_rate), len(samples))
                samples[-tail_fade:] *= np.linspace(1.0, 0.0, tail_fade, dtype=np.float32)[:, None]

            # Apply micro fade-in/out
            fl = min(fade_len, len(samples) // 4)
            if fl > 1:
                samples[:fl] *= np.linspace(0.0, 1.0, fl, dtype=np.float32)[:, None]
                samples[-fl:] *= np.linspace(1.0, 0.0, fl, dtype=np.float32)[:, None]

            start_frame = int(round(start_sec * sample_rate))
            if start_frame >= total_frames:
                continue
            end_frame = min(total_frames, start_frame + len(samples))
            usable = end_frame - start_frame
            if usable > 0:
                timeline[start_frame:end_frame] += samples[:usable]

        # Clamp safely and write standard 16-bit 44.1kHz Stereo PCM WAV
        pcm_out = np.clip(timeline, -32768.0, 32767.0).astype(np.int16)
        with wave.open(str(output_vocals_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_out.tobytes())

        logger.info(f"Sample-accurate master vocal track generated: {output_vocals_path} ({len(placed_clips)} clips, 0 drift)")
        return output_vocals_path

    def _fallback_timeline(self, snippets: list, total_duration: float, output_path: Path):
        """Simple concatenation fallback"""
        if snippets and Path(snippets[0]).exists():
            shutil.copy2(snippets[0], output_path)
        else:
            self._generate_silence(max(1.0, total_duration), output_path)
