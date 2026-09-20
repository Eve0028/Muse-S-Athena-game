"""
NeuroRun - entry point.

Wires the EEG pipeline to the game:

1. Connect to the Muse S Athena (BrainFlow, native BLE).
2. Run the two-stage personalised calibration (rest + focus).
3. Stream EEG in a background thread, updating a shared focus index.
4. Launch the PyGame race, which reads the focus index every frame.

Flags:
    --sim       Run without a headband; focus is simulated (test graphics).
    --no-calib  Skip calibration (uses the raw 0..1 metric directly).
"""

from __future__ import annotations

import math
import sys
import threading
import time

import config
from src.game import NeuroRunGame


class SharedFocus:
    """
    Thread-safe-enough holder for the latest focus index and signal quality.

    Reads/writes of individual floats/ints are atomic under CPython, so a lock
    is unnecessary for these scalar values.
    """

    def __init__(self) -> None:
        self.focus: float = 0.0
        self.quality: int = 0
        self.running: bool = True


def _run_with_muse(skip_calibration: bool) -> int:
    """
    Connect to the Muse, calibrate, stream EEG and run the game.

    :param skip_calibration: If True, skip the two-stage calibration.
    :return: Process exit code.
    """
    # Imported lazily so --sim works without a BrainFlow-capable environment.
    # pylint: disable=import-outside-toplevel
    from src.muse import MuseStream
    from src.features import FocusEngine
    from src.calibration import Calibrator

    stream = MuseStream(
        mac_address=config.MUSE_MAC_ADDRESS,
        serial_number=config.MUSE_SERIAL_NUMBER,
        preset=config.MUSE_PRESET,
        low_latency=config.MUSE_LOW_LATENCY,
    )

    print("Connecting to Muse S Athena...")
    if not stream.connect(enable_logger=config.DEBUG):
        print("[FAILED] Could not connect. Run tools/test_connection.py to debug.")
        return 1
    print("[OK] Connected. Warming up...")
    time.sleep(2.0)

    engine = FocusEngine(
        method=config.FOCUS_METHOD,
        sample_rate=stream.sample_rate,
        n_channels=len(stream.eeg_channels),
        ema_alpha=config.FOCUS_EMA_ALPHA,
    )

    if not skip_calibration:
        Calibrator(stream, engine).run()

    shared = SharedFocus()

    def eeg_loop() -> None:
        """Background loop: pull EEG windows and update the shared focus."""
        while shared.running:
            window = stream.get_eeg_window(config.WINDOW_SECONDS)
            good = stream.get_good_channels(window, config.MIN_CALIBRATION_QUALITY)
            engine.update(window, good)
            shared.focus = engine.focus
            shared.quality = stream.get_overall_quality(window)
            time.sleep(config.UPDATE_INTERVAL)

    thread = threading.Thread(target=eeg_loop, daemon=True)
    thread.start()

    try:
        game = NeuroRunGame(lambda: shared.focus, lambda: shared.quality)
        game.run()
    finally:
        shared.running = False
        thread.join(timeout=1.0)
        engine.release()
        stream.disconnect()
        print("Disconnected.")
    return 0


def _run_sim() -> int:
    """
    Run the game with a simulated focus signal (no headband required).

    :return: Process exit code.
    """
    print("[SIM] Running with simulated focus (no EEG).")
    start = time.time()

    def sim_focus() -> float:
        """Smooth oscillating focus in [0, 1] for visual testing."""
        t = time.time() - start
        return 0.5 + 0.45 * math.sin(t * 0.6)

    game = NeuroRunGame(sim_focus, lambda: 100)
    game.run()
    return 0


def main() -> int:
    """
    Parse flags and launch the appropriate mode.

    :return: Process exit code.
    """
    if "--sim" in sys.argv:
        return _run_sim()
    return _run_with_muse(skip_calibration="--no-calib" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
