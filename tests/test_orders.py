from pathlib import Path
import tempfile
import unittest

from demo.orders import parse_orders


class OrderParserTests(unittest.TestCase):
    def parse(self, text: str):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "orders.txt"
            path.write_text(text, encoding="utf-8")
            return parse_orders(path)

    def test_example_orders_parse(self):
        agents, orders = self.parse(
            "AGENT alpha SCV 0\n"
            "AGENT bravo SCV 1\n"
            "ORDER alpha MOVE MIDFIELD\n"
            "ORDER bravo ATTACK ENEMY_APPROACH\n"
        )
        self.assertEqual([agent.name for agent in agents], ["alpha", "bravo"])
        self.assertEqual(orders[0].action, "MOVE")
        self.assertEqual(orders[1].zone, "ENEMY_APPROACH")

    def test_unknown_agent_fails(self):
        with self.assertRaisesRegex(ValueError, "undeclared"):
            self.parse("AGENT alpha SCV 0\nORDER bravo MOVE HOME\n")

    def test_missing_order_fails(self):
        with self.assertRaisesRegex(ValueError, "without an order"):
            self.parse("AGENT alpha SCV 0\nAGENT bravo SCV 1\nORDER alpha MOVE HOME\n")

    def test_unknown_zone_fails(self):
        with self.assertRaisesRegex(ValueError, "unsupported zone"):
            self.parse("AGENT alpha SCV 0\nORDER alpha MOVE MOON\n")

    def test_duplicate_unit_index_fails(self):
        with self.assertRaisesRegex(ValueError, "same unit index"):
            self.parse(
                "AGENT alpha SCV 0\nAGENT bravo SCV 0\n"
                "ORDER alpha MOVE HOME\nORDER bravo MOVE MIDFIELD\n"
            )

    def test_duplicate_agent_name_fails(self):
        with self.assertRaisesRegex(ValueError, "duplicate agent"):
            self.parse("AGENT alpha SCV 0\nAGENT alpha SCV 1\nORDER alpha MOVE HOME\n")

    def test_duplicate_order_fails(self):
        with self.assertRaisesRegex(ValueError, "more than one order"):
            self.parse(
                "AGENT alpha SCV 0\n"
                "ORDER alpha MOVE HOME\n"
                "ORDER alpha ATTACK ENEMY_BASE\n"
            )

    def test_negative_index_fails(self):
        with self.assertRaisesRegex(ValueError, "zero or greater"):
            self.parse("AGENT alpha SCV -1\nORDER alpha MOVE HOME\n")


if __name__ == "__main__":
    unittest.main()
