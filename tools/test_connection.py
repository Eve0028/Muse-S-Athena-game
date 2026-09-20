"""
Step 1 test: verify Muse S Athena connection and raw EEG acquisition.

Run with the headband powered on and Bluetooth enabled::

    .venv\\Scripts\\python.exe tools/test_connection.py

Prints per-channel amplitude and a rough signal-quality score for a few
seconds so we can confirm the electrodes are making contact.
"""

from __future__ import annotations

import os
import sys
import time

import numpy as np

# Allow running as a plain script from the project root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from src.muse import MuseStream  # noqa: E402


def main() -> int:
    """
    Connect to the Muse, stream briefly and report signal statistics.

    :return: Process exit code (0 = success).
    """
    print("=" * 56)
    print("  NeuroRun - Step 1: Muse S Athena connection test")
    print("=" * 56)

    stream = MuseStream(
        mac_address=config.MUSE_MAC_ADDRESS,
        serial_number=config.MUSE_SERIAL_NUMBER,
        preset=config.MUSE_PRESET,
        low_latency=config.MUSE_LOW_LATENCY,
    )

    print(f"Board sampling rate : {stream.sample_rate} Hz")
    print(f"EEG channel indices : {stream.eeg_channels}")
    print(f"EEG channel names   : {config.EEG_CHANNEL_NAMES}")
    print(f"Preset              : {config.MUSE_PRESET}")
    target = config.MUSE_MAC_ADDRESS or config.MUSE_SERIAL_NUMBER or "(auto-scan)"
    print(f"Connecting to       : {target}")
    print("\nConnecting (this can take a few seconds)...")

    if not stream.connect(enable_logger=config.DEBUG):
        print("\n[FAILED] Could not connect. Checklist:")
        print("  1. Muse S is on (LED lit) and charged.")
        print("  2. Bluetooth is enabled on this PC.")
        print("  3. Muse is not connected to the phone app or another program.")
        print("  4. MUSE_MAC_ADDRESS in config.py is correct (or set to \"\").")
        return 1

    print("[OK] Connected. Warming up the stream...")
    time.sleep(2.0)

    try:
        for i in range(10):
            window = stream.get_eeg_window(1.0)
            if window is None or window.shape[1] < 10:
                print(f"  [{i + 1:2d}] waiting for data... "
                      f"(buffered={stream.get_available_samples()})")
                time.sleep(1.0)
                continue

            quality = stream.get_signal_quality(window)
            parts = []
            for ch_idx, name in enumerate(config.EEG_CHANNEL_NAMES):
                std = float(np.std(window[ch_idx]))
                parts.append(f"{name}: {std:6.1f}uV q={quality[ch_idx]:3d}")
            overall = stream.get_overall_quality(window)
            print(f"  [{i + 1:2d}] {' | '.join(parts)}  ->  overall {overall}%")
            time.sleep(1.0)

        print("\n[DONE] Connection test finished.")
        return 0
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        return 0
    finally:
        stream.disconnect()
        print("Disconnected.")


if __name__ == "__main__":
    sys.exit(main())
