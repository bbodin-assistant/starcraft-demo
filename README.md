# StarCraft II: Order-to-Multi-Agent Demo

A reproducible demonstration of text orders being parsed, assigned to named agents, executed by real StarCraft II units, and recorded by GitHub Actions.

The demo uses the real StarCraft II Linux client through [NachOS](https://github.com/maxnus/NachOS). It is not a game-engine mock.

## Scenario

The match runs on **PylonAIE_v4**. Three named agents are bound deterministically to three Terran SCVs by unit tag:

```text
AGENT alpha   SCV 0
AGENT bravo   SCV 1
AGENT charlie SCV 2

ORDER alpha   MOVE   MIDFIELD
ORDER bravo   MOVE   ENEMY_APPROACH
ORDER charlie ATTACK ENEMY_APPROACH
```

The parser validates the order file before the match. During the match, NachOS sends the MOVE or ATTACK command to each selected SCV. The bot records each unit's actual in-game position and health.

Zones are resolved from the actual map start locations:
- `HOME`: our starting location.
- `MIDFIELD`: halfway from our start toward the opponent.
- `ENEMY_APPROACH`: 65% of the distance from our start toward the opponent, on the approach route before the enemy resource line.
- `ENEMY_BASE`: the opponent's start location.

## Run locally

You need Python 3.12+, FFmpeg, OSMesa, the StarCraft II Linux client, and the PylonAIE_v4 map.

```bash
python -m pip install -r requirements.txt
sudo apt-get install ffmpeg libosmesa6 libosmesa6-dev
LIBGL_ALWAYS_SOFTWARE=1 python -m demo.capture_gameplay
python -m demo.render_video
```

The capture command runs the real match, saves the native replay, and encodes the game's rendered observations as `artifacts/starcraft-rendering.mp4`. The live camera follows charlie, the SCV assigned the `ATTACK` order, while the match records all three SCVs. The tactical renderer creates the separate `artifacts/order-demo.mp4` from the same match telemetry.

## Run on GitHub Actions

1. Open **Actions → StarCraft II order-to-agent demo → Run workflow**.
2. Set `accept_blizzard_ai_ml_license` to **true** only if you have read and agree to Blizzard's AI and Machine Learning License.
3. Run the workflow.
4. Download the `starcraft-order-demo` artifact from the completed run.

The workflow is manual-only. It does not execute game code from pull requests.

The workflow uses NachOS's pinned `setup-sc2` action. That action downloads Blizzard's Linux client and automatically enters the password that accepts Blizzard's AI and Machine Learning License. Dispatching with the input set to true is the explicit confirmation to perform that licensed download. The client itself is not copied into this repository or the artifact.

## Artifact contents

| File | Meaning |
|---|---|
| `starcraft-rendering.mp4` | Actual rendered map frames returned by the StarCraft II client through its SC2 observation API; encoded as video. |
| `order-demo.mp4` | Separate telemetry-based tactical view with order labels, zone targets, unit paths and movement consequences. |
| `demo.SC2Replay` | Native replay of the actual match; open it in a compatible desktop StarCraft II client. |
| `scene-final.png` | Final tactical frame. |
| `result.json` | Match result written by NachOS. |
| `scene.json` | Resolved map-zone coordinates and assigned unit tags. |
| `telemetry.jsonl` | Timestamped in-game unit positions and health. |
| `render-camera-track.jsonl` | Camera centers and the three SCV positions used to verify native camera-follow behavior. |

### Rendering detail

The StarCraft II Linux client runs without its normal desktop UI. The additional video is not a mock-up or a telemetry drawing: the workflow enables the native SC2 render interface, receives the game's rendered map images from the game client, and encodes those images into `starcraft-rendering.mp4`. The player client also sends a native raw camera-move action every 16 game loops to center the view on charlie's current position; it does not reopen a replay or attach a second observer. OSMesa supplies software rendering on the GitHub runner. The workflow checks the video for visible image content and fails rather than publishing an all-black capture.

## Order syntax

- `AGENT <name> <unit-type> <zero-based-index>`
- `ORDER <agent-name> <MOVE|ATTACK> <zone-name>`

Supported unit type in this scenario: `SCV`.

Supported zones: `HOME`, `MIDFIELD`, `ENEMY_APPROACH`, `ENEMY_BASE`.

Every declared agent must have exactly one order. Unknown agents, actions, zones, duplicate names and missing orders fail validation before the game starts.

## Architecture

```text
orders.txt
   |
   v
DSL parser and validation
   |
   v
Agent registry (stable SCV tag assignment)
   |
   v
NachOS -> StarCraft II game client
   |                         |
   |                         +--> SC2 rendered observations
   |                                  |
   |                                  v
   |                         starcraft-rendering.mp4
   |
   +--> .SC2Replay
   +--> telemetry.jsonl
   +--> result.json
             |
             v
      MP4 tactical renderer
             |
             v
      order-demo.mp4
             |
             v
      GitHub Actions artifact
```

## Licences and attribution

- This repository's original demonstration code is MIT-licensed (see [LICENSE](LICENSE)).
- StarCraft II is proprietary Blizzard software. The workflow obtains the client from Blizzard through NachOS's setup action; it does not redistribute the client.
- NachOS is an independent project. Its own code and action are maintained at [maxnus/NachOS](https://github.com/maxnus/NachOS).
- The workflow pins NachOS to a reviewed commit rather than following its moving default branch.
