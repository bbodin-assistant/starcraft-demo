"""Execute the text orders in a real StarCraft II match through NachOS.

Run through the NachOS command-line runner:
python -m demo.run_game --Map PylonAIE_v4 --ComputerRace ZERG --ComputerDifficulty VERY_EASY
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sc2nachos import AbilityId, Api, GameTime, Race, run_from_command_line
from sc2nachos.events import TurnEvent

from demo.orders import parse_orders

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ORDER_FILE = ROOT / "demo" / "orders.txt"

ARTIFACTS.mkdir(parents=True, exist_ok=True)
TELEMETRY_FILE = ARTIFACTS / "telemetry.jsonl"
SCENE_FILE = ARTIFACTS / "scene.json"
TELEMETRY_FILE.write_text("", encoding="utf-8")

AGENTS, ORDERS = parse_orders(ORDER_FILE)
api = Api()

_agent_tags: dict[str, int] = {}
_tick = 0


def _xy(point: Any) -> dict[str, float]:
    return {"x": float(point.x), "y": float(point.y)}


def _zone_points() -> dict[str, Any]:
    start = api.map.start_location
    opponents = list(api.map.opponent_start_locations)
    enemy = opponents[0] if opponents else start.towards(api.map.playable_area.center, 30)
    distance = ((enemy.x - start.x) ** 2 + (enemy.y - start.y) ** 2) ** 0.5
    return {
        "HOME": start,
        "MIDFIELD": start.towards(enemy, distance * 0.5),
        "ENEMY_APPROACH": start.towards(enemy, distance * 0.8),
        "ENEMY_BASE": enemy,
    }


def _write_scene(zones: dict[str, Any]) -> None:
    resolved_orders = []
    for order in ORDERS:
        resolved_orders.append({
            "agent": order.agent,
            "action": order.action,
            "zone": order.zone,
            "unit_tag": _agent_tags[order.agent],
            "target": _xy(zones[order.zone]),
        })
    payload = {
        "scenario": "PylonAIE_v4",
        "map": "PylonAIE_v4",
        "agents": [
            {"name": spec.name, "unit_type": spec.unit_type, "index": spec.index, "unit_tag": _agent_tags[spec.name]}
            for spec in AGENTS
        ],
        "orders": resolved_orders,
        "zones": {name: _xy(point) for name, point in zones.items()},
    }
    SCENE_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _assign_and_issue() -> bool:
    """Bind agent indexes to real SCVs, then issue each order exactly once."""
    workers = sorted(list(api.units.own.workers), key=lambda unit: unit.tag)
    if any(spec.index >= len(workers) for spec in AGENTS):
        return False

    zones = _zone_points()
    for spec in AGENTS:
        _agent_tags[spec.name] = int(workers[spec.index].tag)

    _write_scene(zones)
    order_by_agent = {order.agent: order for order in ORDERS}
    for spec in AGENTS:
        unit = workers[spec.index]
        order = order_by_agent[spec.name]
        ability = AbilityId.MOVE if order.action == "MOVE" else AbilityId.ATTACK
        unit.command(ability, target=zones[order.zone])
        print(
            f"ORDER_EXECUTED agent={spec.name} unit_tag={unit.tag} "
            f"action={order.action} zone={order.zone} target={_xy(zones[order.zone])}",
            flush=True,
        )
    return True


@api.on(TurnEvent, min_interval=GameTime(steps=16))
def capture_scene(event: TurnEvent) -> None:
    """Issue orders once, then record real unit positions throughout the match."""
    global _tick

    if not _agent_tags and not _assign_and_issue():
        return

    current_workers = {int(unit.tag): unit for unit in api.units.own.workers}
    samples = []
    for spec in AGENTS:
        tag = _agent_tags[spec.name]
        unit = current_workers.get(tag)
        if unit is None:
            samples.append({"agent": spec.name, "tag": tag, "alive": False, "x": None, "y": None, "health": 0.0})
        else:
            position = _xy(unit.position)
            samples.append({
                "agent": spec.name,
                "tag": tag,
                "alive": True,
                "x": position["x"],
                "y": position["y"],
                "health": float(unit.health),
            })

    row = {"tick": _tick, "game_time": event.time.to_string(), "agents": samples}
    with TELEMETRY_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    _tick += 1


if __name__ == "__main__":
    run_from_command_line(api, race=Race.TERRAN, name="Order-to-Multi-Agent Demo")
