from datetime import datetime

from core.compute import MODES, NORMAL
from core.project import Project
from services.process import ProcessRunner, PipelineCancelled
from services.ffmpeg_service import FFmpegService
from services.colmap_service import ColmapService
from services.gs_service import GaussianService


class Reporter:
    """
    Forwards log / status / progress to the UI and keeps a log file.
    Each stage owns a slice of the 0-100 progress bar.
    """

    def __init__(self, log_callback, progress_callback, status_callback):
        self._log_callback = log_callback
        self._progress_callback = progress_callback
        self._status_callback = status_callback
        self._log_file = None
        self._start = 0
        self._end = 100

    def open_log_file(self, path):
        self._log_file = open(path, "a", encoding="utf-8")

    def close(self):
        if self._log_file:
            self._log_file.close()
            self._log_file = None

    def log(self, text):
        if self._log_file:
            stamp = datetime.now().strftime("%H:%M:%S")
            self._log_file.write(f"[{stamp}] {text}\n")
            self._log_file.flush()
        self._log_callback(text)

    def status(self, text):
        self._status_callback(text)

    def stage(self, name, start, end):
        self._start, self._end = start, end
        self.log(f"===== {name} =====")
        self.status(name)
        self._progress_callback(start)

    def fraction(self, value):
        value = min(max(value, 0.0), 1.0)
        self._progress_callback(int(self._start + (self._end - self._start) * value))


class Pipeline:

    def __init__(self):
        self.runner = ProcessRunner()
        self.ffmpeg = FFmpegService(self.runner)
        self.colmap = ColmapService(self.runner)
        self.gaussian = GaussianService(self.runner)
        self.project = None

    def cancel(self):
        self.runner.cancel()

    def run(
        self,
        video_path,
        fps,
        iterations,
        save_iterations,
        resume_checkpoint,
        log_callback,
        progress_callback,
        status_callback=lambda text: None,
        mode=MODES[NORMAL]
    ):
        """Returns the path of the trained point_cloud.ply."""

        report = Reporter(log_callback, progress_callback, status_callback)

        self.project = Project.create(video_path)
        report.open_log_file(self.project.log_path)

        try:
            report.log(f"Project folder: {self.project.root}")
            report.log(f"Mode: {mode.label}")

            # =========================
            # FFMPEG
            # =========================
            report.stage("FFmpeg: extracting frames", 0, 10)

            num_frames = self.ffmpeg.extract_frames(
                video_path,
                self.project.input_dir,
                report,
                fps,
                mode.max_frame_size
            )

            # =========================
            # COLMAP
            # =========================
            self.colmap.run_colmap(self.project, num_frames, report, mode)

            # =========================
            # GAUSSIAN
            # =========================
            report.stage("Gaussian Splatting: training", 55, 100)

            ply_path = self.gaussian.train(
                self.project,
                report,
                mode,
                iterations,
                save_iterations,
                resume_checkpoint
            )

            progress_callback(100)
            report.status("Done")
            report.log(f"Result: {ply_path}")

            return ply_path

        except PipelineCancelled:
            report.log("Pipeline cancelled by user")
            raise

        except Exception as e:
            report.log(f"[ERROR] {e}")
            raise

        finally:
            report.close()
