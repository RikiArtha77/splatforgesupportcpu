import copy
import math
import threading
import time
from pathlib import Path
from typing import NamedTuple

from PyQt6.QtCore import Qt, QTimer, QPointF, pyqtSignal
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtWidgets import QApplication, QWidget

from app.viewer.preview_quality import preview_quality_setting


# Frame time / budget within this band is left alone, so the resolution
# does not visibly pump up and down.
BUDGET_TOO_SLOW = 0.8
BUDGET_TOO_FAST = 1.25
# Doubling the detail costs far more than a small resolution step.
BUDGET_ROOM_FOR_DETAIL = 1.6
# Resolution falls at once but rises slowly: a cheap frame (object briefly
# out of view) says little about the next one.
MAX_PIXEL_GROWTH = 1.1


class _Job(NamedTuple):
    camera: object
    width: int
    height: int
    detail: float
    moving: bool
    generation: int


class _RenderWorker:
    """Renders one job at a time so the GUI thread never waits for a frame."""

    def __init__(self, render):
        self._render = render
        self._job = None
        self._stopping = False
        self._wake = threading.Condition()
        self._thread = threading.Thread(target=self._run, name="SplatPreview", daemon=True)
        self._thread.start()

    def submit(self, job):
        with self._wake:
            self._job = job
            self._wake.notify()

    def stop(self):
        with self._wake:
            self._stopping = True
            self._wake.notify()
        self._thread.join(timeout=3)

    def _run(self):
        while True:
            with self._wake:
                while self._job is None and not self._stopping:
                    self._wake.wait()
                if self._stopping:
                    return
                job, self._job = self._job, None
            self._render(job)


class SplatViewer(QWidget):
    """
    Interactive Gaussian Splat preview.

    Left drag: orbit   Right / middle drag: pan   Wheel: zoom
    Double click / R: reset view   B: toggle background
    """

    message_signal = pyqtSignal(str)
    _frame_ready = pyqtSignal(object, object, float)
    _frame_failed = pyqtSignal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.renderer = None
        self.camera = None
        self.image = None
        self.placeholder = "No 3D result loaded yet.\nRun the pipeline or open a .ply file."

        self._last_mouse = None
        self._interacting = False
        self._moving_pixels = 0
        self._moving_detail = 1.0

        setting = preview_quality_setting()
        self._quality = setting.current
        setting.changed.connect(self._on_quality_changed)

        self._worker = None
        self._running = None     # the job the worker has, at most one
        self._dirty = False      # the view changed while a job was running
        self._generation = 0     # frames of a previously loaded model are dropped

        self._frame_ready.connect(self._on_frame)
        self._frame_failed.connect(self._on_failed)

        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(False)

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
        self._generation += 1
        self.update()
        self.repaint()

        try:
            if self.renderer is None:
                from app.viewer.splat_renderer import SplatRenderer
                self.renderer = SplatRenderer()
                self._worker = _RenderWorker(self._render_job)
                QApplication.instance().aboutToQuit.connect(self._worker.stop)

            self.renderer.cancel()
            self.renderer.load(ply_path)
            self.camera = self.renderer.default_camera()
            self._reset_motion_quality()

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

        if not self.camera:
            return

        # Rendering only when the worker is free keeps input from piling up
        # and means each frame starts from the newest camera.
        if self._running is not None:
            self._dirty = True
            return

        area = max(self.width() * self.height(), 1)

        if self._interacting:
            pixels, detail = self._moving_pixels, self._moving_detail
        else:
            pixels, detail = self._profile().still_pixels or area, 1.0

        scale = math.sqrt(min(pixels, area) / area)

        self._running = _Job(
            camera=copy.copy(self.camera),
            width=max(int(self.width() * scale), 16),
            height=max(int(self.height() * scale), 16),
            detail=detail,
            moving=self._interacting,
            generation=self._generation,
        )
        self._worker.submit(self._running)

    # =========================
    # RENDERING
    # =========================
    def _render_job(self, job):
        # runs on the worker thread: only signals may touch the widget

        from app.viewer.splat_renderer import RenderCancelled

        start = time.perf_counter()

        try:
            pixels = self.renderer.render(job.camera, job.width, job.height, job.detail)
        except RenderCancelled:
            pixels = None
        except Exception as e:
            self._frame_failed.emit(job, str(e))
            return

        self._frame_ready.emit(job, pixels, time.perf_counter() - start)

    def _on_frame(self, job, pixels, seconds):

        self._running = None

        if pixels is not None and job.generation == self._generation:
            if job.moving:
                self._adapt_motion_quality(seconds)

            # QImage does not own the numpy buffer, keep a reference
            self._pixels = pixels
            self.image = QImage(pixels.data, job.width, job.height, job.width * 3, QImage.Format.Format_RGB888)
            self.update()

        if self._dirty:
            self._dirty = False
            self.request_render()

    def _on_failed(self, job, message):

        self._running = None
        self._dirty = False

        if job.generation == self._generation:
            self.camera = None
            self.placeholder = f"Render failed:\n{message}"
            self.update()

    def _adapt_motion_quality(self, seconds):
        """Steers resolution first, then Gaussian detail, toward the frame budget."""

        profile = self._profile()
        headroom = profile.frame_seconds / max(seconds, 1e-3)

        area = max(self.width() * self.height(), 1)
        ceiling = max(min(area, profile.max_pixels or area), profile.min_pixels)

        if headroom < BUDGET_TOO_SLOW:
            if self._moving_pixels > profile.min_pixels:
                self._moving_pixels = max(self._moving_pixels * headroom ** 0.7, profile.min_pixels)
            else:
                self._moving_detail = max(self._moving_detail / 2, profile.min_detail)

        elif headroom > BUDGET_TOO_FAST:
            if self._moving_detail < profile.start_detail:
                if headroom > BUDGET_ROOM_FOR_DETAIL:
                    self._moving_detail = min(self._moving_detail * 2, profile.start_detail)
            elif self._moving_pixels < ceiling:
                self._moving_pixels = min(self._moving_pixels * min(headroom ** 0.7, MAX_PIXEL_GROWTH), ceiling)
            elif self._moving_detail < 1.0 and headroom > BUDGET_ROOM_FOR_DETAIL:
                self._moving_detail = min(self._moving_detail * 2, 1.0)

    def _profile(self):
        return self._quality.profile(self.renderer.device)

    def _reset_motion_quality(self):
        profile = self._profile()
        self._moving_pixels = profile.start_pixels
        self._moving_detail = profile.start_detail

    def _on_quality_changed(self, quality):

        self._quality = quality

        if not self.camera:
            return

        self._reset_motion_quality()

        if self._running is not None and not self._running.moving:
            self.renderer.cancel()
        self.request_render()

    def _settle(self):
        self._interacting = False
        self.request_render()

    def _interaction(self):
        self._interacting = True
        if self._running is not None and not self._running.moving:
            self.renderer.cancel()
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
        self._interaction()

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
