"""Run a real match and encode native SC2 frames focused on the commanded attack SCV."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from demo.sc2_render_capture import RENDER_DIR, TRACK_FILE, osmesa_library

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
OUTPUT = ARTIFACTS / "starcraft-rendering.mp4"
TELEMETRY = ARTIFACTS / "telemetry.jsonl"


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        raise RuntimeError(f"Required capture data is missing: {path}")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def capture() -> None:
    """Run StarCraft II, collect native render frames, and verify the camera follows the attack SCV."""
    if not osmesa_library():
        raise RuntimeError("OSMesa was not found. Install libosmesa6 and libosmesa6-dev.")
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    OUTPUT.unlink(missing_ok=True)
    shutil.rmtree(RENDER_DIR, ignore_errors=True)
    TRACK_FILE.write_text("", encoding="utf-8")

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
    telemetry = _read_jsonl(TELEMETRY)
    track = _read_jsonl(TRACK_FILE)
    scene = json.loads((ARTIFACTS / "scene.json").read_text(encoding="utf-8"))
    if len(frames) < 5 or len(telemetry) < 5 or len(track) < 5:
        raise RuntimeError(
            f"Incomplete live capture: {len(frames)} render frames, "
            f"{len(telemetry)} telemetry samples, {len(track)} camera samples."
        )

    expected_tags = {int(agent["unit_tag"]) for agent in scene["agents"]}
    if any({int(unit["tag"]) for unit in sample["units"]} != expected_tags for sample in track):
        raise RuntimeError("Native camera track did not include all three ordered SCVs.")
    if len(frames) != len(telemetry):
        raise RuntimeError(
            f"Native video has {len(frames)} frames but the live match has "
            f"{len(telemetry)} telemetry samples; refusing a mismatched recording."
        )

    focus_order = next((order for order in scene["orders"] if order["action"] == "ATTACK"), scene["orders"][-1])
    focus_tag = int(focus_order["unit_tag"])
    home = scene["zones"]["HOME"]
    if not any(
        ((sample["camera_x"] - home["x"]) ** 2 + (sample["camera_y"] - home["y"]) ** 2) ** 0.5 > 20
        for sample in track
    ):
        raise RuntimeError("Native camera stayed at the home base instead of following the attack SCV.")

    final_agents = {int(agent["tag"]): agent for agent in telemetry[-1]["agents"]}
    focus_agent = final_agents.get(focus_tag)
    if focus_agent is None or focus_agent["x"] is None or focus_agent["y"] is None:
        raise RuntimeError("The commanded attack SCV is missing from final telemetry.")
    final_camera = track[-1]
    if int(final_camera.get("focus_tag", -1)) != focus_tag:
        raise RuntimeError("Native camera did not follow the SCV assigned the ATTACK order.")
    camera_error = (
        (final_camera["camera_x"] - float(focus_agent["x"])) ** 2
        + (final_camera["camera_y"] - float(focus_agent["y"])) ** 2
    ) ** 0.5
    if camera_error > 5.0:
        raise RuntimeError(
            f"Native camera is not centered on the attack SCV at match end (offset {camera_error:.1f})."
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
            "ffprobe", "-v", "error", "-count_frames",
            "-show_entries", "stream=nb_read_frames:format=duration",
            "-of", "json", str(OUTPUT),
        ],
        check=True, capture_output=True, text=True,
    )
    probe_data = json.loads(probe.stdout)
    duration = float(probe_data["format"]["duration"])
    video_frames = int(probe_data["streams"][0]["nb_read_frames"])
    if (
        duration < 2
        or not OUTPUT.exists()
        or OUTPUT.stat().st_size < 10_000
        or video_frames != len(telemetry)
    ):
        raise RuntimeError(
            f"Native StarCraft video is invalid: {duration:.2f}s, "
            f"{video_frames} encoded frames vs {len(telemetry)} telemetry samples."
        )

    analysis = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-i", str(OUTPUT),
            "-vf", "fps=1,signalstats,metadata=print:file=-",
            "-an", "-f", "null", "-",
        ],
        check=True, capture_output=True, text=True,
    )
    luminance = [
        float(value)
        for value in re.findall(r"lavfi\\.signalstats\\.YAVG=([0-9.]+)", analysis.stdout)
    ]
    if not luminance or max(luminance) <= 20:
        raise RuntimeError("StarCraft returned only black render frames; refusing to publish the video.")

    print(
        f"Captured {video_frames} native StarCraft II frames to {OUTPUT} "
        f"({duration:.1f}s); camera followed attack SCV tag {focus_tag} "
        f"and tracked all {len(expected_tags)} ordered SCVs."
    )
    shutil.rmtree(RENDER_DIR, ignore_errors=True)


if __name__ == "__main__":
    capture()
