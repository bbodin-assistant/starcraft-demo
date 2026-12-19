"""Capture and camera-track native StarCraft II render observations."""

from __future__ import annotations

import json
import shutil
from ctypes.util import find_library
from pathlib import Path
from statistics import mean

from PIL import Image
from s2clientprotocol import common_pb2, sc2api_pb2
from sc2nachos.run import _game_process
from sc2nachos.protocol import _client as sc2_client

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
RENDER_DIR = ARTIFACTS / "render-frames"
TRACK_FILE = ARTIFACTS / "render-camera-track.jsonl"
WIDTH = 1280
HEIGHT = 720
_frame_count = 0
_last_render_loop = -16
_diagnostic_count = 0
_installed = False
_follow_tags: tuple[int, ...] = ()
_render_client = None


def reset_capture() -> None:
    """Clear frames and camera diagnostics from any previous run."""
    global _frame_count, _last_render_loop, _diagnostic_count, _follow_tags, _render_client
    shutil.rmtree(RENDER_DIR, ignore_errors=True)
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    TRACK_FILE.write_text("", encoding="utf-8")
    _frame_count = 0
    _last_render_loop = -16
    _diagnostic_count = 0
    _follow_tags = ()
    _render_client = None


def set_render_client(client) -> None:
    """Select the live observer client used for native rendered frames."""
    global _render_client
    _render_client = client


def set_camera_follow_tags(tags) -> None:
    """Set the exact live unit tags the native render camera must keep in frame."""
    global _follow_tags
    _follow_tags = tuple(int(tag) for tag in tags)


def frame_count() -> int:
    return _frame_count


def osmesa_library() -> str | None:
    return find_library("OSMesa")


def _follow_camera(client, observation) -> None:
    """Move the in-game render camera to frame the ordered units, not the unattended home base."""
    if not _follow_tags or not observation.HasField("raw_data"):
        return
    by_tag = {
        int(unit.tag): unit
        for unit in observation.raw_data.units
        if int(unit.tag) in _follow_tags
    }
    positions = [
        (float(by_tag[tag].pos.x), float(by_tag[tag].pos.y))
        for tag in _follow_tags
        if tag in by_tag
    ]
    if not positions:
        return

    center_x = mean(point[0] for point in positions)
    center_y = mean(point[1] for point in positions)
    spread = max(
        max(point[0] for point in positions) - min(point[0] for point in positions),
        max(point[1] for point in positions) - min(point[1] for point in positions),
    )
    # Zoom out as the three agents fan out so all ordered units remain visible.
    distance = max(28.0, spread * 2.4 + 24.0)
    request = sc2api_pb2.Request(
        observer_action=sc2api_pb2.RequestObserverAction(
            actions=[
                sc2api_pb2.ObserverAction(
                    camera_move=sc2api_pb2.ActionObserverCameraMove(
                        world_pos=common_pb2.Point2D(x=center_x, y=center_y),
                        distance=distance,
                    )
                )
            ]
        )
    )
    # SC2 only accepts observer camera actions from an observer connection.
    client._send(request, "obs_action")
    with TRACK_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "frame": _frame_count,
            "game_loop": int(observation.game_loop),
            "camera_x": center_x,
            "camera_y": center_y,
            "camera_distance": distance,
            "units": [
                {"tag": tag, "x": x, "y": y}
                for tag, (x, y) in zip(
                    [tag for tag in _follow_tags if tag in by_tag], positions
                )
            ],
        }) + "\n")


def install_capture() -> None:
    """Enable SC2 rendered-map observations and follow the commanded agents."""
    global _installed
    if _installed:
        return

    original_raw_interface = sc2_client._raw_interface
    original_observation = sc2_client.Client.observation
    original_launch_command = _game_process.launch_command
    osmesa_path = osmesa_library()
    if osmesa_path:
        def launch_command_with_osmesa(*args, **kwargs):
            command = original_launch_command(*args, **kwargs)
            return [*command, "-osmesapath", osmesa_path]

        _game_process.launch_command = launch_command_with_osmesa
        print(f"SC2 launch configured with OSMesa: {osmesa_path}", flush=True)
    else:
        print("OSMesa is not installed; native render capture will fail until libosmesa6 is installed.", flush=True)
    print(
        f"Installing SC2 render hooks: module={sc2_client.__name__}, "
        f"client_module={sc2_client.Client.__module__}, "
        f"method_globals_match={sc2_client.Client.join_game.__globals__ is sc2_client.__dict__}",
        flush=True,
    )

    def raw_interface_with_render(*, raw_affects_selection: bool):
        options = original_raw_interface(raw_affects_selection=raw_affects_selection)
        options.render.resolution.x = WIDTH
        options.render.resolution.y = HEIGHT
        options.render.minimap_resolution.x = 256
        options.render.minimap_resolution.y = 256
        print(
            f"SC2 render requested: {WIDTH}x{HEIGHT}, "
            f"render_enabled={options.HasField('render')}",
            flush=True,
        )
        return options

    def observation_with_render_capture(self, *, game_loop: int | None = None):
        global _frame_count, _last_render_loop, _diagnostic_count
        if _diagnostic_count == 0:
            print(f"SC2 observation hook called: game_loop={game_loop}", flush=True)
        response = original_observation(self, game_loop=game_loop)
        if self is _render_client and response.HasField("observation"):
            observation = response.observation
            if _diagnostic_count < 3:
                has_render = observation.HasField("render_data")
                if has_render:
                    image = observation.render_data.map
                    print(
                        f"SC2 render response: loop={observation.game_loop}, "
                        f"render_data={has_render}, image_data={image.HasField('data')}, "
                        f"image_size={image.size if image.HasField('size') else None}, "
                        f"bits_per_pixel={image.bits_per_pixel}, bytes={len(image.data)}",
                        flush=True,
                    )
                else:
                    print(
                        f"SC2 render response: loop={observation.game_loop}, render_data=False",
                        flush=True,
                    )
                _diagnostic_count += 1
            if observation.HasField("render_data") and int(observation.game_loop) - _last_render_loop >= 16:
                rendered = observation.render_data.map
                if rendered.HasField("data") and rendered.HasField("size"):
                    width, height = int(rendered.size.x), int(rendered.size.y)
                    if rendered.bits_per_pixel == 24 and len(rendered.data) == width * height * 3:
                        frame = Image.frombytes("RGB", (width, height), rendered.data)
                    elif rendered.bits_per_pixel == 32 and len(rendered.data) == width * height * 4:
                        frame = Image.frombytes("RGBA", (width, height), rendered.data).convert("RGB")
                    else:
                        raise RuntimeError(
                            f"Unexpected SC2 render format: {rendered.bits_per_pixel} bits/pixel, "
                            f"{len(rendered.data)} bytes for {width}x{height}"
                        )
                    RENDER_DIR.mkdir(parents=True, exist_ok=True)
                    frame.save(RENDER_DIR / f"frame-{_frame_count:06d}.png")
                    _frame_count += 1
                    _last_render_loop = int(observation.game_loop)
            # Apply camera position after saving this observation; the next rendered
            # observation is then framed around the ordered agents' current positions.
            _follow_camera(self, observation)
        return response

    sc2_client._raw_interface = raw_interface_with_render
    sc2_client.Client.join_game.__globals__["_raw_interface"] = raw_interface_with_render
    sc2_client.Client.observation = observation_with_render_capture
    _installed = True
    print("SC2 render and unit-follow camera hooks installed", flush=True)
