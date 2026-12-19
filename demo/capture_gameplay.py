"""Capture the native StarCraft II client window while the real match runs."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
OUTPUT = ARTIFACTS / "starcraft-rendering.mp4"
WIDTH = 1920
HEIGHT = 1080
FPS = 30


def capture() -> None:
    """Record the X11 display concurrently with the StarCraft II match."""
    display = os.environ.get("DISPLAY")
    if not display:
        raise RuntimeError("DISPLAY is unset. Run this command inside xvfb-run or an X session.")

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    OUTPUT.unlink(missing_ok=True)
    input_display = display if "." in display.rsplit(":", 1)[-1] else f"{display}.0"

    recorder = subprocess.Popen(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
            "-thread_queue_size", "512",
            "-f", "x11grab", "-draw_mouse", "0",
            "-framerate", str(FPS), "-video_size", f"{WIDTH}x{HEIGHT}",
            "-i", input_display,
            "-an", "-c:v", "libx264", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(OUTPUT),
        ],
        stdout=subprocess.DEVNULL,
        stderr=None,
    )

    game_status = 1
    try:
        # Give FFmpeg time to connect to Xvfb before the game opens its window.
        import time
        time.sleep(2)
        if recorder.poll() is not None:
            raise RuntimeError("FFmpeg exited before the game started; X11 capture could not be initialized.")

        def report_windows() -> None:
            time.sleep(4)
            try:
                windows = subprocess.run(
                    ["xwininfo", "-root", "-tree"],
                    check=True, capture_output=True, text=True, timeout=5,
                )
                print("X11 window tree during match:\\n" + windows.stdout, flush=True)
            except (OSError, subprocess.SubprocessError) as error:
                print(f"Could not inspect X11 windows: {error}", flush=True)

        threading.Thread(target=report_windows, daemon=True).start()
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
        game_status = game.returncode
    finally:
        if recorder.poll() is None:
            recorder.send_signal(signal.SIGINT)
        try:
            recorder.wait(timeout=30)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait(timeout=10)

    if game_status != 0:
        raise subprocess.CalledProcessError(game_status, "demo.run_game")
    if not OUTPUT.exists() or OUTPUT.stat().st_size < 10_000:
        raise RuntimeError("Native StarCraft screen recording is missing or unexpectedly small.")

    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(OUTPUT),
        ],
        check=True, capture_output=True, text=True,
    )
    duration = float(probe.stdout.strip())
    if duration < 5:
        raise RuntimeError(f"Native StarCraft screen recording is too short ({duration:.2f}s).")

    # A valid H.264 file can still be a blank Xvfb desktop. Sample one frame per
    # second and reject a capture that never contains visible rendered content.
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
        raise RuntimeError(
            "The StarCraft capture is black: no visible client rendering was detected on the X11 display."
        )
    print(
        f"Captured native StarCraft II display: {OUTPUT} "
        f"({duration:.1f}s, {OUTPUT.stat().st_size} bytes, peak sampled luma {max(luminance):.1f})"
    )


if __name__ == "__main__":
    capture()
