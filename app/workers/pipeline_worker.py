import traceback

from PyQt6.QtCore import QThread, pyqtSignal

from core.pipeline import Pipeline
from services.process import PipelineCancelled, PipelineError


class PipelineWorker(QThread):

    # =========================
    # SIGNALS
    # =========================
    log_signal = pyqtSignal(str)

    progress_signal = pyqtSignal(int)

    status_signal = pyqtSignal(str)

    # success, message, ply path ("" on failure)
    finished_signal = pyqtSignal(bool, str, str)

    # =========================
    # INIT
    # =========================
    def __init__(
        self,
        video_path,
        fps,
        iterations,
        save_iterations,
        mode,
        resume_checkpoint=None
    ):
        super().__init__()

        self.mode = mode
        self.video_path = video_path
        self.fps = fps
        self.iterations = iterations
        self.save_iterations = save_iterations
        self.resume_checkpoint = resume_checkpoint

        self.pipeline = Pipeline()

    def cancel(self):
        self.pipeline.cancel()

    # =========================
    # RUN
    # =========================
    def run(self):

        try:
            ply_path = self.pipeline.run(
                video_path=self.video_path,
                fps=self.fps,
                iterations=self.iterations,
                save_iterations=self.save_iterations,
                resume_checkpoint=self.resume_checkpoint,
                log_callback=self.log_signal.emit,
                progress_callback=self.progress_signal.emit,
                status_callback=self.status_signal.emit,
                mode=self.mode
            )

        except PipelineCancelled:
            self.finished_signal.emit(False, "Pipeline cancelled.", "")

        except PipelineError as e:
            self.finished_signal.emit(False, str(e), "")

        except Exception as e:
            self.log_signal.emit(traceback.format_exc())
            self.finished_signal.emit(False, f"Unexpected error: {e}", "")

        else:
            self.finished_signal.emit(True, "Gaussian pipeline finished.", str(ply_path))
