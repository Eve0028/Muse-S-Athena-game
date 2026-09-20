"""
NeuroLab - entry point.

1. Connect to the Muse S Athena (BrainFlow, native BLE).
2. Launch the PyGame window, which runs the in-window two-stage calibration
   (rest + focus), then a game-selection menu hosting the focus-driven games
   (race, telekinesis, ...).

Flags:
    --sim       Run without a headband; focus is simulated (test graphics).
    --no-calib  Skip calibration (use the raw 0..1 metric directly).
"""

from __future__ import annotations

import sys
import time

import config
from src.app import NeuroApp


def _run_with_muse(skip_calibration: bool) -> int:
    """
    Connect to the Muse and run the game (calibration happens in-window).

    :param skip_calibration: If True, skip the in-window calibration.
    :return: Process exit code.
    """
    # pylint: disable=import-outside-toplevel
    from src.muse import MuseStream
    from src.features import FocusEngine
    from src.focus_controller import FocusController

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
    controller = FocusController(stream, engine)

    try:
        NeuroApp(
            controller, skip_calibration=skip_calibration, persistence=True
        ).run()
    finally:
        controller.close()
        print("Disconnected.")
    return 0


def _run_sim() -> int:
    """
    Run the game with a simulated focus signal (no headband required).

    :return: Process exit code.
    """
    # pylint: disable=import-outside-toplevel
    from src.focus_controller import SimFocusController

    print("[SIM] Running with simulated focus (no EEG).")
    NeuroApp(
        SimFocusController(), skip_calibration=True, persistence=False
    ).run()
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
