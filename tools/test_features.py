"""
Step 2 test: live focus index and band powers.

Connects to the Muse, optionally runs the two-stage calibration, then prints the
smoothed focus index and band powers in real time. Useful for verifying that
concentration vs. rest actually moves the number before wiring up the game::

    .venv\\Scripts\\python.exe tools/test_features.py            # with calibration
    .venv\\Scripts\\python.exe tools/test_features.py --no-calib  # skip calibration
"""

from __future__ import annotations

import os
import sys
import time

# Allow running as a plain script from the project root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from src.muse import MuseStream  # noqa: E402
from src.features import FocusEngine  # noqa: E402
from src.calibration import Calibrator  # noqa: E402


def main() -> int:
    """
    Connect, (optionally) calibrate, then stream the live focus index.

    :return: Process exit code (0 = success).
    """
    do_calib = "--no-calib" not in sys.argv

    print("=" * 56)
    print("  NeuroRun - Step 2: live focus index")
    print("=" * 56)

    stream = MuseStream(
        mac_address=config.MUSE_MAC_ADDRESS,
        serial_number=config.MUSE_SERIAL_NUMBER,
        preset=config.MUSE_PRESET,
        low_latency=config.MUSE_LOW_LATENCY,
    )
    if not stream.connect(enable_logger=config.DEBUG):
        print("[FAILED] Could not connect (see tools/test_connection.py).")
        return 1

    engine = FocusEngine(
        method=config.FOCUS_METHOD,
        sample_rate=stream.sample_rate,
        n_channels=len(stream.eeg_channels),
        ema_alpha=config.FOCUS_EMA_ALPHA,
    )

    print("[OK] Connected. Warming up...")
    time.sleep(2.0)

    try:
        if do_calib:
            Calibrator(stream, engine).run()

        print("\nStreaming focus index (Ctrl+C to stop)...")
        print(f"Method: {config.FOCUS_METHOD} | "
              f"calibrated: {engine.is_calibrated}\n")
        while True:
            window = stream.get_eeg_window(config.WINDOW_SECONDS)
            good = stream.get_good_channels(window, config.MIN_CALIBRATION_QUALITY)
            focus = engine.update(window, good)
            bands = engine.last_band_powers
            quality = stream.get_overall_quality(window)
            bar_len = int((focus or 0.0) * 30)
            focus_bar = "#" * bar_len + "-" * (30 - bar_len)
            band_str = " ".join(
                f"{k[0]}:{v:4.2f}" for k, v in bands.items()
            ) if bands else ""
            print(f"\rfocus [{focus_bar}] {focus or 0.0:4.2f} | q={quality:3d}% | "
                  f"{band_str}", end="")
            time.sleep(config.UPDATE_INTERVAL)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    finally:
        engine.release()
        stream.disconnect()
        print("Disconnected.")


if __name__ == "__main__":
    sys.exit(main())
