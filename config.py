"""
NeuroRun - central configuration.

Focus-driven EEG runner game for the Muse S Athena using BrainFlow + PyGame.
All tunable parameters live here.
"""

# =====================================================================
# MUSE S ATHENA CONNECTION (BrainFlow, native BLE - no dongle)
# =====================================================================
# MAC address of the device. Leave empty ("") to let BrainFlow scan and
# auto-connect to the first Muse it finds. Providing it speeds up connection.
MUSE_MAC_ADDRESS = ""

# Optional device name (e.g. "MuseS-FB2C"). Used only if MAC is empty.
MUSE_SERIAL_NUMBER = ""

# Muse streaming preset (passed to BrainFlow as other_info).
#   p21 -> 4 EEG channels + IMU, NO optics  (best battery life, EEG-only)
#   p61 -> 4 EEG channels + IMU + optics
#   p1041 -> default (8 EEG + optics), highest battery drain
# We use p21: EEG-only, maximises battery life.
MUSE_PRESET = "p21"

# Send BrainFlow "L1" low-latency command after starting the stream.
MUSE_LOW_LATENCY = True

# Connection timeout (seconds) before giving up.
CONNECT_TIMEOUT = 15.0

# =====================================================================
# EEG SIGNAL PARAMETERS
# =====================================================================
SAMPLE_RATE = 256  # Hz (Muse S Athena EEG default preset)

# EEG channel labels (BrainFlow DEFAULT_PRESET order for the Athena board).
EEG_CHANNEL_NAMES = ["TP9", "AF7", "AF8", "TP10"]

# Analysis window length in seconds. 2 s gives ~0.5 Hz FFT resolution,
# enough to separate theta/alpha/beta cleanly (the old 0.25 s window could not).
WINDOW_SECONDS = 2.0

# How often the focus index is recomputed (seconds).
UPDATE_INTERVAL = 0.1  # 10 Hz

# Band-pass filter range (Hz) applied before feature extraction.
BANDPASS_LOW = 1.0
BANDPASS_HIGH = 45.0

# Power-line notch frequency. 50 Hz in EU/most of the world, 60 Hz in US/JP.
POWER_LINE_FREQ = 50.0

# =====================================================================
# IMU (head-tilt steering, used by the telekinesis option)
# =====================================================================
# Left/right tilt is derived from the accelerometer. Because the exact axis
# orientation depends on how the band sits, these are tunable without code
# changes: pick the axis that responds to sideways head tilt and adjust the
# gain / invert until the orb moves the intended way.
IMU_TILT_AXIS = 1        # accelerometer channel index for left/right tilt
IMU_TILT_GAIN = 2.5      # scales the normalised accel component to [-1, 1]
IMU_TILT_INVERT = False  # set True to flip the left/right direction
IMU_WINDOW_SECONDS = 0.5  # accel averaging window (smooths jitter)

# =====================================================================
# FOCUS ENGINE
# =====================================================================
# Method used to derive the focus index (0..1):
#   "mlmodel" -> BrainFlow pretrained Mindfulness metric (recommended)
#   "ratio"   -> classic Beta / (Alpha + Theta) band ratio
FOCUS_METHOD = "mlmodel"

# Exponential moving average smoothing factor (0..1).
# Lower = smoother/slower, higher = snappier/noisier.
FOCUS_EMA_ALPHA = 0.2

# =====================================================================
# CALIBRATION (two-stage: REST then FOCUS)
# =====================================================================
CALIBRATION_REST_SECONDS = 20.0   # eyes closed / relaxed
CALIBRATION_FOCUS_SECONDS = 20.0  # active concentration (e.g. mental math)

# Percentiles used to map the raw metric onto the personalised 0..1 range.
# The rest stage defines the low anchor, the focus stage the high anchor.
CALIBRATION_LOW_PERCENTILE = 20.0
CALIBRATION_HIGH_PERCENTILE = 80.0

# Minimum signal quality (0..100) required per channel to trust calibration.
MIN_CALIBRATION_QUALITY = 50

# =====================================================================
# GAME
# =====================================================================
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
TARGET_FPS = 60
FULLSCREEN = False

# Race length in "metres" (arbitrary distance units) to reach the finish.
RACE_DISTANCE = 1000.0

# Player speed mapping: focus index 0..1 -> speed in metres/second.
PLAYER_SPEED_MIN = 0.0    # focus 0 -> standing still
PLAYER_SPEED_MAX = 60.0   # focus 1 -> full sprint

# Sustained-focus boost: if focus stays above threshold for BOOST_TIME
# seconds, apply a speed multiplier (rewards a stable flow state).
BOOST_FOCUS_THRESHOLD = 0.75
BOOST_TIME = 3.0
BOOST_MULTIPLIER = 1.5

# --- Adaptive "rubber-band" opponent ---
# Base opponent speed (m/s) and how strongly it adapts to the player's lead.
OPPONENT_BASE_SPEED = 30.0
OPPONENT_ADAPT_STRENGTH = 0.6   # 0 = ignores player, 1 = strongly rubber-bands
OPPONENT_SPEED_MIN = 12.0
OPPONENT_SPEED_MAX = 55.0

# =====================================================================
# TELEKINESIS GAME
# =====================================================================
# The per-round mechanics (hold time, ring size, IMU steering, moving target)
# are defined by the difficulty levels in ``src/games/telekinesis.py`` (the
# ``_LEVELS`` table). The values below are the shared, level-independent knobs.
#
# Ground line and how high the orb can rise, as fractions of window height.
TK_GROUND_FRAC = 0.86          # ground line (orb rests here at focus 0)
TK_LIFT_RANGE_FRAC = 0.66      # max rise above the ground (focus 1)

# Ring vertical placement is randomised per round as a required focus level
# (fraction of the personalised 0..1 range) so every attempt is different but
# always reachable.
TK_TARGET_FOCUS_MIN = 0.55
TK_TARGET_FOCUS_MAX = 0.85

# How quickly the orb follows the focus-driven target height (per second).
TK_RESPONSE = 2.5

# The hold timer decays at TK_HOLD_DECAY x realtime while the orb is outside
# the ring (the required hold duration itself is per-level).
TK_HOLD_DECAY = 0.5

# Round time limit in seconds (0 disables it -> the round never fails on time).
TK_TIME_LIMIT = 60.0

# Orb horizontal speed (px/s) at full head tilt (IMU-steering levels).
TK_TILT_SPEED = 340.0

COLOR_TK_ORB = (150, 120, 255)
COLOR_TK_AURA = (120, 90, 220)
COLOR_TK_TARGET = (120, 220, 160)

# =====================================================================
# COLORS (R, G, B) - minimalist palette
# =====================================================================
COLOR_BG_TOP = (18, 22, 40)
COLOR_BG_BOTTOM = (40, 48, 78)
COLOR_GROUND = (30, 34, 52)
COLOR_PLAYER = (80, 220, 160)
COLOR_OPPONENT = (235, 110, 110)
COLOR_HUD_TEXT = (235, 238, 245)
COLOR_FOCUS_BAR = (90, 200, 255)
COLOR_QUALITY_GOOD = (90, 220, 120)
COLOR_QUALITY_BAD = (230, 90, 90)

# =====================================================================
# DEBUG
# =====================================================================
DEBUG = True
