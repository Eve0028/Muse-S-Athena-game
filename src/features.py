"""
Focus feature extraction.

Turns a raw EEG window into a single focus index in ``[0, 1]``. Two methods are
supported (see :data:`config.FOCUS_METHOD`):

* ``"mlmodel"`` - BrainFlow's pretrained *Mindfulness* metric (recommended).
* ``"ratio"``   - classic ``Beta / (Alpha + Theta)`` band-power ratio.

The engine keeps an exponential-moving-average of the mapped value so the game
receives a smooth signal, and applies a personalised linear mapping derived from
calibration (see :mod:`src.calibration`).
"""

from __future__ import annotations

from typing import List, Optional

import numpy as np
from brainflow.data_filter import DataFilter
from brainflow.ml_model import (
    MLModel,
    BrainFlowModelParams,
    BrainFlowMetrics,
    BrainFlowClassifiers,
)

# Canonical EEG band edges (Hz) used by the "ratio" method.
_BANDS = {
    "delta": (1.0, 4.0),
    "theta": (4.0, 8.0),
    "alpha": (8.0, 13.0),
    "beta": (13.0, 30.0),
    "gamma": (30.0, 45.0),
}


class FocusEngine:
    """
    Compute a smoothed, personalised focus index from EEG windows.

    :param method: ``"mlmodel"`` or ``"ratio"``.
    :param sample_rate: EEG sampling rate in Hz.
    :param n_channels: Number of EEG channels in each window.
    :param ema_alpha: EMA smoothing factor in ``(0, 1]``.
    """

    def __init__(
        self,
        method: str = "mlmodel",
        sample_rate: int = 256,
        n_channels: int = 4,
        ema_alpha: float = 0.2,
    ) -> None:
        self.method = method
        self.sample_rate = sample_rate
        self.channels = list(range(n_channels))
        self.ema_alpha = ema_alpha

        # Personalised calibration anchors (raw-metric values).
        self._low_anchor: float = 0.0
        self._high_anchor: float = 1.0
        self.is_calibrated: bool = False

        # Smoothed output state.
        self._smoothed: Optional[float] = None

        # Last raw metric (before mapping) - used by calibration.
        self.last_raw: Optional[float] = None

        # Last computed band powers (for debugging / HUD).
        self.last_band_powers: dict = {}

        self._model: Optional[MLModel] = None
        if self.method == "mlmodel":
            self._model = MLModel(
                BrainFlowModelParams(
                    BrainFlowMetrics.MINDFULNESS.value,
                    BrainFlowClassifiers.DEFAULT_CLASSIFIER.value,
                )
            )
            self._model.prepare()

    # ------------------------------------------------------------------
    # Raw metric
    # ------------------------------------------------------------------
    def compute_raw(
        self,
        window: np.ndarray,
        channels: Optional[List[int]] = None,
    ) -> Optional[float]:
        """
        Compute the raw (un-mapped) focus metric for one EEG window.

        :param window: EEG data of shape [n_channels, n_samples] in microvolts.
        :param channels: Channel indices to use; ``None`` uses all channels.
            Passing only good-quality channels makes the metric robust to a
            poorly-contacting electrode.
        :return: Raw metric value, or None if the window is too short.
        """
        min_samples = int(0.5 * self.sample_rate)
        if window is None or window.shape[1] < min_samples:
            return None

        use_channels = self.channels if not channels else channels

        # get_avg_band_powers filters in place, so work on a contiguous copy.
        data = np.ascontiguousarray(window, dtype=np.float64)
        avg_bands, _ = DataFilter.get_avg_band_powers(
            data, use_channels, self.sample_rate, True
        )
        self.last_band_powers = {
            "delta": float(avg_bands[0]),
            "theta": float(avg_bands[1]),
            "alpha": float(avg_bands[2]),
            "beta": float(avg_bands[3]),
            "gamma": float(avg_bands[4]),
        }

        if self.method == "mlmodel" and self._model is not None:
            prediction = self._model.predict(avg_bands)
            raw = float(np.asarray(prediction).ravel()[0])
        else:
            # "ratio" method: Beta / (Alpha + Theta).
            theta = self.last_band_powers["theta"]
            alpha = self.last_band_powers["alpha"]
            beta = self.last_band_powers["beta"]
            raw = float(beta / (alpha + theta + 1e-6))

        self.last_raw = raw
        return raw

    # ------------------------------------------------------------------
    # Calibration mapping + smoothing
    # ------------------------------------------------------------------
    def set_calibration(self, low_anchor: float, high_anchor: float) -> None:
        """
        Set the personalised low/high anchors used to map raw values to 0..1.

        :param low_anchor: Raw metric corresponding to focus = 0.
        :param high_anchor: Raw metric corresponding to focus = 1.
        """
        # Guard against degenerate ranges.
        if high_anchor - low_anchor < 1e-6:
            high_anchor = low_anchor + 1e-6
        self._low_anchor = low_anchor
        self._high_anchor = high_anchor
        self.is_calibrated = True

    def _map(self, raw: float) -> float:
        """
        Map a raw metric onto the personalised 0..1 range.

        :param raw: Raw metric value.
        :return: Mapped value clipped to [0, 1].
        """
        if not self.is_calibrated:
            return float(np.clip(raw, 0.0, 1.0))
        norm = (raw - self._low_anchor) / (self._high_anchor - self._low_anchor)
        return float(np.clip(norm, 0.0, 1.0))

    def update(
        self,
        window: np.ndarray,
        channels: Optional[List[int]] = None,
    ) -> Optional[float]:
        """
        Compute, map and EMA-smooth the focus index for a window.

        :param window: EEG data of shape [n_channels, n_samples].
        :param channels: Channel indices to use; ``None`` uses all channels.
        :return: Smoothed focus index in [0, 1], or None if window too short.
        """
        raw = self.compute_raw(window, channels)
        if raw is None:
            return self._smoothed
        mapped = self._map(raw)
        if self._smoothed is None:
            self._smoothed = mapped
        else:
            self._smoothed = (
                self.ema_alpha * mapped + (1.0 - self.ema_alpha) * self._smoothed
            )
        return self._smoothed

    @property
    def focus(self) -> float:
        """
        Return the current smoothed focus index (0..1).

        :return: Latest smoothed focus, or 0.0 if none computed yet.
        """
        return 0.0 if self._smoothed is None else self._smoothed

    def release(self) -> None:
        """
        Release the underlying ML model, if any.
        """
        if self._model is not None:
            self._model.release()
            self._model = None


def band_power_ratio_labels() -> List[str]:
    """
    Return the ordered band names used by the ratio method.

    :return: List of band names.
    """
    return list(_BANDS.keys())
