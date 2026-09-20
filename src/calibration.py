"""
Two-stage personalised calibration.

The player is asked to spend a short time at *rest* (relaxed, eyes closed) and
then in a *focused* state (e.g. mental arithmetic). Raw focus-metric samples are
collected for each stage and turned into robust low/high anchors (percentiles),
which are then handed to a :class:`src.features.FocusEngine` so that in-game the
player's rest maps near 0 and full concentration maps near 1.
"""

from __future__ import annotations

import time
from typing import Callable, List, Optional, Tuple

import numpy as np

import config
from src.features import FocusEngine
from src.muse import MuseStream


def compute_anchors(
    rest_raws: List[float],
    focus_raws: List[float],
    low_percentile: float = config.CALIBRATION_LOW_PERCENTILE,
    high_percentile: float = config.CALIBRATION_HIGH_PERCENTILE,
) -> Tuple[float, float]:
    """
    Derive personalised low/high anchors from collected raw samples.

    The low anchor is a robust minimum of the rest stage, the high anchor a
    robust maximum of the focus stage.

    :param rest_raws: Raw metric samples gathered during the rest stage.
    :param focus_raws: Raw metric samples gathered during the focus stage.
    :param low_percentile: Percentile of the rest samples used as low anchor.
    :param high_percentile: Percentile of the focus samples used as high anchor.
    :return: Tuple ``(low_anchor, high_anchor)``.
    """
    rest = np.asarray(rest_raws, dtype=np.float64) if rest_raws else np.array([0.0])
    focus = np.asarray(focus_raws, dtype=np.float64) if focus_raws else np.array([1.0])

    low = float(np.percentile(rest, low_percentile))
    high = float(np.percentile(focus, high_percentile))

    # Ensure a sane, non-degenerate ordering.
    if high <= low:
        high = low + 1e-3
    return low, high


class Calibrator:
    """
    Blocking, console-oriented two-stage calibration helper.

    Intended for command-line tools. The in-game calibration reuses
    :func:`compute_anchors` with its own PyGame-driven timing.

    :param muse: Connected Muse stream.
    :param engine: Focus engine to configure once calibration completes.
    """

    def __init__(self, muse: MuseStream, engine: FocusEngine) -> None:
        self.muse = muse
        self.engine = engine

    def _collect_stage(
        self,
        duration: float,
        on_progress: Optional[Callable[[float, float], None]] = None,
    ) -> List[float]:
        """
        Collect raw focus-metric samples for a fixed duration.

        :param duration: Stage length in seconds.
        :param on_progress: Optional callback ``(elapsed, raw)``.
        :return: List of collected raw metric values.
        """
        raws: List[float] = []
        start = time.time()
        while time.time() - start < duration:
            window = self.muse.get_eeg_window(config.WINDOW_SECONDS)
            if window is not None:
                good = self.muse.get_good_channels(
                    window, config.MIN_CALIBRATION_QUALITY
                )
                raw = self.engine.compute_raw(window, good)
                if raw is not None:
                    raws.append(raw)
                    if on_progress is not None:
                        on_progress(time.time() - start, raw)
            time.sleep(config.UPDATE_INTERVAL)
        return raws

    def run(self) -> Tuple[float, float]:
        """
        Run the full rest + focus calibration on the console.

        :return: Tuple ``(low_anchor, high_anchor)`` that was applied.
        """
        print("\n=== CALIBRATION: STAGE 1/2 - REST ===")
        print(f"Relax, close your eyes and breathe calmly for "
              f"{config.CALIBRATION_REST_SECONDS:.0f}s.")
        input("Press ENTER when ready...")
        rest = self._collect_stage(
            config.CALIBRATION_REST_SECONDS,
            lambda e, r: print(f"\r  rest  {e:4.1f}s  raw={r:5.3f}", end=""),
        )
        print("\n[OK] Rest stage done.")

        print("\n=== CALIBRATION: STAGE 2/2 - FOCUS ===")
        print(f"Concentrate hard (e.g. count backwards from 1000 by 7) for "
              f"{config.CALIBRATION_FOCUS_SECONDS:.0f}s.")
        input("Press ENTER when ready...")
        focus = self._collect_stage(
            config.CALIBRATION_FOCUS_SECONDS,
            lambda e, r: print(f"\r  focus {e:4.1f}s  raw={r:5.3f}", end=""),
        )
        print("\n[OK] Focus stage done.")

        low, high = compute_anchors(rest, focus)
        self.engine.set_calibration(low, high)
        print(f"\n[CALIBRATED] low_anchor={low:.3f}  high_anchor={high:.3f}")
        return low, high
