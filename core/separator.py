"""
Demucs Vocal & Music Isolation Engine
Separates audio into:
- vocals.wav (spoken dialogue / vocals)
- no_vocals.wav (background music & sound effects)
"""
import sys
import shutil
import subprocess
from pathlib import Path
from utils.logger import setup_logger
from utils.no_console import console_python

logger = setup_logger("AudioSeparator")

class AudioSeparator:
    # htdemucs (2 stems) measured at ~1.17 GB VRAM peak on an RTX 4050 incl. CUDA context
    MIN_FREE_VRAM_GB = 1.45

    def __init__(self, model_name: str = "htdemucs", device: str = "auto"):
        self.model_name = model_name
        self.device = device

    def separate_vocals(self, audio_path: Path, output_dir: Path) -> dict:
        """
        Runs Demucs vocal separation.
        Returns dictionary: {'vocals': Path, 'background': Path}
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        vocals_target = output_dir / "vocals.wav"
        bg_target = output_dir / "no_vocals.wav"

        logger.info(f"Starting Demucs separation for: {audio_path.name}")
        
        # Protect 4-6GB GPUs: if Whisper holds CUDA VRAM and free VRAM < 2.2GB, run Demucs on CPU safely
        # NOTE: never call torch.cuda here. This runs on QThreadPool worker threads, and touching
        # CUDA from those threads crashed the whole app (access violation) or deadlocked it.
        # Demucs itself runs in a separate process; we only need the free VRAM, from nvidia-smi.
        demucs_device = self.device
        if demucs_device == "auto":
            free_gb = self._free_vram_gb()
            if free_gb is not None and free_gb < self.MIN_FREE_VRAM_GB:
                logger.info(f"Low free CUDA VRAM ({free_gb:.2f} GB) — running Demucs safely on CPU.")
                demucs_device = "cpu"

        # Build Demucs command
        cmd = [
            console_python(), "-m", "demucs.separate",
            "-n", self.model_name,
            "--two-stems=vocals",
            "-o", str(output_dir),
        ]
        if demucs_device in ("cpu", "cuda"):
            cmd.extend(["-d", demucs_device])
        cmd.append(str(audio_path))

        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 env=self._child_env(demucs_device))
            stem_name = audio_path.stem
            if demucs_device != "cpu" and not (output_dir / self.model_name / stem_name / "vocals.wav").exists():
                # GPU run failed (e.g. out of memory while another job used the GPU): retry on CPU
                # instead of falling back to "no separation".
                logger.warning(f"Demucs on GPU failed ({(res.stderr or '').strip()[-200:]}); retrying on CPU")
                cmd_cpu = [c for c in cmd if c != str(audio_path)]
                if "-d" in cmd_cpu:
                    k = cmd_cpu.index("-d")
                    del cmd_cpu[k:k + 2]
                cmd_cpu += ["-d", "cpu", str(audio_path)]
                res = subprocess.run(cmd_cpu, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                     env=self._child_env("cpu"))
            demucs_folder = output_dir / self.model_name / stem_name

            demucs_vocals = demucs_folder / "vocals.wav"
            demucs_no_vocals = demucs_folder / "no_vocals.wav"

            if demucs_vocals.exists() and demucs_no_vocals.exists():
                shutil.copy2(demucs_vocals, vocals_target)
                shutil.copy2(demucs_no_vocals, bg_target)
                logger.info(f"Demucs separation successful: {vocals_target}, {bg_target}")
                return {
                    "vocals": vocals_target,
                    "background": bg_target,
                    "fallback": False,
                }
            else:
                logger.warning(f"Demucs output files not found in {demucs_folder}. Using fallback.")
                return self._fallback_separation(audio_path, output_dir)

        except Exception as e:
            logger.error(f"Demucs separation error: {e}. Using fallback separation.")
            return self._fallback_separation(audio_path, output_dir)

    @staticmethod
    def _child_env(device: str) -> dict:
        """On CPU, let Demucs use about half of the cores, not all of them (keeps the PC usable and cooler)."""
        import os
        env = dict(os.environ)
        if device == "cpu":
            n = str(max(2, (os.cpu_count() or 4) // 2))
            env.update(OMP_NUM_THREADS=n, MKL_NUM_THREADS=n)
        return env

    @staticmethod
    def _free_vram_gb():
        """Free memory (GB) of the first NVIDIA GPU via nvidia-smi, or None if unavailable. Thread-safe."""
        try:
            flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
            res = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=8, creationflags=flags,
            )
            if res.returncode == 0 and res.stdout.strip():
                return float(res.stdout.strip().splitlines()[0]) / 1024.0
        except Exception:
            pass
        return None

    def _fallback_separation(self, audio_path: Path, output_dir: Path) -> dict:
        """
        Graceful fallback when Demucs is not installed or errors:
        Uses original audio as vocals and generates a soft-filtered audio as background.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        vocals_target = output_dir / "vocals.wav"
        bg_target = output_dir / "no_vocals.wav"

        shutil.copy2(audio_path, vocals_target)
        shutil.copy2(audio_path, bg_target)
        return {
            "vocals": vocals_target,
            "background": bg_target,
            "fallback": True,  # separation did not happen: "background" still contains the original voices
        }
