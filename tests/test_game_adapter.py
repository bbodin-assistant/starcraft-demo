import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sc2nachos import AbilityId

from demo import run_game


class FakePoint:
    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)

    def towards(self, other, distance):
        dx = other.x - self.x
        dy = other.y - self.y
        length = (dx * dx + dy * dy) ** 0.5
        if not length:
            return FakePoint(self.x, self.y)
        return FakePoint(self.x + dx / length * distance, self.y + dy / length * distance)


class FakeUnit:
    def __init__(self, tag, x, y):
        self.tag = tag
        self.position = FakePoint(x, y)
        self.health = 45
        self.issued = []

    def issue(self, ability, *, target):
        self.issued.append((ability, target))


class GameAdapterTests(unittest.TestCase):
    def test_orders_are_issued_to_deterministically_selected_units(self):
        workers = [FakeUnit(30, 1, 1), FakeUnit(10, 2, 2), FakeUnit(20, 3, 3)]
        fake_api = SimpleNamespace(
            map=SimpleNamespace(
                start_location=FakePoint(10, 10),
                opponent_start_locations=(FakePoint(50, 50),),
                name="PylonAIE_v4",
            ),
            units=SimpleNamespace(own=SimpleNamespace(workers=workers)),
        )

        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(run_game, "api", fake_api),
                patch.object(run_game, "ARTIFACTS", Path(directory)),
            ):
                run_game._agent_tags.clear()
                self.assertTrue(run_game._assign_and_issue())
                scene = json.loads((Path(directory) / "scene.json").read_text(encoding="utf-8"))

        # Agent indexes are assigned after sorting by the actual game unit tag.
        self.assertEqual(run_game._agent_tags, {"alpha": 10, "bravo": 20, "charlie": 30})
        by_tag = {unit.tag: unit for unit in workers}
        self.assertEqual(by_tag[10].issued[0][0], AbilityId.MOVE)
        self.assertEqual(by_tag[20].issued[0][0], AbilityId.MOVE)
        self.assertEqual(by_tag[30].issued[0][0], AbilityId.ATTACK)
        self.assertEqual(len(scene["orders"]), 3)
        self.assertEqual(scene["map"], "PylonAIE_v4")


if __name__ == "__main__":
    unittest.main()
