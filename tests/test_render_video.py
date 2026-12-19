import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from demo import render_video


class VideoRendererTests(unittest.TestCase):
    def test_synthetic_telemetry_renders_mp4_and_final_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            telemetry = root / "telemetry.jsonl"
            scene = root / "scene.json"
            output = root / "demo.mp4"
            final_image = root / "final.png"

            rows = [
                {
                    "tick": 0,
                    "game_time": "0:00",
                    "agents": [
                        {"agent": "alpha", "tag": 1, "alive": True, "x": 10, "y": 10, "health": 45},
                        {"agent": "bravo", "tag": 2, "alive": True, "x": 12, "y": 12, "health": 45},
                    ],
                },
                {
                    "tick": 1,
                    "game_time": "0:01",
                    "agents": [
                        {"agent": "alpha", "tag": 1, "alive": True, "x": 11, "y": 11, "health": 40},
                        {"agent": "bravo", "tag": 2, "alive": False, "x": None, "y": None, "health": 0},
                    ],
                },
            ]
            scene_data = {
                "map": "PylonAIE_v4",
                "agents": [{"name": "alpha"}, {"name": "bravo"}],
                "orders": [
                    {"agent": "alpha", "action": "MOVE", "zone": "MIDFIELD", "unit_tag": 1,
                     "target": {"x": 20, "y": 20}},
                    {"agent": "bravo", "action": "ATTACK", "zone": "ENEMY_APPROACH", "unit_tag": 2,
                     "target": {"x": 30, "y": 30}},
                ],
                "zones": {
                    "HOME": {"x": 10, "y": 10},
                    "MIDFIELD": {"x": 20, "y": 20},
                    "ENEMY_APPROACH": {"x": 30, "y": 30},
                    "ENEMY_BASE": {"x": 40, "y": 40},
                },
            }
            telemetry.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
            )
            scene.write_text(json.dumps(scene_data), encoding="utf-8")

            with (
                patch.object(render_video, "TELEMETRY", telemetry),
                patch.object(render_video, "SCENE", scene),
                patch.object(render_video, "OUTPUT", output),
                patch.object(render_video, "FINAL_IMAGE", final_image),
            ):
                render_video.render()

            self.assertGreater(output.stat().st_size, 0)
            self.assertGreater(final_image.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
