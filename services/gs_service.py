import os
import re
import sys
from pathlib import Path

from core.config import GAUSSIAN_PATH, IS_FROZEN, WORKER_EXE_NAME
from core.project import find_latest_ply
from services.process import PipelineError


TQDM_PATTERN = re.compile(r"Training progress:.*?(\d+)/(\d+)")
LOSS_PATTERN = re.compile(r"Loss=([\d.]+)")


class GaussianService:

    def __init__(self, runner):
        self.runner = runner

    def train_command(self):

        train_script = GAUSSIAN_PATH / "train.py"

        if not train_script.exists():
            raise PipelineError(f"Gaussian Splatting not found: {train_script}")

        if IS_FROZEN:
            # sys.executable is the GUI exe here; the worker exe bundles
            # torch + the CUDA rasterizer and runs train.py for us
            worker = Path(sys.executable).with_name(WORKER_EXE_NAME)
            if not worker.exists():
                raise PipelineError(f"Training worker not found: {worker}")
            return [worker]

        return [sys.executable, train_script]

    def train(
        self,
        project,
        report,
        mode,
        iterations=3000,
        save_every=500,
        resume_checkpoint=None
    ):

        save_iterations = list(range(save_every, iterations, save_every))
        save_iterations.append(iterations)

        command = self.train_command() + [
            "-s", project.root,
            "-m", project.output_dir,
            "--iterations", str(iterations),
            "--save_iterations", *[str(i) for i in save_iterations],
            # no network viewer socket (port 6009) needed inside the app
            "--disable_viewer",
        ]

        if mode.max_train_image_side:
            command += ["--max_image_side", str(mode.max_train_image_side)]

        if mode.max_gaussians:
            command += ["--max_gaussians", str(mode.max_gaussians)]

        if resume_checkpoint:
            command += ["--start_checkpoint", str(resume_checkpoint)]

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["SPLATFORGE_DEVICE"] = mode.device

        if mode.device == "cpu":
            command += ["--data_device", "cpu"]
            env["CUDA_VISIBLE_DEVICES"] = "-1"

        for line in self.runner.run(command, "Gaussian training", cwd=GAUSSIAN_PATH, env=env):

            match = TQDM_PATTERN.search(line)

            if match:
                current, total = int(match.group(1)), int(match.group(2))
                report.fraction(current / max(total, 1))

                loss = LOSS_PATTERN.search(line)
                status = f"Training: iteration {current}/{total}"
                if loss:
                    status += f"  (loss {float(loss.group(1)):.4f})"
                report.status(status)
            else:
                report.log(line)

        ply_path = find_latest_ply(project.output_dir)

        if ply_path is None:
            raise PipelineError(
                "Training finished but no point_cloud.ply was saved in "
                f"{project.output_dir}."
            )

        return ply_path
