"""Run the ordered live match with a separate native-render observer client."""

from __future__ import annotations

import json
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import Any

from s2clientprotocol import sc2api_pb2
from sc2nachos import AbilityId, Api, GameTime, Race
from sc2nachos.events import GameStartEvent, TurnEvent
from sc2nachos.match import AIBuild, Difficulty
from sc2nachos.protocol import GamePorts
from sc2nachos.protocol._connection import connect_client
from sc2nachos.run import GameProcess, Installation, MapFile

from demo.orders import parse_orders
from demo.sc2_render_capture import (
    install_capture,
    reset_capture,
    set_camera_follow_tags,
    set_render_client,
)

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ORDER_FILE = ROOT / "demo" / "orders.txt"

AGENTS, ORDERS = parse_orders(ORDER_FILE)
api = Api()
_agent_tags: dict[str, int] = {}
_tick = 0
_observer_frame_queue: queue.Queue | None = None


def _xy(point: Any) -> dict[str, float]:
    return {"x": float(point.x), "y": float(point.y)}


def _zone_points() -> dict[str, Any]:
    start = api.map.start_location
    opponents = api.map.opponent_start_locations
    if not opponents:
        raise RuntimeError("The selected map has no opponent start location.")
    enemy = opponents[0]
    distance = ((enemy.x - start.x) ** 2 + (enemy.y - start.y) ** 2) ** 0.5
    return {
        "HOME": start,
        "MIDFIELD": start.towards(enemy, distance * 0.5),
        "ENEMY_APPROACH": start.towards(enemy, distance * 0.8),
        "ENEMY_BASE": enemy,
    }


@api.on(GameStartEvent)
def initialize_artifacts(_: GameStartEvent) -> None:
    global _tick
    _tick = 0
    _agent_tags.clear()
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "telemetry.jsonl").write_text("", encoding="utf-8")
    (ARTIFACTS / "scene.json").unlink(missing_ok=True)
    reset_capture()


def _write_scene(zones: dict[str, Any]) -> None:
    payload = {
        "scenario": "PylonAIE_v4",
        "map": api.map.name,
        "agents": [
            {
                "name": spec.name,
                "unit_type": spec.unit_type,
                "index": spec.index,
                "unit_tag": _agent_tags[spec.name],
            }
            for spec in AGENTS
        ],
        "orders": [
            {
                "agent": order.agent,
                "action": order.action,
                "zone": order.zone,
                "unit_tag": _agent_tags[order.agent],
                "target": _xy(zones[order.zone]),
            }
            for order in ORDERS
        ],
        "zones": {name: _xy(point) for name, point in zones.items()},
    }
    (ARTIFACTS / "scene.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _assign_and_issue() -> bool:
    workers = sorted(list(api.units.own.workers), key=lambda unit: unit.tag)
    if any(spec.index >= len(workers) for spec in AGENTS):
        return False

    zones = _zone_points()
    for spec in AGENTS:
        _agent_tags[spec.name] = int(workers[spec.index].tag)
    set_camera_follow_tags(_agent_tags.values())
    _write_scene(zones)

    order_by_agent = {order.agent: order for order in ORDERS}
    for spec in AGENTS:
        unit = workers[spec.index]
        order = order_by_agent[spec.name]
        ability = AbilityId.MOVE if order.action == "MOVE" else AbilityId.ATTACK
        unit.issue(ability, target=zones[order.zone])
        print(
            f"ORDER_EXECUTED agent={spec.name} unit_tag={unit.tag} "
            f"action={order.action} zone={order.zone} target={_xy(zones[order.zone])}",
            flush=True,
        )
    return True


@api.on(TurnEvent, min_interval=GameTime(steps=16))
def capture_scene(event: TurnEvent) -> None:
    global _tick
    if not _agent_tags and not _assign_and_issue():
        return

    current_workers = {int(unit.tag): unit for unit in api.units.own.workers}
    samples = []
    for spec in AGENTS:
        tag = _agent_tags[spec.name]
        unit = current_workers.get(tag)
        if unit is None:
            samples.append(
                {"agent": spec.name, "tag": tag, "alive": False, "x": None, "y": None, "health": 0.0}
            )
        else:
            position = _xy(unit.position)
            samples.append(
                {
                    "agent": spec.name,
                    "tag": tag,
                    "alive": True,
                    "x": position["x"],
                    "y": position["y"],
                    "health": float(unit.health),
                }
            )

    with (ARTIFACTS / "telemetry.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({"tick": _tick, "game_time": event.time.to_string(), "agents": samples}) + "\n"
        )
    _tick += 1
    if _observer_frame_queue is None:
        raise RuntimeError("The native SC2 observer frame queue is not running.")
    _observer_frame_queue.put(int(event.time.steps))


def _observer_options() -> sc2api_pb2.InterfaceOptions:
    options = sc2api_pb2.InterfaceOptions(
        raw=True,
        score=True,
        show_cloaked=True,
        show_burrowed_shadows=True,
        show_placeholders=True,
        raw_affects_selection=False,
        raw_crop_to_playable_area=False,
    )
    options.render.resolution.x = 1280
    options.render.resolution.y = 720
    options.render.minimap_resolution.x = 256
    options.render.minimap_resolution.y = 256
    return options


def _add_multiplayer_ports(request, ports: GamePorts) -> None:
    request.server_ports.game_port = ports.server.game
    request.server_ports.base_port = ports.server.base
    for pair in ports.players:
        request.client_ports.add(game_port=pair.game, base_port=pair.base)


def run_with_observer() -> None:
    global _observer_frame_queue
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    install_capture()
    reset_capture()

    installation = Installation.find()
    map_file = MapFile.find("PylonAIE_v4", installation=installation)
    base_build = installation.build_to_launch()
    ports = GamePorts.from_start_port(30000)

    with GameProcess.launch(installation, base_build=base_build, window=(1280, 720)) as host_game:
        with GameProcess.launch(installation, base_build=base_build, window=(1280, 720)) as observer_game:
            with (
                closing(connect_client(host_game.url, record_to=None)) as player_client,
                closing(connect_client(observer_game.url, record_to=None)) as observer_client,
            ):
                create = sc2api_pb2.RequestCreateGame(
                    local_map=sc2api_pb2.LocalMap(map_path=str(map_file.path)),
                    player_setup=[
                        sc2api_pb2.PlayerSetup(type=sc2api_pb2.Participant),
                        sc2api_pb2.PlayerSetup(
                            type=sc2api_pb2.Computer,
                            race=Race.ZERG.value,
                            difficulty=Difficulty.VERY_EASY.value,
                            ai_build=AIBuild.RANDOM.value,
                        ),
                    ],
                    realtime=False,
                )
                print("Creating live StarCraft II match", flush=True)
                created = player_client._send(
                    sc2api_pb2.Request(create_game=create), "create_game"
                ).create_game
                if created.HasField("error"):
                    raise RuntimeError(f"StarCraft refused to create the match: {created.error_details}")

                observer_join = sc2api_pb2.RequestJoinGame(
                    observed_player_id=0,
                    options=_observer_options(),
                )
                _add_multiplayer_ports(observer_join, ports)

                print("Joining participant and live observer clients", flush=True)
                pool = ThreadPoolExecutor(max_workers=2)
                observer_future = pool.submit(
                    observer_client._send,
                    sc2api_pb2.Request(join_game=observer_join),
                    "join_game",
                )
                player_future = pool.submit(
                    player_client.join_game,
                    Race.TERRAN,
                    name="Order-to-Multi-Agent Demo",
                    ports=ports,
                )
                try:
                    player_id = player_future.result(timeout=90)
                    if player_id != 0:
                        raise RuntimeError(
                            f"Expected the first participant to have player id 0, got {player_id}."
                        )
                    observer_response = observer_future.result(timeout=90).join_game
                except Exception:
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise
                else:
                    pool.shutdown(wait=True)

                if observer_response.HasField("error"):
                    raise RuntimeError(
                        f"StarCraft refused the observer connection: {observer_response.error_details}"
                    )
                observer_client._player_id = observer_response.player_id
                set_render_client(observer_client)
                print(
                    f"Live observer joined: observed_player_id={player_id}, "
                    f"observer_connection_id={observer_response.player_id}",
                    flush=True,
                )

                frame_queue: queue.Queue = queue.Queue()
                _observer_frame_queue = frame_queue
                observer_errors: list[Exception] = []

                def observe_frames() -> None:
                    while True:
                        game_loop = frame_queue.get()
                        try:
                            if game_loop is None:
                                return
                            if not observer_errors:
                                observer_client.observation(game_loop=int(game_loop))
                        except Exception as exc:
                            observer_errors.append(exc)
                        finally:
                            frame_queue.task_done()

                observer_thread = threading.Thread(target=observe_frames, daemon=True)
                observer_thread.start()
                try:
                    result = api.play(
                        player_client,
                        steps_per_turn=1,
                        time_limit=GameTime(seconds=90),
                        save_replay_to=ARTIFACTS / "demo.SC2Replay",
                    )
                finally:
                    frame_queue.join()
                    frame_queue.put(None)
                    frame_queue.join()
                    observer_thread.join(timeout=15)
                    _observer_frame_queue = None

                if observer_errors:
                    raise RuntimeError(f"Native SC2 observer capture failed: {observer_errors[0]}")
                result_data = {
                    "result": result.name,
                    "map": api.map.name,
                    "game_time": round(api.time.seconds, 3),
                    "opponent_actual_race": api.enemy.race.name if api.enemy.race is not None else None,
                }
                (ARTIFACTS / "result.json").write_text(json.dumps(result_data), encoding="utf-8")
                print(f"Match completed: {result_data}", flush=True)
                observer_client.leave_game()
                player_client.leave_game()
                observer_client.quit()
                player_client.quit()
                _observer_frame_queue = None


if __name__ == "__main__":
    run_with_observer()
