"""Render actual StarCraft II telemetry as an annotated top-down MP4."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.animation import FFMpegWriter

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
TELEMETRY = ARTIFACTS / "telemetry.jsonl"
SCENE = ARTIFACTS / "scene.json"
OUTPUT = ARTIFACTS / "order-demo.mp4"
FINAL_IMAGE = ARTIFACTS / "scene-final.png"


def load_data() -> tuple[list[dict], dict]:
    if not TELEMETRY.exists() or not SCENE.exists():
        raise FileNotFoundError("Missing game telemetry or scene metadata; run the StarCraft match first.")
    rows = [json.loads(line) for line in TELEMETRY.read_text(encoding="utf-8").splitlines() if line.strip()]
    scene = json.loads(SCENE.read_text(encoding="utf-8"))
    if not rows:
        raise RuntimeError("The StarCraft match produced no telemetry samples.")
    return rows, scene


def render() -> None:
    rows, scene = load_data()
    orders = scene["orders"]
    agents = [item["name"] for item in scene["agents"]]
    colors = {name: plt.get_cmap("tab10")(index) for index, name in enumerate(agents)}

    xs = [sample["x"] for row in rows for sample in row["agents"] if sample["x"] is not None]
    ys = [sample["y"] for row in rows for sample in row["agents"] if sample["y"] is not None]
    xs += [zone["x"] for zone in scene["zones"].values()]
    ys += [zone["y"] for zone in scene["zones"].values()]
    if not xs or not ys:
        raise RuntimeError("No map coordinates were recorded.")

    margin = 8.0
    xlim = (min(xs) - margin, max(xs) + margin)
    ylim = (min(ys) - margin, max(ys) + margin)

    stride = max(1, len(rows) // 180)
    frame_rows = rows[::stride]
    if frame_rows[-1] is not rows[-1]:
        frame_rows.append(rows[-1])

    fig = plt.figure(figsize=(14, 8), facecolor="#101722")
    map_ax = fig.add_axes([0.05, 0.10, 0.62, 0.82], facecolor="#182535")
    info_ax = fig.add_axes([0.70, 0.10, 0.27, 0.82], facecolor="#101722")
    info_ax.axis("off")

    def draw(frame_index: int) -> None:
        row = frame_rows[frame_index]
        map_ax.clear()
        map_ax.set_facecolor("#182535")
        map_ax.set_xlim(*xlim)
        map_ax.set_ylim(*ylim)
        map_ax.set_aspect("equal", adjustable="box")
        map_ax.set_xlabel("StarCraft II world X", color="white")
        map_ax.set_ylabel("StarCraft II world Y", color="white")
        map_ax.tick_params(colors="#b9c5d3")
        map_ax.grid(alpha=0.15, color="white")
        map_ax.set_title(
            f"STARCRAFT II  |  {scene['map']}  |  GAME TIME {row['game_time']}",
            color="white",
            fontsize=13,
            pad=12,
        )

        for zone_name, point in scene["zones"].items():
            map_ax.scatter(point["x"], point["y"], marker="x", s=65, color="#e5b85c", linewidths=2)
            map_ax.annotate(zone_name, (point["x"], point["y"]), xytext=(5, 6), textcoords="offset points",
                            color="#f4d28a", fontsize=8)

        for name in agents:
            history_x, history_y = [], []
            for past in frame_rows[: frame_index + 1]:
                sample = next((item for item in past["agents"] if item["agent"] == name), None)
                if sample and sample["x"] is not None:
                    history_x.append(sample["x"])
                    history_y.append(sample["y"])
            if history_x:
                map_ax.plot(history_x, history_y, color=colors[name], linewidth=2, alpha=0.8)
                map_ax.scatter(history_x[-1], history_y[-1], color=[colors[name]], s=95, edgecolors="white",
                               linewidths=0.8, zorder=5)
                map_ax.annotate(name, (history_x[-1], history_y[-1]), xytext=(7, 7), textcoords="offset points",
                                color="white", fontsize=9, weight="bold")

        info_ax.clear()
        info_ax.axis("off")
        info_ax.text(0, 0.98, "COMMANDS & CONSEQUENCES", color="white", fontsize=12, weight="bold", va="top")
        info_ax.text(0, 0.90, f"Sample {row['tick']}  |  {row['game_time']}", color="#aebdce", fontsize=9, va="top")

        y = 0.80
        for order in orders:
            sample = next((item for item in row["agents"] if item["agent"] == order["agent"]), None)
            state = "UNIT LOST" if not sample or not sample["alive"] else "POSITION TRACKED"
            info_ax.text(0, y, f"{order['agent'].upper()}  ·  {order['action']}", color=colors[order["agent"]],
                         fontsize=10, weight="bold", va="top")
            info_ax.text(0, y - 0.055, f"ZONE: {order['zone']}  |  SCV tag: {order['unit_tag']}",
                         color="white", fontsize=8.5, va="top")
            info_ax.text(0, y - 0.105, state, color="#aebdce", fontsize=8, va="top")
            if sample and sample["alive"] and sample["x"] is not None:
                dx = sample["x"] - order["target"]["x"]
                dy = sample["y"] - order["target"]["y"]
                distance = (dx * dx + dy * dy) ** 0.5
                info_ax.text(0, y - 0.15, f"Current distance to target: {distance:.1f}",
                             color="#dce6ef", fontsize=8, va="top")
            y -= 0.22

        info_ax.text(0, 0.06, "Positions and paths are sampled from the live game API.\nNative replay is included separately.",
                     color="#8798aa", fontsize=8, va="bottom")

    writer = FFMpegWriter(fps=12, bitrate=1800, metadata={"title": "StarCraft II order-to-agent demo"})
    writer.setup(fig, str(OUTPUT), dpi=120)
    for index in range(len(frame_rows)):
        draw(index)
        if index == len(frame_rows) - 1:
            fig.savefig(FINAL_IMAGE, dpi=140, facecolor=fig.get_facecolor())
        writer.grab_frame()
    writer.finish()
    plt.close(fig)
    print(f"Rendered {len(frame_rows)} frames to {OUTPUT}")


if __name__ == "__main__":
    render()
