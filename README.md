# StarCraft II: Order-to-Multi-Agent Demo

A reproducible demonstration of a text order being parsed, assigned to named agents, executed by real StarCraft II units, and recorded by GitHub Actions.

The demo uses the real StarCraft II Linux client through [NachOS](https://github.com/maxnus/NachOS). It is not a game-engine mock.

## What happens

The scenario runs on **PylonAIE_v4**. Three named agents are bound to three Terran SCVs (selected deterministically by unit tag). The order file assigns each agent an action and a named map zone:

```text
AGENT alpha   SCV 0
AGENT bravo   SCV 1
AGENT charlie SCV 2

ORDER alpha   MOVE   MIDFIELD
ORDER bravo   MOVE   ENEMY_APPROACH
ORDER charlie ATTACK ENEMY_APPROACH
```

The parser validates the syntax and assignments before the match. During the match, NachOS sends the corresponding MOVE or ATTACK command to each selected SCV. The bot records each unit's actual in-game position and health at regular intervals.

Zones are resolved from the actual map start locations:
- `HOME`: our starting location.
- `MIDFIELD`: halfway from our start toward the opponent.
- `ENEMY_APPROACH`: 80% of the distance from our start toward the opponent.
- `ENEMY_BASE`: the opponent's start location.

## Run it locally

You need Python 3.12+, the StarCraft II Linux client, and the PylonAIE_v4 map installed. NachOS documents the client installation and map requirements.

```bash
python -m pip install -r requirements.txt
python -m demo.run_game --Map PylonAIE_v4 --ComputerRace ZERG --ComputerDifficulty VERY_EASY --TimeLimit 90 --ResultFile artifacts/result.json --ReplayFile artifacts/demo.SC2Replay
python -m demo.render_video
```

The game script writes telemetry to `artifacts/telemetry.jsonl` and scene metadata to `artifacts/scene.json`.

## Run it on GitHub Actions

1. Open **Actions → StarCraft II order-to-agent demo → Run workflow**.
2. Set `accept_blizzard_ai_ml_license` to **true** only if you have read and agree to Blizzard's AI and Machine Learning License.
3. Run the workflow.
4. Download the `starcraft-order-demo` artifact from the completed run.

The workflow is manual-only. It does not execute game code from pull requests.

The workflow uses NachOS's `setup-sc2` action. That action downloads Blizzard's Linux client and automatically enters the password that accepts Blizzard's AI and Machine Learning License. **Dispatching with the input set to true is the explicit confirmation to perform that licensed download.** The game client itself is not copied into this repository or the artifact.

## What the recording contains

The artifact contains:

| File | Meaning |
|---|---|
| `starcraft-rendering.mp4` | Screen recording of the actual StarCraft II client display during the live match, captured from the X11 display in the GitHub Actions runner |\n| `order-demo.mp4` | Separate animated top-down tactical view built from actual StarCraft II unit telemetry, with order labels, zone targets, unit paths and movement consequences |
| `demo.SC2Replay` | Native StarCraft II replay of the actual match; open it in a compatible desktop StarCraft II client |
| `scene-final.png` | Final tactical frame |
| `result.json` | Match result written by NachOS |
| `scene.json` | Resolved map-zone coordinates and assigned unit tags |
| `telemetry.jsonl` | Timestamped in-game unit positions and health |

### Important recording detail

The StarCraft II Linux client used on the GitHub runner is headless and does not render the normal game window. Consequently, the MP4 is a **telemetry-rendered tactical recording of the real match**, not a capture of the game's native graphics. The native `.SC2Replay` is included for full graphical playback in a desktop client.

## Order syntax

- `AGENT <name> <unit-type> <zero-based-index>`
- `ORDER <agent-name> <MOVE|ATTACK> <zone-name>`

Supported unit type in this first scenario: `SCV`.

Supported zones: `HOME`, `MIDFIELD`, `ENEMY_APPROACH`, `ENEMY_BASE`.

Every declared agent must have exactly one order. Unknown agents, actions, zones, duplicate names and missing orders fail validation before the game starts.

## Architecture

```text
orders.txt
   │
   ▼
DSL parser and validation
   │
   ▼
Agent registry (stable SCV tag assignment)
   │
   ▼
NachOS → StarCraft II game client
   │
   ├── .SC2Replay (native replay)
   ├── telemetry.jsonl (real unit positions / health)
   └── result.json (match outcome)
             │
             ▼
      MP4 tactical renderer
             │
             ▼
      GitHub Actions artifact
```

## Licences and attribution

- This repository's original demonstration code is MIT-licensed (see [LICENSE](LICENSE)).
- StarCraft II is proprietary Blizzard software. The workflow obtains the client from Blizzard through NachOS's setup action; it does not redistribute the client.
- NachOS is an independent project. Its own code and action are maintained at [maxnus/NachOS](https://github.com/maxnus/NachOS).
- The workflow pins NachOS to a reviewed commit rather than following its moving default branch.
