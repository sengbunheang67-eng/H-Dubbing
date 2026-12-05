"""
AI Thumbnail & Cover Generator for H Dubbing Studio
Features:
1. Video Scanning & Highlight Detection:
   - Scans candidate frames across the video duration using OpenCV.
   - Evaluates frame quality using Laplacian variance (sharpness), color vibrancy (std),
     and optimal brightness balance (avoiding black/faded frames).
   - Selects the peak dramatic highlight frame.
2. Eye-Catching Khmer Headline Typography:
   - Discovers installed bold Khmer display fonts (Moul, KhmerOSMoul, Battambang-Bold, etc.).
   - Multi-layer typography: 3D Drop Shadow + Thick Black Stroke + Vivid Golden/White Fill.
   - Auto font-size scaling to fit canvas perfectly.
3. Multi-Platform Export:
   - 16:9 Landscape (1920x1080) for YouTube / Facebook Video covers.
   - 9:16 Portrait (1080x1920) for TikTok / Reels / YouTube Shorts.
"""
import os
import math
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from utils.logger import setup_logger

logger = setup_logger("ThumbnailGenerator")

# Preferred Khmer fonts in order of priority for display headlines
PREFERRED_KHMER_FONTS = [
    "Moul.ttf",
    "KhmerOSMoul.ttf",
    "KhmerOSmuol.ttf",
    "AKbalthom Moul 1 Plus Version 2.00.ttf",
    "AA-Khmer-Mool.ttf",
    "Battambang-Bold.ttf",
    "KhmerOSBattambang-Bold.ttf",
    "KhmerOSContent-Bold.ttf",
    "NotoSansKhmer-Bold.ttf",
    "KhmerUIb.ttf",
    "daunpenh.ttf"
]


class ThumbnailGenerator:
    def __init__(self, font_path: str = None):
        self.font_path = font_path or self.discover_khmer_font()
        logger.info(f"ThumbnailGenerator initialized using font: {self.font_path}")

    @staticmethod
    def discover_khmer_font() -> str:
        """Finds the best installed Khmer font for high-impact titles"""
        windir = os.environ.get("WINDIR", "C:/Windows")
        fonts_dir = Path(windir) / "Fonts"

        for font_name in PREFERRED_KHMER_FONTS:
            cand = fonts_dir / font_name
            if cand.exists():
                return str(cand)

        # Fallback search for any font with khmer / moul / battambang
        for f in fonts_dir.glob("*.ttf"):
            name_lower = f.name.lower()
            if "moul" in name_lower or "battambang" in name_lower or "khmer" in name_lower:
                return str(f)

        return "arial.ttf"

    def extract_peak_frame(self, video_path: Path, num_samples: int = 16) -> tuple:
        """
        Scans video across 10% to 90% duration, scores sharpness, color variance,
        and brightness balance to pick the peak highlight frame.
        Returns (PIL.Image, timestamp_seconds).
        """
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video file: {video_path}")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        duration = total_frames / fps

        if total_frames <= 0 or duration <= 0:
            cap.release()
            raise RuntimeError("Invalid video duration or empty video.")

        # Sample timestamps between 10% and 90% of duration
        start_t = duration * 0.10
        end_t = duration * 0.90
        step_t = (end_t - start_t) / max(1, num_samples - 1)

        best_score = -1.0
        best_frame_rgb = None
        best_timestamp = start_t

        for i in range(num_samples):
            t = start_t + i * step_t
            target_frame = int(t * fps)
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
            ret, frame = cap.read()
            if not ret or frame is None:
                continue

            # Calculate metrics
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            # 1. Sharpness (Laplacian variance - higher is clearer, eliminates motion blur)
            sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
            # 2. Color vibrancy (standard deviation across color channels)
            color_std = float(np.std(frame))
            # 3. Brightness suitability (penalize completely black or washed-out frames)
            mean_b = float(np.mean(gray))
            if mean_b < 35.0:
                b_weight = 0.15
            elif mean_b > 225.0:
                b_weight = 0.35
            else:
                b_weight = 1.0

            # Composite score
            score = (math.sqrt(max(1.0, sharpness))) * color_std * b_weight

            if score > best_score:
                best_score = score
                best_frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                best_timestamp = t

        cap.release()

        if best_frame_rgb is None:
            # Fallback to middle frame
            cap = cv2.VideoCapture(str(video_path))
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(total_frames * 0.5))
            ret, frame = cap.read()
            cap.release()
            if ret and frame is not None:
                best_frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            else:
                raise RuntimeError("Failed to capture any valid frames from video.")

        img = Image.fromarray(best_frame_rgb)
        logger.info(f"Captured peak highlight frame at {best_timestamp:.1f}s (Score: {best_score:.1f})")
        return img, best_timestamp

    def _draw_stylized_text(
        self, 
        draw: ImageDraw.ImageDraw, 
        text: str, 
        font: ImageFont.FreeTypeFont, 
        x: int, 
        y: int,
        fill_color: tuple = (255, 235, 59),   # Vivid Golden Yellow
        stroke_color: tuple = (0, 0, 0),       # Solid Black
        stroke_width: int = 8,
        shadow_offset: tuple = (6, 6),
        shadow_color: tuple = (0, 0, 0, 200)
    ):
        """Draws layered high-impact text with 3D drop shadow, thick outline and vibrant fill"""
        sx, sy = shadow_offset
        # 1. Drop Shadow
        draw.text(
            (x + sx, y + sy), text, font=font, 
            fill=(0, 0, 0), stroke_width=stroke_width + 2, stroke_fill=(0, 0, 0)
        )
        # 2. Outer Stroke & Fill
        draw.text(
            (x, y), text, font=font, 
            fill=fill_color, stroke_width=stroke_width, stroke_fill=stroke_color
        )

    def _get_fitted_font(self, text: str, max_width: int, max_size: int = 86, min_size: int = 36) -> ImageFont.FreeTypeFont:
        """Finds the largest font size that fits comfortably within max_width"""
        size = max_size
        while size >= min_size:
            try:
                font = ImageFont.truetype(self.font_path, size)
            except Exception:
                font = ImageFont.load_default()
                return font
            bbox = font.getbbox(text)
            text_width = bbox[2] - bbox[0]
            if text_width <= max_width:
                return font
            size -= 4
        return ImageFont.truetype(self.font_path, min_size)

    def generate_16x9_thumbnail(
        self, 
        base_img: Image.Image, 
        title: str, 
        output_path: Path, 
        tag_text: str = "🔥 រឿងពេញ HD",
        sub_text: str = "H DUBBING • សម្រាយសាច់រឿង"
    ) -> Path:
        """
        Creates 1920x1080 (16:9 Landscape) YouTube / Facebook Cover
        """
        target_w, target_h = 1920, 1080

        # Scale & center-crop highlight image to 1920x1080
        img = base_img.copy()
        img_w, img_h = img.size
        aspect = target_w / target_h
        current_aspect = img_w / img_h

        if current_aspect > aspect:
            new_h = target_h
            new_w = int(target_h * current_aspect)
        else:
            new_w = target_w
            new_h = int(target_w / current_aspect)

        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        left = (new_w - target_w) // 2
        top = (new_h - target_h) // 2
        img = img.crop((left, top, left + target_w, top + target_h))

        # Enhance color vibrancy & contrast slightly for poster pop
        img = ImageEnhance.Color(img).enhance(1.20)
        img = ImageEnhance.Contrast(img).enhance(1.12)

        # Apply dark gradient on bottom 45% of image for maximum text readability
        overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)

        grad_start = int(target_h * 0.52)
        for y in range(grad_start, target_h):
            alpha = int(210 * ((y - grad_start) / (target_h - grad_start)) ** 1.3)
            overlay_draw.line([(0, y), (target_w, y)], fill=(10, 12, 18, alpha))

        # Subtle vignette / dark glow on top for top badge
        for y in range(0, 160):
            alpha = int(140 * (1.0 - (y / 160)))
            overlay_draw.line([(0, y), (target_w, y)], fill=(0, 0, 0, alpha))

        canvas = Image.alpha_composite(img.convert("RGBA"), overlay)
        draw = ImageDraw.Draw(canvas)

        # 1. Top-Left Badge (Red gradient pill box)
        if tag_text:
            badge_font = self._get_fitted_font(tag_text, max_width=400, max_size=32, min_size=20)
            b_box = badge_font.getbbox(tag_text)
            bw = (b_box[2] - b_box[0]) + 36
            bh = (b_box[3] - b_box[1]) + 20
            bx, by = 60, 50
            # Red/Crimson badge
            draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=10, fill=(225, 29, 72), outline=(255, 255, 255), width=2)
            draw.text((bx + 18, by + 8), tag_text, font=badge_font, fill=(255, 255, 255))

        # 2. Main Title (Huge bold glowing text at bottom)
        clean_title = title.strip()
        max_title_w = target_w - 140
        title_font = self._get_fitted_font(clean_title, max_width=max_title_w, max_size=92, min_size=48)
        t_box = title_font.getbbox(clean_title)
        tw = t_box[2] - t_box[0]
        th = t_box[3] - t_box[1]

        # Centered horizontally, placed in lower third
        tx = (target_w - tw) // 2
        ty = target_h - th - 165

        self._draw_stylized_text(
            draw=draw,
            text=clean_title,
            font=title_font,
            x=tx,
            y=ty,
            fill_color=(255, 238, 88),   # Vivid Gold
            stroke_color=(10, 10, 15),
            stroke_width=10,
            shadow_offset=(8, 8)
        )

        # 3. Sub-text / Channel Branding below title
        if sub_text:
            sub_font = self._get_fitted_font(sub_text, max_width=target_w - 200, max_size=32, min_size=18)
            s_box = sub_font.getbbox(sub_text)
            sw = s_box[2] - s_box[0]
            sx = (target_w - sw) // 2
            sy = target_h - 75
            draw.text((sx, sy), sub_text, font=sub_font, fill=(241, 245, 249), stroke_width=4, stroke_fill=(0, 0, 0))

        output_path.parent.mkdir(parents=True, exist_ok=True)
        final_img = canvas.convert("RGB")
        final_img.save(str(output_path), "JPEG", quality=95, optimize=True)
        logger.info(f"Saved 16:9 Thumbnail: {output_path}")
        return output_path

    def generate_9x16_thumbnail(
        self, 
        base_img: Image.Image, 
        title: str, 
        output_path: Path,
        tag_text: str = "📱 TIKTOK RECAP",
        sub_text: str = "👉 ចុចមើលភាគបន្ត | H Dubbing"
    ) -> Path:
        """
        Creates 1080x1920 (9:16 Portrait) TikTok / Reels / Shorts Cover
        """
        target_w, target_h = 1080, 1920

        # Background: Heavily blurred & darkened version of the frame
        bg = base_img.copy().resize((target_w, target_h), Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=28))
        bg = ImageEnhance.Brightness(bg).enhance(0.40)

        # Foreground: Highlight frame placed in middle (maintaining original aspect ratio)
        fg = base_img.copy()
        fg_w, fg_h = fg.size
        # Fit inside width 1000
        scale = (target_w - 60) / fg_w
        new_fg_w = int(fg_w * scale)
        new_fg_h = int(fg_h * scale)
        fg_resized = fg.resize((new_fg_w, new_fg_h), Image.Resampling.LANCZOS)
        fg_resized = ImageEnhance.Color(fg_resized).enhance(1.15)
        fg_resized = ImageEnhance.Contrast(fg_resized).enhance(1.10)

        # Center FG vertically
        fg_x = (target_w - new_fg_w) // 2
        fg_y = (target_h - new_fg_h) // 2 + 50

        # Create composite canvas
        canvas = bg.convert("RGBA")
        
        # Add a subtle border & shadow around the foreground video frame
        border_canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        border_draw = ImageDraw.Draw(border_canvas)
        border_draw.rectangle(
            [fg_x - 4, fg_y - 4, fg_x + new_fg_w + 4, fg_y + new_fg_h + 4],
            outline=(255, 255, 255, 180), width=4
        )
        canvas = Image.alpha_composite(canvas, border_canvas)
        canvas.paste(fg_resized, (fg_x, fg_y))

        draw = ImageDraw.Draw(canvas)

        # 1. Top Badge (TikTok pill)
        if tag_text:
            badge_font = self._get_fitted_font(tag_text, max_width=400, max_size=32, min_size=20)
            b_box = badge_font.getbbox(tag_text)
            bw = (b_box[2] - b_box[0]) + 36
            bh = (b_box[3] - b_box[1]) + 20
            bx = (target_w - bw) // 2
            by = 120
            # Neon Cyan/Pink border
            draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=12, fill=(20, 24, 40, 220), outline=(236, 72, 153), width=3)
            draw.text((bx + 18, by + 8), tag_text, font=badge_font, fill=(255, 255, 255))

        # 2. Main Title (Upper section, big bold letters)
        clean_title = title.strip()
        title_font = self._get_fitted_font(clean_title, max_width=target_w - 100, max_size=88, min_size=44)
        t_box = title_font.getbbox(clean_title)
        tw = t_box[2] - t_box[0]
        th = t_box[3] - t_box[1]
        tx = (target_w - tw) // 2
        ty = 210

        self._draw_stylized_text(
            draw=draw,
            text=clean_title,
            font=title_font,
            x=tx,
            y=ty,
            fill_color=(255, 235, 59),
            stroke_color=(0, 0, 0),
            stroke_width=9,
            shadow_offset=(6, 6)
        )

        # 3. Bottom Call To Action / Hook
        if sub_text:
            sub_font = self._get_fitted_font(sub_text, max_width=target_w - 120, max_size=34, min_size=20)
            s_box = sub_font.getbbox(sub_text)
            sw = (s_box[2] - s_box[0]) + 40
            sh = (s_box[3] - s_box[1]) + 24
            sx = (target_w - sw) // 2
            sy = target_h - 190
            draw.rounded_rectangle([sx, sy, sx + sw, sy + sh], radius=16, fill=(244, 63, 94), outline=(255, 255, 255), width=2)
            draw.text((sx + 20, sy + 10), sub_text, font=sub_font, fill=(255, 255, 255))

        output_path.parent.mkdir(parents=True, exist_ok=True)
        final_img = canvas.convert("RGB")
        final_img.save(str(output_path), "JPEG", quality=95, optimize=True)
        logger.info(f"Saved 9:16 Thumbnail: {output_path}")
        return output_path

    def generate_thumbnails(
        self, 
        video_path: Path, 
        title: str, 
        output_dir: Path, 
        tag_text: str = "🔥 រឿងពេញ HD",
        sub_text: str = "H DUBBING • សម្រាយសាច់រឿង"
    ) -> dict:
        """
        End-to-end pipeline:
        1. Scans video and extracts peak highlight frame.
        2. Renders 16:9 YouTube Thumbnail.
        3. Renders 9:16 TikTok Cover.
        Returns paths dict.
        """
        logger.info(f"Generating AI Thumbnails for: {video_path.name} with title: '{title}'")
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # 1. Extract peak dramatic frame
        peak_img, timestamp = self.extract_peak_frame(video_path)

        # 2. Paths
        stem = video_path.stem
        path_16x9 = output_dir / f"{stem}_thumbnail_16x9.jpg"
        path_9x16 = output_dir / f"{stem}_thumbnail_9x16.jpg"

        # 3. Generate both
        self.generate_16x9_thumbnail(
            base_img=peak_img,
            title=title,
            output_path=path_16x9,
            tag_text=tag_text,
            sub_text=sub_text
        )

        self.generate_9x16_thumbnail(
            base_img=peak_img,
            title=title,
            output_path=path_9x16,
            tag_text="📱 TIKTOK RECAP",
            sub_text="👉 ចុចមើលភាគបន្ត | H Dubbing"
        )

        return {
            "thumb_16x9": path_16x9,
            "thumb_9x16": path_9x16,
            "timestamp": timestamp,
            "title": title
        }
