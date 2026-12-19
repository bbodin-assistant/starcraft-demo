"""Run a real match and encode the native StarCraft II render observations."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from demo.sc2_render_capture import RENDER_DIR, osmesa_library

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
OUTPUT = ARTIFACTS / "starcraft-rendering.mp4"


def capture() -> None:
    """Run StarCraft II, collect its rendered observation frames, and encode them."""
    if not osmesa_library():
        raise RuntimeError("OSMesa was not found. Install libosmesa6 and libosmesa6-dev.")
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    OUTPUT.unlink(missing_ok=True)
    shutil.rmtree(RENDER_DIR, ignore_errors=True)

    game = subprocess.run(
        [
            sys.executable, "-m", "demo.run_game",
            "--Map", "PylonAIE_v4",
            "--ComputerRace", "ZERG",
            "--ComputerDifficulty", "VERY_EASY",
            "--TimeLimit", "90",
            "--ResultFile", str(ARTIFACTS / "result.json"),
            "--ReplayFile", str(ARTIFACTS / "demo.SC2Replay"),
        ],
        cwd=ROOT,
        check=False,
    )
    if game.returncode != 0:
        raise subprocess.CalledProcessError(game.returncode, "demo.run_game")

    frames = sorted(RENDER_DIR.glob("frame-*.png"))
    if len(frames) < 5:
        raise RuntimeError(
            f"StarCraft II returned only {len(frames)} rendered frames; expected at least 5. "
            "Check that libosmesa6 is installed and the SC2 render interface is enabled."
        )

    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
            "-framerate", "12", "-start_number", "0",
            "-i", str(RENDER_DIR / "frame-%06d.png"),
            "-an", "-c:v", "libx264", "-preset", "medium",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(OUTPUT),
        ],
        check=True,
    )

    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(OUTPUT),
        ],
        check=True, capture_output=True, text=True,
    )
    duration = float(probe.stdout.strip())
    if duration < 2 or not OUTPUT.exists() or OUTPUT.stat().st_size < 10_000:
        raise RuntimeError(f"Native StarCraft rendering video is invalid ({duration:.2f}s).")

    analysis = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(OUTPUT),
            "-vf", "fps=1,signalstats,metadata=print:file=-",
            "-an", "-f", "null", "-",
        ],
        check=True, capture_output=True, text=True,
    )
    import re
    luminance = [
        float(value)
        for value in re.findall(r"lavfi\.signalstats\.YAVG=([0-9.]+)", analysis.stdout)
    ]
    if not luminance or max(luminance) <= 20:
        raise RuntimeError("StarCraft returned only black render frames; refusing to publish the video.")

    print(
        f"Captured {len(frames)} native StarCraft II render frames to {OUTPUT} "
        f"({duration:.1f}s, {OUTPUT.stat().st_size} bytes, peak sampled luma {max(luminance):.1f})"
    )
    shutil.rmtree(RENDER_DIR, ignore_errors=True)


if __name__ == "__main__":
    capture()
