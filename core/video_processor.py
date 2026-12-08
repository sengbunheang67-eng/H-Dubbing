"""
Core Video & Audio Processor using FFmpeg
Handles:
1. Audio extraction from source video (video.mp4 -> audio.wav)
2. Audio speed adjustment (atempo filter)
3. Audio track mixing (dubbed vocals + background music)
4. Advanced Post-Processing & Presets:
   - Aspect ratio conversion (9:16 TikTok with blurred background, 9:16 Crop, 1:1 Square)
   - Blur Mask overlay to hide old subtitles / logos
   - Watermark text & channel branding
   - Burn Khmer subtitles (khmer.srt) directly onto the video
5. Final video export (output_dubbed.mp4)
"""
import re
import os
import subprocess
import json
from pathlib import Path
from utils.ffmpeg_helper import get_ffmpeg_path
from utils.logger import setup_logger

logger = setup_logger("VideoProcessor")

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
SUBTITLE_FONT = "Battambang"   # assets/fonts/Battambang-Bold.ttf (SIL OFL), same look on every PC
_GENDER_TAG = re.compile(r"^[ \t]*\[(?:ប្រុស|ស្រី|Male|Female)\][ \t]*", re.MULTILINE)


def filter_path(p) -> str:
    """Path written inside an FFmpeg filter argument (forward slashes, escaped drive colon)."""
    return str(Path(p).resolve()).replace("\\", "/").replace(":", "\\:")


def strip_gender_tags(text: str) -> str:
    return _GENDER_TAG.sub("", text or "")


def write_clean_srt(src: Path, dst: Path) -> Path:
    """Copy of an SRT without the internal [ប្រុស]/[ស្រី] voice tags (they must never be shown)."""
    try:
        Path(dst).write_text(strip_gender_tags(Path(src).read_text(encoding="utf-8")), encoding="utf-8")
        return Path(dst)
    except Exception as e:
        logger.warning(f"Could not clean subtitle tags: {e}")
        return Path(src)


def subtitle_style(options: dict, out_w: int, out_h: int, blur_rect: dict = None) -> str:
    """
    libass force_style for the Khmer subtitles. Sizes are in libass script units (PlayResY = 288 for
    SRT), computed from the real frame so text is the same visual size in 16:9 and 9:16.
    Styles: "outline" (white/yellow text, black outline) or "box" (one soft dark box per subtitle).
    With a Blur Mask, the subtitle sits in the middle of the blurred band (over the old subtitles).
    """
    w, h = (out_w or 1920), (out_h or 1080)
    size = {"small": 0.82, "medium": 1.0, "large": 1.22}.get(str(options.get("subtitle_size", "medium")), 1.0)
    portrait = h > w
    line_px = 0.060 * min(w, h) * size * (1.15 if portrait else 1.0)   # glyph height in pixels
    fs = max(6.0, line_px * 288.0 / h)
    if blur_rect:
        band_mid = (float(blur_rect["y"]) + float(blur_rect["h"]) / 2) * h
        bottom_px = max(4.0, h - band_mid - line_px * 0.7)
    else:
        bottom_px = h * (0.20 if portrait else 0.055)       # above TikTok's caption UI in 9:16
    margin_v = int(round(bottom_px * 288.0 / h))
    margin_lr = int(round(0.06 * w * 288.0 / h))
    color = str(options.get("subtitle_color", "&H00FFFFFF") or "&H00FFFFFF")
    common = (f"FontName={SUBTITLE_FONT},Bold=1,FontSize={fs:.1f},PrimaryColour={color},Alignment=2,"
              f"MarginV={margin_v},MarginL={margin_lr},MarginR={margin_lr},WrapStyle=0")
    if str(options.get("subtitle_style", "outline")) == "box":
        return common + f",BorderStyle=4,BackColour=&H5A000000,OutlineColour=&H5A000000,Outline={fs * 0.12:.2f},Shadow=0"
    return common + f",BorderStyle=1,OutlineColour=&H00000000,BackColour=&H96000000,Outline={fs * 0.10:.2f},Shadow={fs * 0.05:.2f}"


# ---- Blur Mask geometry (shared with the preview in ui/components/overlay_canvas.py) ----------
def video_content_rect(aspect_ratio: str, src_w: float, src_h: float, out_w: float, out_h: float) -> tuple:
    """Where the actual video picture sits inside the output frame (x, y, w, h) in output pixels."""
    if aspect_ratio in ("9:16_blur_bg", "16:9") and src_w and src_h:
        s = min(out_w / src_w, out_h / src_h)
        w, h = src_w * s, src_h * s
        return (out_w - w) / 2, (out_h - h) / 2, w, h
    return 0.0, 0.0, float(out_w), float(out_h)


def default_blur_rect(aspect_ratio: str, src_w: float, src_h: float, blur_height=0.18) -> dict:
    """Default band = bottom part of the VIDEO picture (in 9:16 TikTok mode that is above the blurred
    background, where the old subtitles actually are), as normalized output coordinates."""
    out_w, out_h = VideoProcessor.output_frame_size(aspect_ratio, int(src_w or 0), int(src_h or 0))
    if not out_w or not out_h:
        out_w, out_h = 1.0, 1.0
    bh = max(0.05, min(0.45, float(blur_height or 0.18)))
    x, y, w, h = video_content_rect(aspect_ratio, src_w, src_h, out_w, out_h)
    return {"x": x / out_w, "y": (y + h * (1 - bh)) / out_h, "w": w / out_w, "h": h * bh / out_h}


def blur_geometry(rect: dict, out_w: int, out_h: int, strength=0.7) -> dict:
    """Pixel geometry of the feathered blur patch. Same numbers drive FFmpeg and the preview."""
    def ev(v):
        return int(v) // 2 * 2

    strength = max(0.2, min(1.0, float(strength if strength is not None else 0.7)))
    bx = min(max(0.0, float(rect["x"])), 0.98) * out_w
    by = min(max(0.0, float(rect["y"])), 0.98) * out_h
    bw = max(4.0, min(float(rect["w"]) * out_w, out_w - bx))
    bh = max(4.0, min(float(rect["h"]) * out_h, out_h - by))
    small = min(bw, bh)
    f = max(4.0, min(48.0, small * 0.18))                 # feather width
    px, py = ev(max(0.0, bx - f)), ev(max(0.0, by - f))
    pw = ev(min(out_w, bx + bw + f) - px)
    ph = ev(min(out_h, by + bh + f) - py)
    pw, ph = max(2, min(pw, ev(out_w - px))), max(2, min(ph, ev(out_h - py)))
    grow = f * 0.3                                          # edge of the box stays ~85% opaque
    # sides that touch the frame border are not faded (nothing behind them to fade into)
    x0 = (bx - px - grow) if bx > 2 else -3 * f
    y0 = (by - py - grow) if by > 2 else -3 * f
    x1 = (bx + bw - px + grow) if bx + bw < out_w - 2 else pw + 3 * f
    y1 = (by + bh - py + grow) if by + bh < out_h - 2 else ph + 3 * f
    k = max(3.0, small * 0.15 * strength / 0.7)            # downscale factor = blur strength
    return {
        "bx": bx, "by": by, "bw": bw, "bh": bh,
        "px": px, "py": py, "pw": pw, "ph": ph,
        "mx": int(x0), "my": int(y0), "mw": int(x1 - x0), "mh": int(y1 - y0),
        "msigma": max(1.5, f / 3.0),
        "sw": max(2, int(round(pw / k))), "sh": max(2, int(round(ph / k))),
        "sigma": max(1.5, k * 0.45), "k": k,
    }

class VideoProcessor:
    def __init__(self, ffmpeg_bin: str = None):
        self.ffmpeg_bin = ffmpeg_bin or get_ffmpeg_path()

    def extract_audio(self, video_path: Path, output_audio_path: Path, sample_rate: int = 44100) -> Path:
        """
        Extracts full-quality audio from video as WAV (16-bit PCM, 44.1kHz stereo).
        """
        output_audio_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            self.ffmpeg_bin, "-y",
            "-i", str(video_path),
            "-vn",
            "-acodec", "pcm_s16le",
            "-ar", str(sample_rate),
            "-ac", "2",
            str(output_audio_path)
        ]
        logger.info(f"Extracting audio: {' '.join(cmd)}")
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg audio extraction failed: {result.stderr}")
        return output_audio_path

    def get_media_duration(self, media_path: Path) -> float:
        """Returns duration of audio/video in seconds using ffprobe/ffmpeg"""
        cmd = [self.ffmpeg_bin, "-i", str(media_path)]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for line in result.stderr.splitlines():
            if "Duration:" in line:
                try:
                    time_str = line.split("Duration:")[1].split(",")[0].strip()
                    parts = time_str.split(":")
                    hours = float(parts[0])
                    minutes = float(parts[1])
                    seconds = float(parts[2])
                    return hours * 3600 + minutes * 60 + seconds
                except Exception:
                    pass
        return 0.0

    def adjust_audio_speed(self, input_path: Path, output_path: Path, speed_factor: float) -> Path:
        """Adjusts audio playback speed using FFmpeg atempo filter"""
        speed_factor = max(0.5, min(3.0, speed_factor))
        filters = []
        rem = speed_factor
        while rem > 2.0:
            filters.append("atempo=2.0")
            rem /= 2.0
        while rem < 0.5:
            filters.append("atempo=0.5")
            rem /= 0.5
        filters.append(f"atempo={rem:.3f}")
        filter_str = ",".join(filters)

        cmd = [
            self.ffmpeg_bin, "-y",
            "-i", str(input_path),
            "-filter:a", filter_str,
            "-vn",
            str(output_path)
        ]
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return output_path

    def get_video_size(self, video_path: Path) -> tuple:
        """Returns (width, height) of the first video stream, or (0, 0) if unknown."""
        try:
            res = subprocess.run([self.ffmpeg_bin, "-hide_banner", "-i", str(video_path)],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 encoding="utf-8", errors="ignore")
            for line in res.stderr.splitlines():
                if "Video:" in line:
                    m = re.search(r"[ ,](\d{2,5})x(\d{2,5})[ ,\[]", line + " ")
                    if m:
                        return int(m.group(1)), int(m.group(2))
        except Exception as e:
            logger.warning(f"Could not read video size: {e}")
        return 0, 0

    @staticmethod
    def output_frame_size(aspect_ratio: str, src_w: int, src_h: int) -> tuple:
        """Frame size after the aspect-ratio stage (must match ui/components/overlay_canvas.output_size)."""
        if aspect_ratio == "9:16_blur_bg":
            return 1080, 1920
        if aspect_ratio == "16:9":
            return 1920, 1080
        if not src_w or not src_h:
            return 0, 0
        if aspect_ratio == "9:16_crop":
            return int(src_h * 9 / 16 / 2) * 2, src_h
        if aspect_ratio == "1:1":
            s_ = int(min(src_w, src_h) / 2) * 2
            return s_, s_
        return src_w, src_h

    def build_filter_complex_graph(self, options: dict, srt_path: Path = None, video_path: Path = None) -> tuple:
        """
        Builds a rock-solid FFmpeg -filter_complex video graph with explicit node labels.
        Supports:
        - Aspect ratio conversion (9:16 TikTok blurred BG, 9:16 Crop, 16:9, 1:1)
        - Anti-Copyright Video Effects (Flip, Zoom 1.06x, Color Boost, Vignette)
        - Subtitle Blur Mask
        - Text Watermark
        - Multi Logo PNG Image Overlays (static positions + animated moving overlay)
        - Burn Khmer Subtitles
        Returns (filter_complex_str, final_video_pad, logo_paths_list).
        If no video processing is needed, returns ("", "0:v:0", []).
        """
        aspect_ratio = options.get("aspect_ratio", "Original")
        blur_mask = bool(options.get("blur_mask", False))
        watermark_text = str(options.get("watermark_text", "")).strip()
        burn_subs = bool(options.get("burn_subtitles", False)) and srt_path and srt_path.exists()

        effect_flip = bool(options.get("effect_flip", False))
        effect_zoom = bool(options.get("effect_zoom", False))
        effect_color = bool(options.get("effect_color", False))
        effect_vignette = bool(options.get("effect_vignette", False))

        valid_logos = []
        for lg in options.get("multi_logos", []) or []:
            lp = str(lg.get("path", "")).strip()
            if lp and Path(lp).exists():
                valid_logos.append(lg)

        has_any_filter = any([
            aspect_ratio != "Original",
            blur_mask,
            bool(watermark_text),
            burn_subs,
            effect_flip,
            effect_zoom,
            effect_color,
            effect_vignette,
            len(valid_logos) > 0,
        ])
        if not has_any_filter:
            return "", "0:v:0", []

        # Output frame size: needed to place overlays that were positioned freely on the preview
        src_w, src_h = self.get_video_size(video_path) if video_path else (0, 0)
        out_w, out_h = self.output_frame_size(aspect_ratio, src_w, src_h)

        def even(v):
            return max(2, int(round(v / 2.0)) * 2)

        stages = []
        cur = "[0:v]"
        step_id = 0

        def next_pad(tag: str = "v") -> str:
            nonlocal step_id
            step_id += 1
            return f"[{tag}{step_id}]"

        # Normalize video PTS to 0.000s so dubbed audio & visual frames stay locked in sync
        pts_pad = next_pad("pts")
        stages.append(f"{cur}setpts=PTS-STARTPTS{pts_pad}")
        cur = pts_pad

        # 1. Anti-Copyright Effects BEFORE framing/overlays (or on base video)
        simple_fx = []
        keep = max(0, min(40, int(options.get("flip_keep_sub", 14)))) / 100.0 if effect_flip else 0
        if keep:
            # Mirror only the picture above the bottom band, so the video's own subtitles stay
            # readable. crop + vstack costs almost nothing compared with blending a masked overlay.
            top_in, band_in = next_pad("fl_t"), next_pad("fl_s")
            top, band, out_pad = next_pad("fl_f"), next_pad("fl_b"), next_pad("fl")
            band_h = f"trunc(ih*{keep:.2f}/2)*2"
            stages.append(f"{cur}split{top_in}{band_in}")
            stages.append(f"{top_in}crop=iw:ih-{band_h}:0:0,hflip{top}")
            stages.append(f"{band_in}crop=iw:{band_h}:0:ih-oh{band}")
            stages.append(f"{top}{band}vstack{out_pad}")
            cur = out_pad
        elif effect_flip:
            simple_fx.append("hflip")
        if effect_zoom:
            simple_fx.append("scale=trunc(iw*1.06/2)*2:trunc(ih*1.06/2)*2,crop=trunc(iw/1.06/2)*2:trunc(ih/1.06/2)*2")
        if effect_color:
            simple_fx.append("eq=contrast=1.06:saturation=1.14:brightness=0.02")
        if effect_vignette:
            simple_fx.append("vignette=PI/5")
        if simple_fx:
            out_pad = next_pad("fx")
            stages.append(f"{cur}{','.join(simple_fx)}{out_pad}")
            cur = out_pad

        # 2. Aspect Ratio
        if aspect_ratio == "9:16_blur_bg":
            bg_in = next_pad("ar_s1")
            fg_in = next_pad("ar_s2")
            bg_out = next_pad("ar_bg")
            fg_out = next_pad("ar_fg")
            ar_out = next_pad("ar")
            stages.append(f"{cur}split{bg_in}{fg_in}")
            # Smooth background: blur at 1/4 size (soft, no box artifacts, ~10x cheaper), slightly dimmed
            stages.append(
                f"{bg_in}format=gbrp,scale=216:384:force_original_aspect_ratio=increase:flags=area,crop=216:384,"
                f"gblur=sigma=9:steps=2,scale=1080:1920:flags=bicubic,eq=brightness=-0.06:saturation=1.1{bg_out}"
            )
            stages.append(f"{fg_in}scale=1080:1920:force_original_aspect_ratio=decrease{fg_out}")
            stages.append(f"{bg_out}{fg_out}overlay=(W-w)/2:(H-h)/2{ar_out}")
            cur = ar_out
        elif aspect_ratio == "9:16_crop":
            out_pad = next_pad("ar")
            stages.append(f"{cur}crop=trunc(ih*(9/16)/2)*2:ih{out_pad}")
            cur = out_pad
        elif aspect_ratio == "1:1":
            out_pad = next_pad("ar")
            stages.append(f"{cur}crop=trunc(min(iw\\,ih)/2)*2:trunc(min(iw\\,ih)/2)*2{out_pad}")
            cur = out_pad
        elif aspect_ratio == "16:9":
            out_pad = next_pad("ar")
            stages.append(f"{cur}scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2{out_pad}")
            cur = out_pad

        # 3. Blur Mask (hide old subtitles / bottom logos)
        #    Smooth gaussian "frosted" blur with soft (feathered) edges instead of a hard-edged box.
        blur_rect = options.get("blur_rect") if blur_mask else None
        if blur_mask and not blur_rect and out_w and out_h:
            blur_rect = default_blur_rect(aspect_ratio, src_w, src_h, options.get("blur_height", 0.18))
        if blur_mask and blur_rect and out_w and out_h:
            g = blur_geometry(blur_rect, out_w, out_h, options.get("blur_strength", 0.7))
            bm_base, bm_sub = next_pad("bm_b"), next_pad("bm_s")
            bm_p1, bm_p2 = next_pad("bm_p"), next_pad("bm_q")
            bm_blur, bm_mask = next_pad("bm_bl"), next_pad("bm_m")
            bm_area, bm_out = next_pad("bm_a"), next_pad("bm")
            stages.append(f"{cur}split{bm_base}{bm_sub}")
            stages.append(f"{bm_sub}crop={g['pw']}:{g['ph']}:{g['px']}:{g['py']},split{bm_p1}{bm_p2}")
            # downscale -> gaussian -> upscale: strong, even blur that fully hides text, and cheap
            stages.append(
                f"{bm_p1}format=gbrp,scale={g['sw']}:{g['sh']}:flags=area,gblur=sigma=0.8,"  # RGB: tiny YUV420 frames turned green
                
                f"scale={g['pw']}:{g['ph']}:flags=bicubic,gblur=sigma={g['sigma']:.1f}:steps=2,format=yuva420p{bm_blur}"
            )
            # feathered alpha mask (full range 0..255)
            stages.append(
                f"{bm_p2}format=gray,drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill,"
                f"drawbox=x={g['mx']}:y={g['my']}:w={g['mw']}:h={g['mh']}:color=white:t=fill,"
                f"gblur=sigma={g['msigma']:.1f},lut=c0='clip((val-16)*255/219\\,0\\,255)'{bm_mask}"
            )
            stages.append(f"{bm_blur}{bm_mask}alphamerge{bm_area}")
            stages.append(f"{bm_base}{bm_area}overlay={g['px']}:{g['py']}{bm_out}")
            cur = bm_out
        elif blur_mask:
            # Frame size unknown (could not probe the video): classic bottom band
            blur_height = max(0.05, min(0.45, float(options.get("blur_height", 0.18))))
            blur_y = 1.0 - blur_height
            bm_base = next_pad("bm_b")
            bm_sub = next_pad("bm_s")
            bm_area = next_pad("bm_a")
            bm_out = next_pad("bm")
            stages.append(f"{cur}split{bm_base}{bm_sub}")
            stages.append(
                f"{bm_sub}crop=iw:trunc(ih*{blur_height:.2f}/2)*2:0:trunc(ih*{blur_y:.2f}/2)*2,"
                f"gblur=sigma=22:steps=3{bm_area}"
            )
            stages.append(f"{bm_base}{bm_area}overlay=0:H*{blur_y:.2f}{bm_out}")
            cur = bm_out

        # 4. Text Watermark (supports custom Font, Style, Color, Size & Position)
        if watermark_text:
            pos = options.get("watermark_pos", "top_right")
            font_size = max(10, min(220, int(options.get("watermark_size", 24))))
            wm_layout = options.get("watermark_layout") if pos == "custom" else None
            if wm_layout and out_h:
                font_size = max(6, int(round(float(wm_layout["size"]) * out_h)))
            wm_font = str(options.get("watermark_font", "") or "").strip()
            wm_style = str(options.get("watermark_style", "glass_box") or "glass_box")
            wm_color = str(options.get("watermark_color", "white") or "white")

            # Auto-pick an installed Khmer font if text contains Khmer script and no font chosen
            if not wm_font and any("\u1780" <= ch <= "\u17ff" for ch in watermark_text):
                windir_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
                for cand in ("Battambang-Bold.ttf", "Moul.ttf", "NotoSansKhmer-Bold.ttf", "KhmerOSBattambang-Bold.ttf"):
                    if (windir_fonts / cand).exists():
                        wm_font = str(windir_fonts / cand)
                        break

            coord_map = {
                "top_right": "x=w-tw-25:y=25",
                "top_left": "x=25:y=25",
                "bottom_right": "x=w-tw-25:y=h-th-25",
                "bottom_left": "x=25:y=h-th-25",
                "center_top": "x=(w-tw)/2:y=25",
                "moving": "x='(w-tw)/2 + (w-tw)*0.35*sin(t*0.5)':y='25 + (h-th)*0.08*(1+cos(t*0.7))'",
            }
            coords = coord_map.get(pos, "x=w-tw-25:y=25")
            if wm_layout and out_w and out_h:
                coords = f"x={int(round(float(wm_layout['x']) * out_w))}:y={int(round(float(wm_layout['y']) * out_h))}"
            safe_text = watermark_text.replace("'", "").replace(":", "")

            font_part = ""
            if wm_font and Path(wm_font).exists():
                escaped_font = str(Path(wm_font).resolve()).replace("\\", "/").replace(":", "\\:")
                font_part = f"fontfile='{escaped_font}':text_shaping=1:"

            # Style mapping
            if wm_style == "outline_shadow":
                style_part = f"fontcolor={wm_color}@0.95:borderw=3:bordercolor=black@0.95:shadowx=2:shadowy=2:shadowcolor=black@0.85"
            elif wm_style == "neon_glow":
                style_part = f"fontcolor={wm_color}@0.98:borderw=4:bordercolor=#6366f1@0.85:shadowx=0:shadowy=0:shadowcolor=#ec4899@0.90"
            elif wm_style == "cinema_gold":
                gold_col = "#fde047" if wm_color == "white" else wm_color
                style_part = f"fontcolor={gold_col}@0.98:borderw=3:bordercolor=black@0.95:shadowx=3:shadowy=3:shadowcolor=#78350f@0.90"
            elif wm_style == "red_badge":
                style_part = f"fontcolor={wm_color}@0.98:box=1:boxcolor=#dc2626@0.88:boxborderw=8:shadowx=1:shadowy=1:shadowcolor=black@0.5"
            elif wm_style == "clean_shadow":
                style_part = f"fontcolor={wm_color}@0.90:shadowx=2:shadowy=2:shadowcolor=black@0.80"
            else:
                # Default: glass_box
                style_part = f"fontcolor={wm_color}@0.92:box=1:boxcolor=black@0.48:boxborderw=8:shadowx=1:shadowy=1:shadowcolor=black@0.4"

            txt_out = next_pad("txt")
            stages.append(
                f"{cur}drawtext={font_part}text='{safe_text}':fontsize={font_size}:{style_part}:{coords}{txt_out}"
            )
            cur = txt_out

        # 5. Burn Khmer Subtitles (bundled Khmer font, no [ប្រុស]/[ស្រី] tags, size relative to the frame)
        if burn_subs:
            burn_srt = write_clean_srt(srt_path, srt_path.with_name(srt_path.stem + "_burn.srt"))
            escaped_srt = filter_path(burn_srt)
            style = subtitle_style(options, out_w, out_h, blur_rect if blur_mask else None)
            fonts_dir = filter_path(FONTS_DIR) if FONTS_DIR.exists() else ""
            sub_out = next_pad("sub")
            stages.append(
                f"{cur}subtitles='{escaped_srt}'" + (f":fontsdir='{fonts_dir}'" if fonts_dir else "")
                + f":force_style='{style}'{sub_out}"
            )
            cur = sub_out

        # 6. Multi Logo PNG Overlays (input 0=video, input 1=audio, input 2+=logos)
        logo_paths = []
        for idx, lg in enumerate(valid_logos):
            inp_idx = 2 + idx
            logo_paths.append(Path(lg["path"]))
            width = max(32, min(600, int(lg.get("width", 130))))
            opacity = max(0.1, min(1.0, float(lg.get("opacity", 0.90))))
            lpos = lg.get("pos", "top_left")

            xy_map = {
                "top_left": "x=25:y=25",
                "top_right": "x=W-w-25:y=25",
                "bottom_left": "x=25:y=H-h-25",
                "bottom_right": "x=W-w-25:y=H-h-25",
                "center_top": "x=(W-w)/2:y=25",
                "moving": "x='(W-w)/2 + (W-w)*0.35*sin(t*0.6)':y='25 + (H-h)*0.08*(1+cos(t*0.8))'",
            }
            xy = xy_map.get(lpos, "x=25:y=25")
            scale_expr = f"{width}:-1"
            lrect = lg.get("rect") if lpos == "custom" else None
            if lrect and out_w and out_h:
                lw = max(2, int(round(float(lrect["w"]) * out_w)))
                lh = max(2, int(round(float(lrect["h"]) * out_h)))
                scale_expr = f"{lw}:{lh}"
                xy = f"x={int(round(float(lrect['x']) * out_w))}:y={int(round(float(lrect['y']) * out_h))}"
            lg_pad = next_pad("lg")
            v_lg_out = next_pad("vlg")
            stages.append(f"[{inp_idx}:v]format=rgba,scale={scale_expr},colorchannelmixer=aa={opacity:.2f}{lg_pad}")
            stages.append(f"{cur}{lg_pad}overlay={xy}:shortest=1{v_lg_out}")
            cur = v_lg_out

        # Normalize pixel format to yuv420p for universal playback compatibility
        stages.append(f"{cur}format=yuv420p[vout]")
        return ";".join(stages), "[vout]", logo_paths

    def build_video_filter_chain(self, options: dict, srt_path: Path = None) -> str:
        """Backward-compatible wrapper returning filter graph string"""
        graph, _, _ = self.build_filter_complex_graph(options, srt_path=srt_path)
        return graph

    def concat_videos(self, video_paths: list, output_path: Path) -> Path:
        """
        Merges/concatenates multiple episode MP4s into one combined full video.
        Tries lossless concat demuxer first; falls back to normalized re-encode if needed.
        """
        valid_paths = [Path(p) for p in video_paths if p and Path(p).exists()]
        if len(valid_paths) < 2:
            raise ValueError("Need at least 2 valid videos to concatenate.")

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        concat_list_file = output_path.parent / "temp_concat_episodes.txt"

        with open(concat_list_file, "w", encoding="utf-8") as f:
            for vp in valid_paths:
                escaped = str(vp.resolve()).replace("\\", "/").replace("'", "'\\''")
                f.write(f"file '{escaped}'\n")

        cmd_copy = [
            self.ffmpeg_bin, "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list_file),
            "-c", "copy",
            str(output_path)
        ]
        logger.info(f"Concatenating {len(valid_paths)} episodes (stream copy): {output_path.name}")
        res = subprocess.run(cmd_copy, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

        if res.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
            logger.warning(f"Stream copy concat failed ({res.stderr[:200]}). Re-encoding unified concat...")
            reenc_cmd = [self.ffmpeg_bin, "-y"]
            inputs_str = []
            for idx, vp in enumerate(valid_paths):
                reenc_cmd.extend(["-i", str(vp)])
                inputs_str.append(f"[{idx}:v:0][{idx}:a:0]")
            n = len(valid_paths)
            fc = "".join(inputs_str) + f"concat=n={n}:v=1:a=1[vcat][acat]"
            reenc_cmd.extend([
                "-filter_complex", fc,
                "-map", "[vcat]", "-map", "[acat]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-c:a", "aac", "-b:a", "192k",
                str(output_path)
            ])
            res2 = subprocess.run(reenc_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res2.returncode != 0:
                concat_list_file.unlink(missing_ok=True)
                raise RuntimeError(f"FFmpeg concat failed: {res2.stderr}")

        concat_list_file.unlink(missing_ok=True)
        logger.info(f"Concatenated full movie saved to: {output_path}")
        return output_path

    def mix_and_merge(
        self, 
        video_path: Path, 
        dubbed_vocals_path: Path, 
        bgm_path: Path, 
        output_video_path: Path,
        vocal_volume: float = 1.50,
        bgm_volume: float = 0.30,
        post_processing_options: dict = None,
        srt_path: Path = None
    ) -> Path:
        """
        Mixes dubbed Khmer vocals with original BGM and applies post-processing
        video filters (TikTok 9:16, Blur Mask, Watermark, Burn Subtitles).
        Supports custom BGM % volume (e.g. 0% for mute, 30% standard, 100% full, >100% boost).
        """
        output_video_path.parent.mkdir(parents=True, exist_ok=True)
        options = post_processing_options or {}
        self.last_warnings = []
        err_tail = ""
        
        # Override volume & echo from options if specified
        if "bgm_volume" in options:
            bgm_volume = float(options["bgm_volume"])
        if "vocal_volume" in options:
            vocal_volume = float(options["vocal_volume"])
        echo_level = max(0.0, min(0.50, float(options.get("echo_level", 0.0))))

        mixed_audio_temp = output_video_path.parent / f"temp_mixed_{video_path.stem}.wav"

        logger.info(
            f"Audio Mixing Config: Vocal Volume={vocal_volume:.2f} ({int(vocal_volume*100)}%), "
            f"BGM Volume={bgm_volume:.2f} ({int(bgm_volume*100)}%), Echo={int(echo_level*100)}%"
        )

        vocal_filters = [f"volume={vocal_volume:.2f}"]
        if echo_level > 0.005:
            d1 = max(0.02, min(0.60, echo_level * 0.85))
            d2 = max(0.01, min(0.35, echo_level * 0.45))
            vocal_filters.append(f"aecho=0.88:0.90:45|85:{d1:.2f}|{d2:.2f}")
        vocal_filter_str = ",".join(vocal_filters)

        # 1. Mix Vocals + Background Music with normalize=0 to preserve full loudness
        if bgm_path and bgm_path.exists() and bgm_volume > 0.005:
            filter_complex = (
                f"[0:a]{vocal_filter_str}[v];"
                f"[1:a]volume={bgm_volume:.2f}[bg];"
                f"[v][bg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
            )
            mix_cmd = [
                self.ffmpeg_bin, "-y",
                "-i", str(dubbed_vocals_path),
                "-i", str(bgm_path),
                "-filter_complex", filter_complex,
                "-map", "[aout]",
                "-ac", "2",
                "-ar", "44100",
                str(mixed_audio_temp)
            ]
            res_mix = subprocess.run(mix_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res_mix.returncode == 0:
                audio_to_merge = mixed_audio_temp
            else:
                logger.warning(f"Audio mixing failed, using vocals only: {res_mix.stderr}")
                audio_to_merge = dubbed_vocals_path
        else:
            # BGM is 0% (muted) or does not exist: use vocals only with volume/echo if configured
            if abs(vocal_volume - 1.0) > 0.01 or echo_level > 0.005:
                vocal_cmd = [
                    self.ffmpeg_bin, "-y",
                    "-i", str(dubbed_vocals_path),
                    "-filter:a", vocal_filter_str,
                    "-ac", "2",
                    "-ar", "44100",
                    str(mixed_audio_temp)
                ]
                res_v = subprocess.run(vocal_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                audio_to_merge = mixed_audio_temp if res_v.returncode == 0 else dubbed_vocals_path
            else:
                audio_to_merge = dubbed_vocals_path

        # 2. Build Video Filter Graph (supports Aspect Ratio, Effects, Blur Mask, Text, Subtitles, Multi-Logo)
        filter_graph, v_map, logo_paths = self.build_filter_complex_graph(options, srt_path=srt_path, video_path=video_path)

        merge_cmd = [
            self.ffmpeg_bin, "-y",
            "-i", str(video_path),
            "-i", str(audio_to_merge)
        ]

        # Append looped image inputs for Multi Logo overlays
        for lp in logo_paths:
            merge_cmd.extend(["-loop", "1", "-i", str(lp)])

        if filter_graph:
            merge_cmd.extend([
                "-filter_complex", filter_graph,
                "-map", v_map,
                *self.video_encoder_args(),
            ])
        else:
            # No video filters -> Fast stream copy
            merge_cmd.extend(["-c:v", "copy", "-map", "0:v:0"])

        # Map audio & finalize
        merge_cmd.extend([
            "-c:a", "aac",
            "-b:a", "192k",
            "-map", "1:a:0",
            "-shortest",
            str(output_video_path)
        ])

        logger.info(f"Merging with post-processing: {' '.join(merge_cmd)}")
        # A leftover file from an earlier run must not be mistaken for a successful render
        try:
            output_video_path.unlink(missing_ok=True)
        except Exception:
            pass
        result = subprocess.run(merge_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
        if result.returncode != 0 and "h264_nvenc" in merge_cmd:
            # GPU encoder refused this job (driver / session limit): same render on the CPU encoder
            logger.warning("NVENC encode failed, retrying with libx264")
            k = merge_cmd.index("h264_nvenc") - 1
            merge_cmd = merge_cmd[:k] + self.X264_ARGS + merge_cmd[k + len(self.NVENC_ARGS):]
            result = subprocess.run(merge_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    encoding="utf-8", errors="replace")

        if result.returncode != 0:
            err_tail = self._ffmpeg_error_tail(result.stderr)
            logger.error(f"FFmpeg muxing failed: {result.stderr}")
            self.last_warnings.append(
                f"Render ជាមួយ Effect/Blur/Logo/Subtitle បរាជ័យ — បានចេញវីដេអូធម្មតាជំនួស ({err_tail})")
            # Fallback simple remux without video filters
            fallback_cmd = [
                self.ffmpeg_bin, "-y",
                "-i", str(video_path),
                "-i", str(audio_to_merge),
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-map", "0:v:0", "-map", "1:a:0", "-shortest",
                str(output_video_path)
            ]
            fb = subprocess.run(fallback_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
            if fb.returncode != 0:
                logger.error(f"FFmpeg fallback remux failed too: {fb.stderr}")
                err_tail = self._ffmpeg_error_tail(fb.stderr) or err_tail

        # Cleanup intermediate mixed audio
        if mixed_audio_temp.exists():
            mixed_audio_temp.unlink(missing_ok=True)

        if not output_video_path.exists() or output_video_path.stat().st_size < 10 * 1024:
            raise RuntimeError(f"FFmpeg មិនអាចបង្កើតវីដេអូបាន: {err_tail if result.returncode != 0 else 'output ទទេ'}")
        return output_video_path

    # ---- video encoder: NVIDIA GPU (NVENC) when it works, else x264 on the CPU --------------------
    X264_ARGS = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]
    NVENC_ARGS = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "23", "-b:v", "0"]
    _nvenc_ok = None

    def video_encoder_args(self) -> list:
        """NVENC moves the H.264 encode off the CPU. Probed once per run; needs a recent NVIDIA driver."""
        cls = type(self)
        if cls._nvenc_ok is None:
            try:
                r = subprocess.run([self.ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                                    "-i", "color=c=black:s=256x256:r=25:d=0.4", *self.NVENC_ARGS, "-f", "null", "-"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
                cls._nvenc_ok = r.returncode == 0
                if not cls._nvenc_ok:
                    logger.info(f"NVENC not available, using libx264 ({(r.stderr or '').strip()[:160]})")
            except Exception:
                cls._nvenc_ok = False
        return list(self.NVENC_ARGS if cls._nvenc_ok else self.X264_ARGS)

    @staticmethod
    def _ffmpeg_error_tail(stderr: str, n: int = 2) -> str:
        """Last meaningful FFmpeg error lines, short enough to show on the video card."""
        lines = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
        keys = ("error", "invalid", "no such", "failed", "cannot", "not found", "unable", "permission", "no space")
        hits = [ln for ln in lines if any(k in ln.lower() for k in keys)]
        tail = (hits or lines)[-n:]
        return " | ".join(tail)[:300]
