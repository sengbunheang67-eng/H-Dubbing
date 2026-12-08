"""
Preview canvas with editable overlays (Watermark text, PNG logos, Blur Mask).

The scene uses the OUTPUT video's pixel coordinates (e.g. 1080x1920 for 9:16), so what the
user places here is exactly what FFmpeg renders. Overlays can be dragged to move them and
resized from any edge or corner. Every edit is reported once, on mouse release, as
normalized (0..1) coordinates through `PreviewCanvas.overlay_edited`.
"""
from pathlib import Path
from PyQt6.QtCore import Qt, QRectF, QPointF, QSizeF, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform
)
from PyQt6.QtWidgets import QGraphicsObject, QGraphicsRectItem, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QGraphicsSimpleTextItem
from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
import time

from core.video_processor import blur_geometry, default_blur_rect

ACCENT = QColor("#ff2d46")
MARGIN_PX = 25  # same fixed margin FFmpeg uses for preset positions


def output_size(aspect_mode: str, src_w: float, src_h: float) -> tuple:
    """Output frame size produced by VideoProcessor.build_filter_complex_graph for each Frame mode."""
    src_w, src_h = max(2.0, float(src_w)), max(2.0, float(src_h))
    if aspect_mode == "9:16_blur_bg":
        return 1080.0, 1920.0
    if aspect_mode == "16:9":
        return 1920.0, 1080.0
    if aspect_mode == "9:16_crop":
        return float(int(src_h * 9 / 16 / 2) * 2), float(int(src_h / 2) * 2 if src_h % 2 else src_h)
    if aspect_mode == "1:1":
        s = float(int(min(src_w, src_h) / 2) * 2)
        return s, s
    return src_w, src_h


_FONT_FAMILY_CACHE = {}


def font_family_for(path: str) -> str:
    if not path or not Path(path).exists():
        return "Segoe UI"
    if path not in _FONT_FAMILY_CACHE:
        fid = QFontDatabase.addApplicationFont(path)
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _FONT_FAMILY_CACHE[path] = fams[0] if fams else "Segoe UI"
    return _FONT_FAMILY_CACHE[path]


class OverlayItem(QGraphicsObject):
    """Movable + resizable box. Subclasses paint the content."""
    edited = pyqtSignal()

    EDGE_PX = 9  # grab zone in screen pixels

    def __init__(self, label: str, lock_aspect: bool = False):
        super().__init__()
        self.label = label
        self.lock_aspect = lock_aspect
        self._rect = QRectF(0, 0, 100, 50)
        self._resize_edges = None
        self._press_scene = QPointF()
        self._press_rect = QRectF()
        self._press_pos = QPointF()
        self._hover = False
        self.setFlags(
            QGraphicsObject.GraphicsItemFlag.ItemIsMovable
            | QGraphicsObject.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsObject.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setZValue(10)

    # ---- geometry helpers -------------------------------------------------
    def box(self) -> QRectF:
        return QRectF(self.pos(), self._rect.size())

    def set_box(self, r: QRectF):
        self.prepareGeometryChange()
        self._rect = QRectF(0, 0, max(4.0, r.width()), max(4.0, r.height()))
        self.setPos(r.topLeft())
        self.update()

    def _view_scale(self) -> float:
        views = self.scene().views() if self.scene() else []
        return views[0].transform().m11() if views else 1.0

    def _px(self, screen_px: float) -> float:
        return screen_px / max(1e-6, self._view_scale())

    def boundingRect(self) -> QRectF:
        m = self._px(14)
        return self._rect.adjusted(-m, -m - self._px(18), m, m)

    def shape(self):
        p = QPainterPath()
        m = self._px(self.EDGE_PX)
        p.addRect(self._rect.adjusted(-m, -m, m, m))
        return p

    def _edges_at(self, local: QPointF):
        # Grab zone reaches mostly OUTSIDE the box; inside it never takes more than 25% of the
        # size, so the middle of even a small item (short watermark text) always moves it.
        m_out = self._px(self.EDGE_PX)
        r = self._rect
        m_in_x = min(self._px(self.EDGE_PX * 0.6), r.width() * 0.25)
        m_in_y = min(self._px(self.EDGE_PX * 0.6), r.height() * 0.25)
        x, y = local.x(), local.y()
        if not (r.left() - m_out <= x <= r.right() + m_out and r.top() - m_out <= y <= r.bottom() + m_out):
            return None
        left = -m_out <= x - r.left() <= m_in_x
        right = -m_in_x <= x - r.right() <= m_out
        top = -m_out <= y - r.top() <= m_in_y
        bottom = -m_in_y <= y - r.bottom() <= m_out
        if not (left or right or top or bottom):
            return None
        return (left, top, right, bottom)

    # ---- painting ---------------------------------------------------------
    def paint_content(self, p: QPainter, r: QRectF):
        raise NotImplementedError

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.paint_content(p, self._rect)
        active = self.isSelected() or self._hover
        pen = QPen(ACCENT if active else QColor(255, 255, 255, 110), self._px(1.6 if active else 1.0))
        pen.setStyle(Qt.PenStyle.SolidLine if active else Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self._rect)
        if active:
            hs = self._px(8)
            p.setBrush(QColor("#ffffff"))
            p.setPen(QPen(ACCENT, self._px(1.4)))
            r = self._rect
            for pt in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight(),
                       QPointF(r.center().x(), r.top()), QPointF(r.center().x(), r.bottom()),
                       QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y())):
                p.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))
            # caption tag
            f = QFont("Segoe UI")
            f.setPixelSize(int(max(1, self._px(11))))
            f.setBold(True)
            p.setFont(f)
            fm = QFontMetricsF(f)
            tw = fm.horizontalAdvance(self.label) + self._px(10)
            tag = QRectF(r.left(), r.top() - self._px(18), tw, self._px(16))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ACCENT)
            p.drawRoundedRect(tag, self._px(3), self._px(3))
            p.setPen(QColor("#ffffff"))
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, self.label)

    # ---- interaction ------------------------------------------------------
    def hoverMoveEvent(self, e):
        edges = self._edges_at(e.pos())
        if edges is None:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            l, t, r, b = edges
            if (l and t) or (r and b):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif (r and t) or (l and b):
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif l or r:
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            else:
                self.setCursor(Qt.CursorShape.SizeVerCursor)
        super().hoverMoveEvent(e)

    def hoverEnterEvent(self, e):
        self._hover = True
        self.update()
        super().hoverEnterEvent(e)

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.update()
        super().hoverLeaveEvent(e)

    def mousePressEvent(self, e):
        self._resize_edges = self._edges_at(e.pos()) if e.button() == Qt.MouseButton.LeftButton else None
        self._press_scene = e.scenePos()
        self._press_rect = self.box()
        self._press_pos = self.pos()
        if self._resize_edges:
            if self.scene():
                self.scene().clearSelection()
            self.setSelected(True)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if not self._resize_edges:
            super().mouseMoveEvent(e)
            return
        d = e.scenePos() - self._press_scene
        l, t, r, b = self._resize_edges
        nr = QRectF(self._press_rect)
        min_s = 8.0
        if l:
            nr.setLeft(min(nr.right() - min_s, nr.left() + d.x()))
        if r:
            nr.setRight(max(nr.left() + min_s, nr.right() + d.x()))
        if t:
            nr.setTop(min(nr.bottom() - min_s, nr.top() + d.y()))
        if b:
            nr.setBottom(max(nr.top() + min_s, nr.bottom() + d.y()))
        if self.lock_aspect and self._press_rect.height() > 0:
            ratio = self._press_rect.width() / self._press_rect.height()
            if (l or r) and not (t or b):
                h = nr.width() / ratio
                nr.setTop(self._press_rect.center().y() - h / 2)
                nr.setHeight(h)
            else:
                w = nr.height() * ratio
                if l:
                    nr.setLeft(nr.right() - w)
                else:
                    nr.setWidth(w)
        self.apply_resize(nr)
        e.accept()

    def apply_resize(self, r: QRectF):
        self.set_box(r)

    def mouseReleaseEvent(self, e):
        was_resizing = bool(self._resize_edges)
        self._resize_edges = None
        super().mouseReleaseEvent(e)
        if was_resizing or self.pos() != self._press_pos:
            self.edited.emit()

    def itemChange(self, change, value):
        # Keep at least part of the box inside the frame so it can always be grabbed again
        if change == QGraphicsObject.GraphicsItemChange.ItemPositionChange and self.scene():
            sr = self.scene().sceneRect()
            w, h = self._rect.width(), self._rect.height()
            x = min(max(value.x(), sr.left() - w * 0.8), sr.right() - w * 0.2)
            y = min(max(value.y(), sr.top() - h * 0.8), sr.bottom() - h * 0.2)
            return QPointF(x, y)
        return super().itemChange(change, value)


class BlurOverlay(OverlayItem):
    """Shows the REAL blur of the current video frame, computed like FFmpeg does
    (downscale + smooth upscale, feathered edges), so the preview matches the render."""

    def __init__(self):
        super().__init__("🙈 Blur Mask")
        self.setZValue(5)
        self.canvas = None
        self.strength = 0.7
        self._cache_key = None
        self._cache_pix = None
        self._cache_off = QPointF()

    def _feather(self) -> float:
        return max(4.0, min(48.0, min(self._rect.width(), self._rect.height()) * 0.18))

    def boundingRect(self) -> QRectF:
        m = self._feather()
        return super().boundingRect().united(self._rect.adjusted(-m, -m, m, m))

    def _build(self):
        c = self.canvas
        frame = c.last_frame if c else None
        if frame is None or frame.isNull():
            return None
        W, H = c.out_w, c.out_h
        b = self.box()
        key = (c.frame_serial, round(b.x()), round(b.y()), round(b.width()), round(b.height()),
               round(self.strength, 2), c.flip, c.flip_keep, c.aspect_mode, W, H)
        if key == self._cache_key:
            return self._cache_pix
        g = blur_geometry({"x": b.x() / W, "y": b.y() / H, "w": b.width() / W, "h": b.height() / H},
                          int(W), int(H), self.strength)
        pw, ph = int(g["pw"]), int(g["ph"])
        if pw < 2 or ph < 2:
            return None
        # 1. the part of the output frame under the patch
        patch = QImage(pw, ph, QImage.Format.Format_ARGB32_Premultiplied)
        patch.fill(QColor(0, 0, 0))
        p = QPainter(patch)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.translate(-g["px"], -g["py"])
        if c.flip:
            p.setTransform(QTransform(-1, 0, 0, 1, W, 0), True)
        p.drawImage(c.video_rect(), frame)
        if c.flip and c.flip_keep:
            p.resetTransform()
            p.translate(-g["px"], -g["py"])
            c.draw_kept_band(p, frame)
        p.end()
        # 2. strong smooth blur: shrink by the same factor FFmpeg uses, then grow back in two steps
        smooth = Qt.TransformationMode.SmoothTransformation
        tiny = patch.scaled(max(2, g["sw"]), max(2, g["sh"]), Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        mid = tiny.scaled(max(2, g["sw"] * 4), max(2, g["sh"] * 4), Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        for _ in range(3):  # extra soft pass (FFmpeg's gaussian after the upscale)
            mw_, mh_ = mid.width(), mid.height()
            mid = mid.scaled(max(2, mw_ // 3), max(2, mh_ // 3), Qt.AspectRatioMode.IgnoreAspectRatio, smooth) \
                     .scaled(mw_, mh_, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        blurred = mid.scaled(pw, ph, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        blurred = blurred.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        # 3. feathered alpha mask
        mask = QImage(pw, ph, QImage.Format.Format_ARGB32_Premultiplied)
        mask.fill(Qt.GlobalColor.transparent)
        mp = QPainter(mask)
        mp.fillRect(QRectF(g["mx"], g["my"], g["mw"], g["mh"]), QColor(255, 255, 255))
        mp.end()
        d = max(2.0, g["msigma"] * 1.6)
        mask = mask.scaled(max(2, int(pw / d)), max(2, int(ph / d)), Qt.AspectRatioMode.IgnoreAspectRatio, smooth)                    .scaled(pw, ph, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        bp = QPainter(blurred)
        bp.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        bp.drawImage(0, 0, mask)
        bp.end()
        self._cache_key = key
        self._cache_pix = QPixmap.fromImage(blurred)
        self._cache_off = QPointF(g["px"] - b.x(), g["py"] - b.y())
        return self._cache_pix

    def paint_content(self, p, r):
        pix = None
        try:
            pix = self._build()
        except Exception:
            pix = None
        if pix is not None:
            p.drawPixmap(self._cache_off, pix)
            return
        # No video frame yet: soft frosted placeholder
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(200, 205, 215, 70))
        p.drawRoundedRect(r, self._px(6), self._px(6))
        f = QFont("Segoe UI")
        f.setPixelSize(int(max(8, min(r.height() * 0.3, self._px(13)))))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 160))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, "BLUR")


class LogoOverlay(OverlayItem):
    def __init__(self, index: int, path: str, opacity: float):
        super().__init__(f"🖼️ Logo {index + 1}")
        self.index = index
        self.pix = QPixmap(path)
        self.pix_path = path
        self.opacity_val = opacity
        self.setZValue(12)

    def paint_content(self, p, r):
        if self.pix.isNull():
            p.fillRect(r, QColor(255, 255, 255, 60))
            return
        p.setOpacity(self.opacity_val)
        p.drawPixmap(r, self.pix, QRectF(self.pix.rect()))
        p.setOpacity(1.0)


class TextOverlay(OverlayItem):
    """Watermark text. Resizing scales the font (width follows the text, like FFmpeg drawtext)."""

    def __init__(self):
        super().__init__("👑 Watermark", lock_aspect=True)
        self.text = "@HDubbing"
        self.font_path = ""
        self.style = "glass_box"
        self.color = "white"
        self.font_px = 24.0
        self.setZValue(14)

    def _font(self) -> QFont:
        f = QFont(font_family_for(self.font_path))
        f.setPixelSize(max(4, int(round(self.font_px))))
        f.setBold(True)
        return f

    def natural_size(self) -> QSizeF:
        fm = QFontMetricsF(self._font())
        return QSizeF(max(8.0, fm.horizontalAdvance(self.text)), fm.height())

    def configure(self, text, font_path, style, color, font_px):
        self.text = text or " "
        self.font_path = font_path or ""
        self.style = style or "glass_box"
        self.color = color or "white"
        self.font_px = max(4.0, float(font_px))
        s = self.natural_size()
        self.set_box(QRectF(self.pos(), s))

    def mousePressEvent(self, e):
        self._press_font = self.font_px
        super().mousePressEvent(e)

    def apply_resize(self, r: QRectF):
        # Height drives the font size (relative to the size when the drag started);
        # the width always follows the text, exactly like FFmpeg drawtext.
        base_h = max(1.0, self._press_rect.height())
        self.font_px = max(4.0, getattr(self, "_press_font", self.font_px) * r.height() / base_h)
        s = self.natural_size()
        l, t = (self._resize_edges[0], self._resize_edges[1]) if self._resize_edges else (False, False)
        left = self._press_rect.right() - s.width() if l else self._press_rect.left()
        top = self._press_rect.bottom() - s.height() if t else self._press_rect.top()
        self.set_box(QRectF(QPointF(left, top), s))

    def paint_content(self, p, r):
        col = QColor(self.color) if QColor.isValidColorName(self.color) else QColor("white")
        if self.style == "cinema_gold" and self.color == "white":
            col = QColor("#fde047")
        pad = self.font_px * 0.33
        if self.style in ("glass_box", "red_badge"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(220, 38, 38, 225) if self.style == "red_badge" else QColor(0, 0, 0, 122))
            p.drawRect(r.adjusted(-pad, -pad, pad, pad))
        f = self._font()
        path = QPainterPath()
        fm = QFontMetricsF(f)
        path.addText(QPointF(r.left(), r.top() + fm.ascent()), f, self.text)
        if self.style in ("outline_shadow", "cinema_gold", "neon_glow"):
            stroke_col = QColor("#6366f1") if self.style == "neon_glow" else QColor(0, 0, 0, 240)
            p.strokePath(path, QPen(stroke_col, max(1.0, self.font_px * 0.12), Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if self.style in ("clean_shadow", "outline_shadow", "glass_box", "red_badge", "cinema_gold"):
            p.fillPath(path.translated(self.font_px * 0.07, self.font_px * 0.07), QColor(0, 0, 0, 160))
        p.fillPath(path, col)


class PreviewCanvas(QGraphicsView):
    """Video + overlay editor. Scene rect == output frame in pixels."""
    overlay_edited = pyqtSignal(dict)   # {"kind": "watermark"|"logo"|"blur", ...normalized geometry...}
    double_clicked = pyqtSignal()
    key_pressed = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setBackgroundBrush(QColor("#05060a"))
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)

        self.src_w, self.src_h = 1920.0, 1080.0
        self.aspect_mode = "Original"
        self.flip = False
        self.flip_keep = 0.0       # bottom fraction of the video that stays un-mirrored
        self.out_w, self.out_h = 1920.0, 1080.0
        self.overlays_visible = True
        self._settings = {}

        self.frame_bg = QGraphicsRectItem()
        self.frame_bg.setBrush(QColor("#000000"))
        self.frame_bg.setPen(QPen(Qt.PenStyle.NoPen))
        self.frame_bg.setZValue(-10)
        self.scene().addItem(self.frame_bg)

        self.blur_bg_hint = QGraphicsRectItem()
        self.blur_bg_hint.setBrush(QColor("#15151c"))
        self.blur_bg_hint.setPen(QPen(Qt.PenStyle.NoPen))
        self.blur_bg_hint.setZValue(-9)
        self.scene().addItem(self.blur_bg_hint)

        self.video_item = QGraphicsVideoItem()
        self.video_item.setZValue(0)
        self.video_item.nativeSizeChanged.connect(self._on_native_size)
        self.scene().addItem(self.video_item)

        self.band_item = QGraphicsPixmapItem()
        self.band_item.setZValue(0.5)
        self.band_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().addItem(self.band_item)

        self.placeholder = QGraphicsSimpleTextItem("")
        self.placeholder.setBrush(QColor("#64748b"))
        self.placeholder.setZValue(1)
        self.scene().addItem(self.placeholder)

        self.last_frame = None      # small copy of the current video frame (for the live blur preview)
        self.frame_serial = 0
        self._last_grab = 0.0
        sink = self.video_item.videoSink()
        if sink is not None:
            sink.videoFrameChanged.connect(self._on_video_frame)

        self.blur_item = BlurOverlay()
        self.blur_item.canvas = self
        self.text_item = TextOverlay()
        self.scene().addItem(self.blur_item)
        self.scene().addItem(self.text_item)
        self.blur_item.edited.connect(lambda: self._emit_edit(self.blur_item))
        self.text_item.edited.connect(lambda: self._emit_edit(self.text_item))
        self.logo_items = []
        self._relayout()

    # ---- frame / video geometry --------------------------------------------
    def _on_native_size(self, size: QSizeF):
        if size.width() > 1 and size.height() > 1:
            self.src_w, self.src_h = size.width(), size.height()
            self._relayout()

    def _on_video_frame(self, frame):
        # Only needed while the Blur Mask is shown; throttled so playback stays smooth
        # (also kept, more rarely, while hidden, so turning Blur on while paused shows it at once)
        now = time.monotonic()
        interval = 0.05 if self.flip and self.flip_keep else (0.15 if self.blur_item.isVisible() else 0.8)
        if now - self._last_grab < interval:
            return
        self._last_grab = now
        try:
            img = frame.toImage()
        except Exception:
            return
        if img.isNull():
            return
        if img.width() > 640:
            img = img.scaledToWidth(640, Qt.TransformationMode.SmoothTransformation)
        self.last_frame = img
        self.frame_serial += 1
        self._update_band()
        self.blur_item.update()

    def draw_kept_band(self, painter, frame):
        """Paints the un-mirrored bottom band of the frame in scene coordinates."""
        v, k = self.video_rect(), self.flip_keep
        painter.drawImage(QRectF(v.left(), v.bottom() - v.height() * k, v.width(), v.height() * k),
                          frame, QRectF(0, frame.height() * (1 - k), frame.width(), frame.height() * k))

    def _update_band(self):
        frame = self.last_frame
        if not (self.flip and self.flip_keep and frame is not None):
            self.band_item.setVisible(False)
            return
        v, k = self.video_rect(), self.flip_keep
        top = int(frame.height() * (1 - k))
        band = frame.copy(0, top, frame.width(), frame.height() - top)
        full = QRectF(v.left(), v.bottom() - v.height() * k, v.width(), v.height() * k)
        shown = full.intersected(QRectF(0, 0, self.out_w, self.out_h))  # crop modes cut the sides
        sx, sy = band.width() / full.width(), band.height() / full.height()
        band = band.copy(int((shown.left() - full.left()) * sx), int((shown.top() - full.top()) * sy),
                         int(shown.width() * sx), int(shown.height() * sy))
        if band.isNull():
            self.band_item.setVisible(False)
            return
        self.band_item.setPixmap(QPixmap.fromImage(band))
        self.band_item.setPos(shown.topLeft())
        self.band_item.setTransform(QTransform.fromScale(shown.width() / band.width(), shown.height() / band.height()))
        self.band_item.setVisible(True)

    def video_rect(self) -> QRectF:
        """Where the video picture is drawn in scene (output) coordinates, before the flip."""
        W, H = self.out_w, self.out_h
        sw, sh = max(1.0, self.src_w), max(1.0, self.src_h)
        if self.aspect_mode in ("9:16_crop", "1:1"):
            s = max(W / sw, H / sh)
        else:
            s = min(W / sw, H / sh)
        w, h = sw * s, sh * s
        return QRectF((W - w) / 2, (H - h) / 2, w, h)

    def set_aspect_mode(self, mode: str):
        self.aspect_mode = mode or "Original"
        self._relayout()

    def set_placeholder(self, text: str):
        self.placeholder.setText(text)
        self._relayout()

    def _relayout(self):
        self.out_w, self.out_h = output_size(self.aspect_mode, self.src_w, self.src_h)
        W, H = self.out_w, self.out_h
        self.scene().setSceneRect(QRectF(0, 0, W, H))
        self.frame_bg.setRect(QRectF(0, 0, W, H))
        self.blur_bg_hint.setVisible(self.aspect_mode == "9:16_blur_bg")
        self.blur_bg_hint.setRect(QRectF(0, 0, W, H))

        self.video_item.setPos(0, 0)
        self.video_item.setSize(QSizeF(W, H))
        if self.aspect_mode in ("9:16_crop", "1:1"):
            self.video_item.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        else:
            self.video_item.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_item.setTransform(QTransform(-1, 0, 0, 1, W, 0) if self.flip else QTransform())

        f = QFont("Segoe UI")
        f.setPixelSize(int(H * 0.035))
        self.placeholder.setFont(f)
        br = self.placeholder.boundingRect()
        self.placeholder.setPos((W - br.width()) / 2, (H - br.height()) / 2)

        if self._settings:
            self.apply_settings(self._settings)
        self._fit()

    def _fit(self):
        self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def mouseDoubleClickEvent(self, e):
        if self.itemAt(e.pos()) in (None, self.frame_bg, self.video_item, self.blur_bg_hint, self.placeholder):
            self.double_clicked.emit()
            return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):
        self.key_pressed.emit(e.key())
        super().keyPressEvent(e)

    # ---- overlays from settings -------------------------------------------
    def set_overlays_visible(self, on: bool):
        self.overlays_visible = bool(on)
        self.apply_settings(self._settings)

    def apply_settings(self, s: dict):
        """Places Blur / Watermark / Logos exactly as FFmpeg will render them."""
        self._settings = dict(s or {})
        s = self._settings
        W, H = self.out_w, self.out_h
        if bool(s.get("effect_flip", False)) != self.flip:
            self.flip = bool(s.get("effect_flip", False))
            self.video_item.setTransform(QTransform(-1, 0, 0, 1, W, 0) if self.flip else QTransform())
        self.flip_keep = max(0, min(40, int(s.get("flip_keep_sub", 14)))) / 100.0
        self._update_band()

        # Blur mask
        self.blur_item.setVisible(self.overlays_visible and bool(s.get("blur_mask", False)))
        br = s.get("blur_rect")
        if br:
            self.blur_item.set_box(QRectF(br["x"] * W, br["y"] * H, br["w"] * W, br["h"] * H))
        else:
            d = default_blur_rect(self.aspect_mode, self.src_w, self.src_h, s.get("blur_height", 0.18))
            self.blur_item.set_box(QRectF(d["x"] * W, d["y"] * H, d["w"] * W, d["h"] * H))
        self.blur_item.strength = float(s.get("blur_strength", 0.7) or 0.7)
        self.blur_item.update()

        # Text watermark
        text = str(s.get("watermark_text", "") or "").strip()
        self.text_item.setVisible(self.overlays_visible and bool(text))
        if text:
            lay = s.get("watermark_layout") if s.get("watermark_pos") == "custom" else None
            font_px = (float(lay["size"]) * H) if lay else max(12, min(96, int(s.get("watermark_size", 24))))
            self.text_item.configure(text, s.get("watermark_font", ""), s.get("watermark_style", "glass_box"),
                                     s.get("watermark_color", "white"), font_px)
            tw, th = self.text_item.box().width(), self.text_item.box().height()
            if lay:
                x, y = lay["x"] * W, lay["y"] * H
            else:
                pos = s.get("watermark_pos", "top_right")
                x, y = {
                    "top_right": (W - tw - MARGIN_PX, MARGIN_PX),
                    "top_left": (MARGIN_PX, MARGIN_PX),
                    "bottom_right": (W - tw - MARGIN_PX, H - th - MARGIN_PX),
                    "bottom_left": (MARGIN_PX, H - th - MARGIN_PX),
                    "center_top": ((W - tw) / 2, MARGIN_PX),
                    "moving": ((W - tw) / 2, MARGIN_PX),
                }.get(pos, (W - tw - MARGIN_PX, MARGIN_PX))
            self.text_item.set_box(QRectF(x, y, tw, th))

        # Logos (rebuild when count/paths change)
        logos = [lg for lg in (s.get("multi_logos") or []) if Path(str(lg.get("path", ""))).exists()]
        sig = [(lg["path"], round(float(lg.get("opacity", 0.9)), 2)) for lg in logos]
        if sig != [(it.pix_path, round(it.opacity_val, 2)) for it in self.logo_items]:
            for it in self.logo_items:
                self.scene().removeItem(it)
            self.logo_items = []
            for i, lg in enumerate(logos):
                it = LogoOverlay(i, lg["path"], float(lg.get("opacity", 0.9)))
                it.edited.connect(lambda item=it: self._emit_edit(item))
                self.scene().addItem(it)
                self.logo_items.append(it)
        for it, lg in zip(self.logo_items, logos):
            it.setVisible(self.overlays_visible)
            r = lg.get("rect") if lg.get("pos") == "custom" else None
            if r:
                it.set_box(QRectF(r["x"] * W, r["y"] * H, r["w"] * W, r["h"] * H))
                continue
            lw = float(max(32, min(600, int(lg.get("width", 130)))))
            ar = (it.pix.height() / it.pix.width()) if not it.pix.isNull() and it.pix.width() else 0.5
            lh = lw * ar
            x, y = {
                "top_left": (MARGIN_PX, MARGIN_PX),
                "top_right": (W - lw - MARGIN_PX, MARGIN_PX),
                "bottom_left": (MARGIN_PX, H - lh - MARGIN_PX),
                "bottom_right": (W - lw - MARGIN_PX, H - lh - MARGIN_PX),
                "center_top": ((W - lw) / 2, MARGIN_PX),
                "moving": ((W - lw) / 2, MARGIN_PX),
            }.get(lg.get("pos", "top_left"), (MARGIN_PX, MARGIN_PX))
            it.set_box(QRectF(x, y, lw, lh))

    def _emit_edit(self, item: OverlayItem):
        W, H = self.out_w, self.out_h
        b = item.box()
        norm = {"x": b.x() / W, "y": b.y() / H, "w": b.width() / W, "h": b.height() / H}
        if item is self.blur_item:
            self.overlay_edited.emit({"kind": "blur", **norm})
        elif item is self.text_item:
            self.overlay_edited.emit({"kind": "watermark", "x": norm["x"], "y": norm["y"],
                                      "size": self.text_item.font_px / H, "out_h": H})
        else:
            self.overlay_edited.emit({"kind": "logo", "index": item.index, **norm})
