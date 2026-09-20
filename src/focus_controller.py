"""
Focus controller.

Bridges :class:`src.muse.MuseStream` and :class:`src.features.FocusEngine` behind
a tiny interface the game can drive from its own loop (no background thread).
Calling :meth:`poll` at frame rate transparently throttles the (relatively cheap)
EEG feature computation to :data:`config.UPDATE_INTERVAL`.

A drop-in :class:`SimFocusController` provides a simulated signal for ``--sim``.
"""

from __future__ import annotations

import math
import time
from typing import List, Tuple

import config
from src.muse import MuseStream
from src.features import FocusEngine
from src.calibration import compute_anchors


class FocusController:
    """
    Live focus source backed by a Muse stream and a focus engine.

    :param stream: Connected Muse stream.
    :param engine: Focus engine used to compute the index.
    :param update_interval: Minimum seconds between EEG computations.
    :param min_quality: Minimum per-channel quality to include a channel.
    """

    def __init__(
        self,
        stream: MuseStream,
        engine: FocusEngine,
        update_interval: float = config.UPDATE_INTERVAL,
        min_quality: int = config.MIN_CALIBRATION_QUALITY,
    ) -> None:
        self._stream = stream
        self._engine = engine
        self._update_interval = update_interval
        self._min_quality = min_quality

        self.focus: float = 0.0
        self.quality: int = 0
        self.last_raw: float = 0.0
        self.tilt: float = 0.0
        self._last_poll: float = 0.0

    def poll(self) -> None:
        """
        Refresh focus/quality/tilt from the newest sensor window (rate-limited).
        """
        now = time.time()
        if now - self._last_poll < self._update_interval:
            return
        self._last_poll = now

        window = self._stream.get_eeg_window(config.WINDOW_SECONDS)
        good = self._stream.get_good_channels(window, self._min_quality)
        smoothed = self._engine.update(window, good)
        if smoothed is not None:
            self.focus = smoothed
        if self._engine.last_raw is not None:
            self.last_raw = self._engine.last_raw
        self.quality = self._stream.get_overall_quality(window)
        self.tilt = self._stream.get_tilt(
            config.IMU_TILT_AXIS, config.IMU_TILT_GAIN,
            config.IMU_TILT_INVERT, config.IMU_WINDOW_SECONDS,
        )

    def set_calibration(self, low: float, high: float) -> None:
        """
        Apply pre-computed calibration anchors (e.g. loaded for a saved user).

        :param low: Raw metric mapped to focus 0.
        :param high: Raw metric mapped to focus 1.
        """
        self._engine.set_calibration(low, high)

    @property
    def is_calibrated(self) -> bool:
        """
        Whether the underlying engine has personalised calibration applied.

        :return: True if calibrated.
        """
        return self._engine.is_calibrated

    def apply_calibration(
        self,
        rest_raws: List[float],
        focus_raws: List[float],
    ) -> Tuple[float, float]:
        """
        Compute and apply personalised calibration anchors.

        :param rest_raws: Raw metric samples from the rest phase.
        :param focus_raws: Raw metric samples from the focus phase.
        :return: The applied ``(low_anchor, high_anchor)``.
        """
        low, high = compute_anchors(rest_raws, focus_raws)
        self._engine.set_calibration(low, high)
        return low, high

    def close(self) -> None:
        """
        Release the engine and disconnect the stream.
        """
        self._engine.release()
        self._stream.disconnect()


class SimFocusController:
    """
    Simulated focus source for ``--sim`` (no headband required).

    Produces a smoothly oscillating focus signal and reports perfect quality.
    """

    def __init__(self) -> None:
        self.focus: float = 0.5
        self.quality: int = 100
        self.last_raw: float = 0.5
        self.tilt: float = 0.0
        self._start = time.time()

    def poll(self) -> None:
        """
        Update the simulated focus and tilt with smooth oscillations.
        """
        t = time.time() - self._start
        self.focus = 0.5 + 0.45 * math.sin(t * 0.6)
        self.last_raw = self.focus
        self.tilt = math.sin(t * 0.8)

    def set_calibration(self, low: float, high: float) -> None:
        """
        No-op calibration setter for the simulated controller.

        :param low: Ignored.
        :param high: Ignored.
        """
        # pylint: disable=unused-argument

    @property
    def is_calibrated(self) -> bool:
        """
        Simulated controller behaves as already calibrated.

        :return: Always True.
        """
        return True

    def apply_calibration(
        self,
        rest_raws: List[float],
        focus_raws: List[float],
    ) -> Tuple[float, float]:
        """
        No-op calibration for the simulated controller.

        :param rest_raws: Ignored.
        :param focus_raws: Ignored.
        :return: Dummy anchors ``(0.0, 1.0)``.
        """
        # pylint: disable=unused-argument
        return 0.0, 1.0

    def close(self) -> None:
        """
        Nothing to release for the simulated controller.
        """
