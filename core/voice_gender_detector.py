"""
Acoustic Speaker Gender Detector (Male vs Female)
Analyzes actual dialogue audio segments using bandpass-filtered vocal energy and a fast,
numba-free vectorized NumPy YIN F0 pitch estimator so Khmer multi-voice dubbing
(Piseth / Sreymom) accurately matches the real actor's voice.
"""
import wave
from pathlib import Path
import numpy as np
from utils.logger import setup_logger

logger = setup_logger("VoiceGenderDetector")


class VoiceGenderDetector:
    """Fast pure-NumPy/SciPy acoustic pitch (F0) analyzer for Male/Female speaker classification."""

    TARGET_SR = 16000
    MALE_MAX_HZ = 154.0
    FEMALE_MIN_HZ = 176.0

    def analyze_segments(self, audio_path: Path, segments: list) -> list:
        """
        Annotates each segment in-place with:
        - `acoustic_gender`: 'male' | 'female' | 'unknown'
        - `pitch_hz`: float median voiced F0 (0.0 if unknown)
        - `gender_confidence`: float in [0.0, 1.0]
        """
        if not segments or not audio_path or not Path(audio_path).exists():
            return segments

        try:
            y, sr = self._load_bandpassed_mono(Path(audio_path))
        except Exception as e:
            logger.warning(f"Acoustic gender load failed ({e}); skipping audio pitch detection.")
            return segments

        if y is None or len(y) == 0:
            return segments

        male_cnt = 0
        female_cnt = 0
        unk_cnt = 0
        total_len = len(y)

        for seg in segments:
            start_s = max(0.0, float(seg.get("start", 0.0)))
            end_s = max(start_s, float(seg.get("end", start_s)))
            i0 = min(total_len, int(round(start_s * sr)))
            i1 = min(total_len, int(round(end_s * sr)))

            if i1 - i0 < int(0.14 * sr):
                seg["acoustic_gender"] = "unknown"
                seg["pitch_hz"] = 0.0
                seg["gender_confidence"] = 0.0
                unk_cnt += 1
                continue

            chunk = y[i0:i1]
            gender, pitch_hz, conf = self._classify_chunk(chunk, sr)
            seg["acoustic_gender"] = gender
            seg["pitch_hz"] = round(float(pitch_hz), 1)
            seg["gender_confidence"] = round(float(conf), 2)

            if gender == "male":
                male_cnt += 1
            elif gender == "female":
                female_cnt += 1
            else:
                unk_cnt += 1

        logger.info(
            f"Acoustic gender analysis on {len(segments)} segments: "
            f"Male={male_cnt}, Female={female_cnt}, Uncertain={unk_cnt}"
        )
        return segments

    def _load_bandpassed_mono(self, audio_path: Path):
        """Loads WAV audio as 16kHz center-channel mono float32 and bandpasses 85-3400 Hz."""
        from math import gcd
        from scipy.signal import butter, sosfiltfilt, resample_poly

        y = None
        orig_sr = self.TARGET_SR

        try:
            with wave.open(str(audio_path), "rb") as wf:
                ch = wf.getnchannels()
                orig_sr = wf.getframerate()
                sw = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
            if sw == 2 and raw:
                arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                if ch >= 2:
                    arr = arr.reshape(-1, ch)
                    # Center-channel average emphasizes dialogue mixed center over stereo BGM
                    y = np.mean(arr[:, :2], axis=1)
                else:
                    y = arr
        except Exception:
            y = None

        if y is None:
            from scipy.io import wavfile
            orig_sr, data = wavfile.read(str(audio_path))
            arr = data.astype(np.float32)
            if np.issubdtype(data.dtype, np.integer):
                arr /= float(np.iinfo(data.dtype).max)
            if arr.ndim == 2:
                y = np.mean(arr[:, :2], axis=1)
            else:
                y = arr

        if orig_sr != self.TARGET_SR and len(y) > 0:
            g = gcd(int(orig_sr), int(self.TARGET_SR))
            y = resample_poly(y, int(self.TARGET_SR) // g, int(orig_sr) // g).astype(np.float32)

        if len(y) > 32:
            sos = butter(4, [85.0, 3400.0], btype="bandpass", fs=self.TARGET_SR, output="sos")
            y = sosfiltfilt(sos, y).astype(np.float32)

        return y, self.TARGET_SR

    @staticmethod
    def _yin_f0_vectorized(chunk: np.ndarray, sr: int, fmin: float = 70.0, fmax: float = 360.0):
        """
        Pure-NumPy vectorized YIN pitch tracker (zero numba/librosa overhead).
        Returns (rms_per_frame, f0_per_frame).
        """
        frame_len = 1024
        hop_len = 256
        half = frame_len // 2  # 512

        if len(chunk) < frame_len:
            chunk = np.pad(chunk, (0, frame_len - len(chunk)))

        n_frames = 1 + (len(chunk) - frame_len) // hop_len
        # Build zero-copy strided frames view (n_frames, frame_len)
        shape = (n_frames, frame_len)
        strides = (chunk.strides[0] * hop_len, chunk.strides[0])
        frames = np.lib.stride_tricks.as_strided(chunk, shape=shape, strides=strides).astype(np.float32)

        rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)

        tau_min = max(2, int(sr / fmax))
        tau_max = min(half - 2, int(sr / fmin))

        # Fast squared difference function d[tau] = E0 + Et - 2*R(tau) via FFT
        x0 = frames[:, :half]
        e0 = np.sum(x0 * x0, axis=1, keepdims=True)
        cs = np.concatenate([np.zeros((n_frames, 1), dtype=np.float32), np.cumsum(frames * frames, axis=1)], axis=1)
        et = cs[:, half:half + tau_max + 1] - cs[:, :tau_max + 1]

        f1 = np.fft.rfft(x0, n=frame_len, axis=1)
        f2 = np.fft.rfft(frames, n=frame_len, axis=1)
        ac = np.fft.irfft(np.conj(f1) * f2, n=frame_len, axis=1)[:, :tau_max + 1]

        diff = np.maximum(0.0, e0 + et - 2.0 * ac)

        # Cumulative Mean Normalized Difference Function (CMNDF)
        cmndf = np.ones_like(diff)
        cumsum_d = np.cumsum(diff[:, 1:], axis=1)
        lags = np.arange(1, tau_max + 1, dtype=np.float32)[None, :]
        cmndf[:, 1:] = diff[:, 1:] / (cumsum_d / lags + 1e-12)

        # Pick first local minimum below threshold inside [tau_min, tau_max]
        f0 = np.zeros(n_frames, dtype=np.float32)
        thresh = 0.16
        sub = cmndf[:, tau_min:tau_max + 1]
        for fi in range(n_frames):
            row = sub[fi]
            below = np.where(row < thresh)[0]
            if len(below) > 0:
                idx = below[0]
                while idx + 1 < len(row) and row[idx + 1] < row[idx]:
                    idx += 1
                tau = tau_min + idx
            else:
                idx = int(np.argmin(row))
                if row[idx] > 0.42:
                    continue
                tau = tau_min + idx

            # Parabolic interpolation for sub-sample accuracy
            if 1 <= tau < tau_max:
                y_l = cmndf[fi, tau - 1]
                y_c = cmndf[fi, tau]
                y_r = cmndf[fi, tau + 1]
                denom = 2.0 * (2.0 * y_c - y_l - y_r)
                if abs(denom) > 1e-8:
                    tau_refined = tau + (y_l - y_r) / denom
                else:
                    tau_refined = float(tau)
            else:
                tau_refined = float(tau)

            if tau_refined > 0:
                f0[fi] = sr / tau_refined

        return rms, f0

    def _classify_chunk(self, chunk: np.ndarray, sr: int):
        """Estimates voiced fundamental pitch across active speech frames."""
        rms, f0 = self._yin_f0_vectorized(chunk, sr, fmin=70.0, fmax=360.0)
        if len(rms) == 0 or float(np.max(rms)) < 0.008:
            return "unknown", 0.0, 0.0

        energy_thresh = max(0.010, float(np.percentile(rms, 45)))
        valid_mask = (rms >= energy_thresh) & (f0 >= 80.0) & (f0 <= 330.0)
        valid_f0 = f0[valid_mask]

        if len(valid_f0) < 3:
            loose_mask = (rms >= float(np.max(rms)) * 0.25) & (f0 >= 80.0) & (f0 <= 330.0)
            valid_f0 = f0[loose_mask]

        if len(valid_f0) < 2:
            return "unknown", 0.0, 0.0

        median_f0 = float(np.median(valid_f0))
        spread = float(np.std(valid_f0)) if len(valid_f0) > 2 else 0.0
        n_frames = len(valid_f0)

        stability_bonus = 0.08 if spread < 35.0 else 0.0
        frame_factor = min(1.0, n_frames / 8.0)

        if median_f0 <= self.MALE_MAX_HZ:
            dist = min(1.0, (self.MALE_MAX_HZ - median_f0) / 30.0)
            conf = min(0.98, 0.62 + 0.28 * dist + 0.08 * frame_factor + stability_bonus - (0.08 if spread >= 55.0 else 0.0))
            return "male", median_f0, max(0.50, conf)

        if median_f0 >= self.FEMALE_MIN_HZ:
            dist = min(1.0, (median_f0 - self.FEMALE_MIN_HZ) / 35.0)
            conf = min(0.98, 0.62 + 0.28 * dist + 0.08 * frame_factor + stability_bonus - (0.08 if spread >= 55.0 else 0.0))
            return "female", median_f0, max(0.50, conf)

        # Borderline / overlap pitch range (154 - 176 Hz): weak prior only, let LLM context decide
        if median_f0 < 163.0:
            return "male", median_f0, 0.42
        if median_f0 > 167.0:
            return "female", median_f0, 0.42
        return "unknown", median_f0, 0.0
