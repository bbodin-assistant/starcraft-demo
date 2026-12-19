"""Parser for the small, explicit order language used by the demo."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ACTIONS = {"MOVE", "ATTACK"}
ZONES = {"HOME", "MIDFIELD", "ENEMY_APPROACH", "ENEMY_BASE"}
UNIT_TYPES = {"SCV"}


@dataclass(frozen=True)
class AgentSpec:
    name: str
    unit_type: str
    index: int


@dataclass(frozen=True)
class Order:
    agent: str
    action: str
    zone: str


def parse_orders(path: str | Path) -> tuple[list[AgentSpec], list[Order]]:
    """Parse and validate AGENT and ORDER declarations."""
    agents: list[AgentSpec] = []
    orders: list[Order] = []
    names: set[str] = set()

    for line_number, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if parts[0] == "AGENT":
            if len(parts) != 4:
                raise ValueError(f"line {line_number}: expected AGENT <name> <unit-type> <index>")
            _, name, unit_type, index_text = parts
            if name in names:
                raise ValueError(f"line {line_number}: duplicate agent {name!r}")
            if unit_type not in UNIT_TYPES:
                raise ValueError(f"line {line_number}: unsupported unit type {unit_type!r}")
            try:
                index = int(index_text)
            except ValueError as exc:
                raise ValueError(f"line {line_number}: agent index must be an integer") from exc
            if index < 0:
                raise ValueError(f"line {line_number}: agent index must be zero or greater")
            names.add(name)
            agents.append(AgentSpec(name, unit_type, index))
        elif parts[0] == "ORDER":
            if len(parts) != 4:
                raise ValueError(f"line {line_number}: expected ORDER <agent> <MOVE|ATTACK> <zone>")
            _, agent, action, zone = parts
            if action not in ACTIONS:
                raise ValueError(f"line {line_number}: unsupported action {action!r}")
            if zone not in ZONES:
                raise ValueError(f"line {line_number}: unsupported zone {zone!r}")
            orders.append(Order(agent, action, zone))
        else:
            raise ValueError(f"line {line_number}: expected AGENT or ORDER")

    if not agents:
        raise ValueError("the order file declares no agents")
    if len({agent.index for agent in agents}) != len(agents):
        raise ValueError("two agents cannot claim the same unit index")

    order_agents = [order.agent for order in orders]
    unknown = sorted(set(order_agents) - names)
    if unknown:
        raise ValueError(f"orders refer to undeclared agents: {', '.join(unknown)}")
    missing = sorted(names - set(order_agents))
    if missing:
        raise ValueError(f"agents without an order: {', '.join(missing)}")
    duplicates = sorted(name for name in set(order_agents) if order_agents.count(name) > 1)
    if duplicates:
        raise ValueError(f"agents have more than one order: {', '.join(duplicates)}")

    return agents, orders
