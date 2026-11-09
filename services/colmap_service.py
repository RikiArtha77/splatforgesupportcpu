import re
import shutil
import struct

from core.config import COLMAP_PATH
from services.process import PipelineError, PipelineCancelled


# Exhaustive matching is the most robust for object captures but grows
# quadratically; past this many frames sequential matching is used.
EXHAUSTIVE_MATCH_LIMIT = 150


class ColmapService:
    """
    Same steps as Gaussian Splatting's convert.py:
    feature extraction -> matching -> mapping -> undistortion.
    The undistortion step is what turns the OPENCV camera into the
    PINHOLE camera that train.py requires.
    """

    def __init__(self, runner):
        self.runner = runner

    def run_colmap(self, project, num_frames, report, mode):

        if not COLMAP_PATH.exists():
            raise PipelineError(f"COLMAP not found: {COLMAP_PATH}")

        # =========================
        # 1. FEATURE EXTRACTOR
        # =========================
        report.stage("COLMAP: extracting features", 10, 20)

        feature_command = [
            COLMAP_PATH,
            "feature_extractor",
            "--database_path", project.database_path,
            "--image_path", project.input_dir,
            # every frame of a video comes from the same camera
            "--ImageReader.single_camera", "1",
            "--ImageReader.camera_model", "OPENCV",
        ]

        if mode.max_sift_features:
            feature_command += ["--SiftExtraction.max_num_features", str(mode.max_sift_features)]

        self._run_on_device(
            mode,
            feature_command,
            "--FeatureExtraction.use_gpu",
            "COLMAP feature_extractor",
            report,
            progress_pattern=r"Processed file \[(\d+)/(\d+)\]",
        )

        # =========================
        # 2. MATCHER
        # =========================
        report.stage("COLMAP: matching features", 20, 35)

        if num_frames <= EXHAUSTIVE_MATCH_LIMIT:
            matcher_command = [
                COLMAP_PATH,
                "exhaustive_matcher",
                "--database_path", project.database_path,
            ]
            progress_pattern = r"Processing block \[(\d+)/(\d+)"
        else:
            matcher_command = [
                COLMAP_PATH,
                "sequential_matcher",
                "--database_path", project.database_path,
                "--SequentialMatching.overlap", "20",
            ]
            progress_pattern = r"Matching image \[(\d+)/(\d+)\]"

        self._run_on_device(
            mode,
            matcher_command,
            "--FeatureMatching.use_gpu",
            "COLMAP matcher",
            report,
            progress_pattern=progress_pattern,
        )

        # =========================
        # 3. MAPPER
        # =========================
        report.stage("COLMAP: reconstructing cameras", 35, 50)

        mapper_command = [
            COLMAP_PATH,
            "mapper",
            "--database_path", project.database_path,
            "--image_path", project.input_dir,
            "--output_path", project.distorted_sparse_dir,
            "--Mapper.ba_global_function_tolerance", "0.000001",
        ]

        registered = 0
        for line in self.runner.run(mapper_command, "COLMAP mapper"):
            report.log(line)
            match = re.search(r"Registering image #\d+ \((?:num_reg_\w+=)?(\d+)\)", line)
            if match:
                registered = int(match.group(1))
                report.fraction(registered / num_frames)
                report.status(
                    f"COLMAP: registered {registered}/{num_frames} frames"
                )

        model_dir, registered = self._best_model(project)

        if model_dir is None or registered < 3:
            raise PipelineError(
                "COLMAP could not reconstruct the camera positions "
                f"({registered} of {num_frames} frames registered). "
                "Record the object slowly from many angles, with good "
                "lighting and textured surroundings, or raise the FPS."
            )

        report.log(
            f"Using COLMAP model '{model_dir.name}': "
            f"{registered}/{num_frames} frames registered"
        )

        if registered < num_frames * 0.5:
            report.log(
                "[WARNING] Less than half of the frames were registered, "
                "the result may be incomplete."
            )

        # =========================
        # 4. UNDISTORT
        # =========================
        report.stage("COLMAP: undistorting images", 50, 55)

        undistort_command = [
            COLMAP_PATH,
            "image_undistorter",
            "--image_path", project.input_dir,
            "--input_path", model_dir,
            "--output_path", project.root,
            "--output_type", "COLMAP",
        ]

        for line in self.runner.run(undistort_command, "COLMAP image_undistorter"):
            report.log(line)

        # image_undistorter writes the model files directly into sparse/,
        # train.py reads them from sparse/0/
        target = project.sparse_dir / "0"
        target.mkdir(parents=True, exist_ok=True)

        for item in project.sparse_dir.iterdir():
            if item.is_file():
                shutil.move(str(item), str(target / item.name))

        if not (target / "cameras.bin").exists():
            raise PipelineError(
                "COLMAP undistortion produced no camera model "
                f"(expected {target / 'cameras.bin'})."
            )

        return registered

    # =========================
    # HELPERS
    # =========================
    def _run_on_device(self, mode, command, gpu_option, name, report, progress_pattern):

        if not mode.colmap_use_gpu:
            self._run_logged(command + [gpu_option, "0"], name, report, progress_pattern)
            return

        try:
            self._run_logged(command + [gpu_option, "1"], name, report, progress_pattern)

        except PipelineCancelled:
            raise

        except PipelineError as e:
            # SiftGPU needs a working CUDA/OpenGL context; the CPU path is
            # slower but works everywhere
            report.log(f"[WARNING] {name} failed on GPU, retrying on CPU: {e}")
            self._run_logged(command + [gpu_option, "0"], name, report, progress_pattern)

    def _run_logged(self, command, name, report, progress_pattern):

        for line in self.runner.run(command, name):
            report.log(line)
            match = re.search(progress_pattern, line)
            if match:
                current, total = int(match.group(1)), int(match.group(2))
                if total:
                    report.fraction(current / total)

    def _best_model(self, project):

        # mapper may split the scene into several models (0, 1, ...);
        # keep the one with the most registered images
        best_dir, best_count = None, 0

        for model_dir in project.distorted_sparse_dir.iterdir():
            images_bin = model_dir / "images.bin"
            if not images_bin.exists():
                continue

            with open(images_bin, "rb") as f:
                count = struct.unpack("<Q", f.read(8))[0]

            if count > best_count:
                best_dir, best_count = model_dir, count

        return best_dir, best_count
