"""Capture native StarCraft II render observations from the SC2 API."""

from __future__ import annotations

import shutil
from ctypes.util import find_library
from pathlib import Path

from sc2nachos.run import _game_process

from PIL import Image
from sc2nachos.protocol import _client as sc2_client

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
RENDER_DIR = ARTIFACTS / "render-frames"
WIDTH = 1280
HEIGHT = 720
_frame_count = 0
_last_render_loop = -16
_diagnostic_count = 0
_installed = False


def reset_capture() -> None:
    """Clear frames from any previous run."""
    global _frame_count, _last_render_loop
    shutil.rmtree(RENDER_DIR, ignore_errors=True)
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    _frame_count = 0
    _last_render_loop = -16


def frame_count() -> int:
    return _frame_count


def osmesa_library() -> str | None:
    return find_library("OSMesa")


def install_capture() -> None:
    """Enable SC2 rendered-map observations alongside NachOS raw observations."""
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
        if response.HasField("observation"):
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
        if response.HasField("observation") and response.observation.HasField("render_data"):
            current_loop = int(response.observation.game_loop)
            if current_loop - _last_render_loop < 16:
                return response
            rendered = response.observation.render_data.map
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
                _last_render_loop = current_loop
        return response

    sc2_client._raw_interface = raw_interface_with_render
    sc2_client.Client.join_game.__globals__["_raw_interface"] = raw_interface_with_render
    sc2_client.Client.observation = observation_with_render_capture
    _installed = True
    print("SC2 render hooks installed", flush=True)
