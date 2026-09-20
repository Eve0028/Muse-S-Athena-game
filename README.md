# NeuroRun

**A focus-driven EEG runner game for the Muse S Athena.**

Concentrate to make your runner sprint down the track and beat an adaptive
computer opponent in a real-time race. Built with **BrainFlow** (native BLE, no
dongle) for EEG acquisition and **PyGame** for a lightweight 2D game.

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
                   Game loop (src/game.py, 60 FPS)
                     • focus  → player runner speed
                     • adaptive rubber-band CPU opponent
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

### In-game controls

| Key     | Action                    |
|---------|---------------------------|
| `SPACE` | Start the race            |
| `R`     | Race again (after finish) |
| `ESC`   | Quit                      |

---

## Project structure

```
config.py                 Central configuration (connection, EEG, game, colors)
main.py                   Entry point: connect → calibrate → EEG thread → game
src/
  muse.py                 BrainFlow acquisition + signal-quality estimate
  features.py             Focus engine (Mindfulness ML metric / band ratio)
  calibration.py          Two-stage personalised calibration
  game.py                 PyGame race (player + adaptive opponent)
tools/
  test_connection.py      Step 1: connection & raw EEG check
  test_features.py        Step 2: live focus index
ideas/                    Background research notes
```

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
