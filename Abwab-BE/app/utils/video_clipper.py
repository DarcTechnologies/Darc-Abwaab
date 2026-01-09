# app/utils/video_clipper.py

import shutil
import subprocess
from typing import Optional


def parse_timestamp(ts: str) -> float:
    """
    Parse 'HH:MM:SS', 'MM:SS' or 'SS' -> seconds (float).
    """
    ts = str(ts).strip()
    if ":" not in ts:
        return float(ts)
    parts = [float(p) for p in ts.split(":")]
    if len(parts) == 3:
        h, m, s = parts
    elif len(parts) == 2:
        h, m, s = 0.0, parts[0], parts[1]
    else:
        raise ValueError(f"Invalid timestamp: {ts}")
    return h * 3600 + m * 60 + s


def clip_with_ffmpeg(
    input_path: str,
    timestamp: str,
    duration: int = 20,
    output_path: Optional[str] = None,
    accurate: bool = True,
) -> str:
    """
    Pure ffmpeg trimming.

    - input_path can be:
        - a local file path
        - an HTTP/HTTPS URL (GCP signed URL, Supabase URL, etc.)
    - accurate=True: re-encode video for frame-accurate start (slower).
      This is better for highlight clips.
    """
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found on PATH. Please install it first.")

    if output_path is None:
        safe_ts = str(timestamp).replace(":", "-")
        suffix = "_accurate" if accurate else "_copy"
        output_path = f"clip_{safe_ts}_{duration}s{suffix}.mp4"

    # Center the window around the timestamp: 10s before, 10s after by default
    t_center = parse_timestamp(timestamp)
    start = max(0.0, t_center - duration / 2.0)

    if accurate:
        # Decode & re-encode for more precise cuts
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            input_path,  # can be URL
            "-t",
            str(duration),
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-preset",
            "veryfast",
            output_path,
        ]
    else:
        # Very fast, but cuts at keyframes (may start slightly before ts)
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            input_path,
            "-t",
            str(duration),
            "-c",
            "copy",
            output_path,
        ]

    subprocess.run(cmd, check=True)
    return output_path


def clip_around_timestamp(
    input_path: str,
    timestamp: str,
    duration: int = 20,
    output_path: Optional[str] = None,
) -> str:
    """
    Unified API for this project:
      - always uses ffmpeg
      - duration is total window (e.g. 20s for 10 before + 10 after)
      - input_path can be URL OR local
    """
    return clip_with_ffmpeg(
        input_path=input_path,
        timestamp=timestamp,
        duration=duration,
        output_path=output_path,
        accurate=True,
    )
