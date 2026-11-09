import math
import time
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QPointF, pyqtSignal
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtWidgets import QWidget


# render at reduced resolution while dragging if a frame takes longer
SLOW_FRAME_SECONDS = 1 / 25


class SplatViewer(QWidget):
    """
    Interactive Gaussian Splat preview.

    Left drag: orbit   Right / middle drag: pan   Wheel: zoom
    Double click / R: reset view   B: toggle background
    """

    message_signal = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.renderer = None
        self.camera = None
        self.image = None
        self.placeholder = "No 3D result loaded yet.\nRun the pipeline or open a .ply file."

        self._last_mouse = None
        self._interacting = False
        self._render_scale = 1.0
        self._frame_time = 0.0

        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(False)

        # coalesce many input events into one render
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render)

        # full resolution frame once the user stops moving
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.timeout.connect(self._settle)

    # =========================
    # PUBLIC
    # =========================
    def load_ply(self, ply_path):

        self.placeholder = "Loading 3D preview..."
        self.image = None
        self.update()
        self.repaint()

        try:
            if self.renderer is None:
                from app.viewer.splat_renderer import SplatRenderer
                self.renderer = SplatRenderer()

            self.renderer.load(ply_path)
            self.camera = self.renderer.default_camera()

        except Exception as e:
            self.camera = None
            self.placeholder = f"Could not load 3D preview:\n{e}"
            self.update()
            raise

        self.message_signal.emit(
            f"Loaded {self.renderer.count:,} gaussians "
            f"({Path(ply_path).parent.name})"
        )
        self.request_render()

    def reset_view(self):
        if self.camera:
            self.camera.reset()
            self.request_render()

    def toggle_background(self):
        if self.renderer:
            white = self.renderer.background[0] < 0.5
            self.renderer.background = [1.0, 1.0, 1.0] if white else [0.0, 0.0, 0.0]
            self.request_render()

    def request_render(self):
        if not self._render_timer.isActive():
            self._render_timer.start(0)

    # =========================
    # RENDERING
    # =========================
    def _render(self):

        if not self.camera:
            return

        scale = self._render_scale if self._interacting else 1.0
        limit = self.renderer.pixel_limit(self._interacting)
        if limit:
            scale = min(scale, math.sqrt(limit / max(self.width() * self.height(), 1)))

        width = max(int(self.width() * scale), 16)
        height = max(int(self.height() * scale), 16)

        start = time.perf_counter()

        try:
            pixels = self.renderer.render(self.camera, width, height)
        except Exception as e:
            self.camera = None
            self.placeholder = f"Render failed:\n{e}"
            self.update()
            return

        self._frame_time = time.perf_counter() - start

        # QImage does not own the numpy buffer, keep a reference
        self._pixels = pixels
        self.image = QImage(pixels.data, width, height, width * 3, QImage.Format.Format_RGB888)
        self.update()

    def _settle(self):
        self._interacting = False
        self.request_render()

    def _interaction(self):
        self._interacting = True
        if self._frame_time > SLOW_FRAME_SECONDS:
            self._render_scale = max(0.35, min(1.0, math.sqrt(SLOW_FRAME_SECONDS / self._frame_time)))
        self.request_render()
        self._settle_timer.start(200)

    def paintEvent(self, event):

        painter = QPainter(self)

        if self.image is not None and self.camera is not None:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(self.rect(), self.image)
        else:
            painter.fillRect(self.rect(), QColor(24, 24, 28))
            painter.setPen(QColor(190, 190, 190))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.placeholder)

        painter.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.request_render()

    # =========================
    # INPUT
    # =========================
    def mousePressEvent(self, event):
        self._last_mouse = event.position()
        self.setFocus()

    def mouseReleaseEvent(self, event):
        self._last_mouse = None

    def mouseMoveEvent(self, event):

        if not self.camera or self._last_mouse is None:
            return

        position = event.position()
        delta = position - self._last_mouse
        self._last_mouse = QPointF(position)

        buttons = event.buttons()

        if buttons & Qt.MouseButton.LeftButton:
            self.camera.orbit(-delta.x() * 0.008, delta.y() * 0.008)
        elif buttons & (Qt.MouseButton.RightButton | Qt.MouseButton.MiddleButton):
            self.camera.pan(delta.x() / self.height(), delta.y() / self.height())
        else:
            return

        self._interaction()

    def wheelEvent(self, event):
        if not self.camera:
            return
        steps = event.angleDelta().y() / 120
        self.camera.zoom(0.88 ** steps)
        self._interaction()

    def mouseDoubleClickEvent(self, event):
        self.reset_view()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_R:
            self.reset_view()
        elif key == Qt.Key.Key_B:
            self.toggle_background()
        else:
            super().keyPressEvent(event)
