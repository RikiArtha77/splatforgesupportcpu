import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core.config import PROJECTS_DIR


@dataclass
class Project:
    """
    One run of the pipeline. Layout matches what Gaussian Splatting's
    convert.py produces, so train.py can read it with `-s <root>`:

        root/
          input/              frames extracted from the video
          distorted/
            database.db
            sparse/0/         raw COLMAP model (OPENCV camera)
          images/             undistorted frames      <- train.py
          sparse/0/           undistorted PINHOLE model <- train.py
          output/             trained gaussians (point_cloud/iteration_N)
          pipeline.log
    """

    root: Path

    @property
    def input_dir(self):
        return self.root / "input"

    @property
    def distorted_dir(self):
        return self.root / "distorted"

    @property
    def database_path(self):
        return self.distorted_dir / "database.db"

    @property
    def distorted_sparse_dir(self):
        return self.distorted_dir / "sparse"

    @property
    def images_dir(self):
        return self.root / "images"

    @property
    def sparse_dir(self):
        return self.root / "sparse"

    @property
    def output_dir(self):
        return self.root / "output"

    @property
    def log_path(self):
        return self.root / "pipeline.log"

    @classmethod
    def create(cls, video_path):

        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(video_path).stem).strip("_")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        project = cls(PROJECTS_DIR / f"{stem or 'video'}_{stamp}")

        for folder in [
            project.input_dir,
            project.distorted_sparse_dir,
            project.output_dir,
        ]:
            folder.mkdir(parents=True, exist_ok=True)

        return project


def find_latest_ply(output_dir):
    """Return the point_cloud.ply of the highest saved iteration, or None."""

    best = None
    best_iteration = -1

    for ply in Path(output_dir).glob("point_cloud/iteration_*/point_cloud.ply"):
        try:
            iteration = int(ply.parent.name.split("_")[-1])
        except ValueError:
            continue

        if iteration > best_iteration:
            best, best_iteration = ply, iteration

    return best
