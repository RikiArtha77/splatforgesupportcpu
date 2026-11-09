import re

from core.config import FFMPEG_PATH, MIN_FRAMES
from services.process import PipelineError


class FFmpegService:

    def __init__(self, runner):
        self.runner = runner

    def extract_frames(self, video_path, output_dir, report, fps, max_frame_size):

        if not FFMPEG_PATH.exists():
            raise PipelineError(f"FFmpeg not found: {FFMPEG_PATH}")

        output_pattern = output_dir / "frame_%05d.png"

        # Keep the long side <= max_frame_size: COLMAP gets much slower on
        # 4K frames and train.py rescales anything above 1.6K anyway.
        scale = (
            f"scale='if(gte(iw,ih),min({max_frame_size},iw),-2)'"
            f":'if(gte(iw,ih),-2,min({max_frame_size},ih))'"
        )

        command = [
            FFMPEG_PATH,
            "-hide_banner",
            "-y",
            "-i", video_path,
            "-vf", f"fps={fps},{scale}",
            output_pattern,
        ]

        for line in self.runner.run(command, "FFmpeg"):
            match = re.match(r"frame=\s*(\d+)", line)
            if match:
                report.status(f"Extracting frames: {match.group(1)}")
            else:
                report.log(line)

        frames = sorted(output_dir.glob("frame_*.png"))

        if len(frames) < MIN_FRAMES:
            raise PipelineError(
                f"Only {len(frames)} frames were extracted (need at least "
                f"{MIN_FRAMES}). Use a longer video or a higher FPS value."
            )

        report.log(f"Extracted {len(frames)} frames")

        return len(frames)
