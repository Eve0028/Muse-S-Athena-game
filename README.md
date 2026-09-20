# NeuroLab

**Focus-driven EEG mini-games for the Muse S Athena.**

A small suite of biofeedback games sharing one calibration and a game-selection
menu. Built with **BrainFlow** (native BLE, no dongle) for EEG acquisition and
**PyGame** for lightweight 2D games. Games so far:

- **NeuroRun (Race)** — concentrate to sprint down the track and beat an adaptive
  computer opponent in a real-time race (sustained focus triggers a speed boost).
- **Telekinesis** — levitate an orb purely with your focus and hold it inside a
  target ring long enough to stabilise it (a "direct prefrontal navigation" mode).

---

## How it works

```
Muse S Athena  ──BLE──►  BrainFlow acquisition (src/muse.py)
                              │  EEG window (TP9, AF7, AF8, TP10 @ 256 Hz)
                              ▼
                   Focus engine (src/features.py)
                     • band-pass 1–45 Hz + 50 Hz notch (BrainFlow)
                     • BrainFlow "Mindfulness" ML metric  → focus 0..1
                     • personalised calibration + EMA smoothing
                              │
                              ▼
                   App shell (src/app.py, 60 FPS)
                     • nickname + two-stage calibration
                     • game-selection menu → selected game
                              │
                              ▼
                   Games (src/games/*, driven via BaseGame)
                     • race:        focus → runner speed vs adaptive CPU
                     • telekinesis: focus → orb height, hold in target ring
```

- **Focus index (0..1):** by default from BrainFlow's pretrained *Mindfulness*
  metric. A classic `Beta / (Alpha + Theta)` band ratio is also available
  (`FOCUS_METHOD` in `config.py`).
- **Two-stage calibration:** you spend ~20 s at rest and ~20 s concentrating.
  Your personal range is mapped to 0..1 so rest reads low and focus reads high.
- **Adaptive opponent:** the CPU speeds up when you pull ahead and eases off when
  you fall behind, keeping every race close.
- **Sustained-focus boost:** hold focus above the threshold for a few seconds to
  trigger a speed multiplier.

---

## Setup

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt
```

Set your device MAC address in `config.py` (`MUSE_MAC_ADDRESS`), or leave it
empty (`""`) to let BrainFlow scan for the first Muse it finds.

---

## Usage

Test in this order (each step is independently runnable):

```powershell
# Step 1 — verify the headband connects and electrodes make contact
python tools/test_connection.py

# Step 2 — calibrate and watch the live focus index in the console
python tools/test_features.py

# Step 3 — play the full game
python main.py
```

Extra flags for `main.py`:

| Flag         | Effect                                             |
|--------------|----------------------------------------------------|
| `--sim`      | Run without a headband (simulated focus) to test graphics. |
| `--no-calib` | Skip calibration and use the raw 0..1 metric.      |

### Profiles & calibration

On startup (with a headband) you either pick a **saved profile** — which reuses
its stored calibration and jumps straight to the menu — or create a new one:

- Typing a **new name** runs the two-stage calibration and saves the profile.
- Typing an **existing name** is detected: press `L` to load that profile's
  calibration, or `O` to recalibrate (overwrite).
- Nicknames are validated as a sanity check (1–16 characters; letters, digits,
  spaces, `_` or `-` only) and all stored values are guarded against CSV/formula
  injection.

Only profiles calibrated with the current `FOCUS_METHOD` are offered, since the
raw metric scale differs between methods.

### Controls

| Key          | Action                                                    |
|--------------|-----------------------------------------------------------|
| `UP` / `DOWN`| Navigate profiles / menu / options                        |
| `ENTER`      | Confirm (select profile, start game, confirm options)     |
| `SPACE`      | Toggle an option · begin a round (in-game ready screen)   |
| `L` / `O`    | On an existing name: load calibration / overwrite         |
| `R`          | Play again (after a round finishes)                       |
| `ESC`        | Back one step · quit from the top screen                  |

### Game options

Some games show a pre-launch **options screen** (`LEFT`/`RIGHT` to change a
value, `ENTER` to start). Telekinesis offers a **Difficulty** level that
progressively layers mechanics on top of the up/down focus control:

| Level        | Adds                                                   |
|--------------|--------------------------------------------------------|
| 1 - Novice   | Up/down only, big ring, short hold                     |
| 2 - Steady   | Longer hold, smaller ring                              |
| 3 - Steer    | + IMU head-tilt steering (aim left/right)              |
| 4 - Drift    | + moving ring (vertical, no IMU needed)                |
| 5 - Master   | IMU + moving ring together (bigger ring, gentler drift)|

Higher levels ask for a longer hold but compensate with a larger ring and
gentler motion so the full combination stays fair. The ring is randomised every
round, so each attempt differs. Clear a level and press `ENTER` to progress
straight into the next one (or `R` to retry). Levels live in the `_LEVELS` table
in `src/games/telekinesis.py`; shared knobs are the `TK_*`/`IMU_*` settings in
`config.py`.

---

## Project structure

```
config.py                 Central configuration (connection, EEG, games, colors)
main.py                   Entry point: connect → app shell (calibrate → menu → game)
src/
  muse.py                 BrainFlow acquisition + signal-quality estimate
  features.py             Focus engine (Mindfulness ML metric / band ratio)
  focus_controller.py     Bridges the Muse stream and focus engine for the loop
  calibration.py          Two-stage personalised calibration
  app.py                  App shell: window, nickname, calibration, game menu
  hud.py                  Shared render context + HUD drawing helpers
  storage.py              Persistence (calibration JSON, per-game result CSVs)
  games/
    base.py               BaseGame interface driven by the app shell
    race.py               Focus race (player + adaptive opponent)
    telekinesis.py        Focus levitation (hold the orb in the target ring)
tools/
  test_connection.py      Step 1: connection & raw EEG check
  test_features.py        Step 2: live focus index
  calibrate_ui.py         Metric-separation diagnostic (Mindfulness vs ratio)
ideas/                    Background research notes
```

### Adding a game

Subclass `BaseGame` in `src/games/`, implement `reset` / `handle_event` /
`update` / `draw`, then append the class to `GAMES` in `src/games/__init__.py`.
It automatically appears in the menu and reuses the shared calibration.

---

## Configuration highlights (`config.py`)

- `MUSE_PRESET = "p21"` — EEG-only + IMU, no optics (best battery life).
- `WINDOW_SECONDS = 2.0` — analysis window (≈0.5 Hz FFT resolution).
- `FOCUS_METHOD` — `"mlmodel"` (default) or `"ratio"`.
- `PLAYER_SPEED_MAX`, `OPPONENT_*`, `BOOST_*` — race tuning.
- `POWER_LINE_FREQ = 50` — set to `60` in the US/Japan.

---

## Credits

- [BrainFlow](https://brainflow.org/) — EEG acquisition & signal processing
- [PyGame Community Edition](https://pyga.me/) — game engine
- Muse S Athena by [InteraXon](https://choosemuse.com/)
