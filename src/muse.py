"""
Muse S Athena acquisition layer built on BrainFlow.

Wraps :class:`brainflow.board_shim.BoardShim` and exposes a small, game-friendly
API: connect, pull the most recent EEG window (in microvolts) and report a simple
per-channel signal-quality estimate. BrainFlow runs its own native acquisition
thread, so no extra Python threading is required here.
"""

from __future__ import annotations

from typing import List, Optional

import numpy as np
from brainflow.board_shim import (
    BoardShim,
    BrainFlowInputParams,
    BoardIds,
    BrainFlowError,
    BrainFlowPresets,
)
from brainflow.data_filter import DataFilter, FilterTypes, DetrendOperations


class MuseStream:
    """
    High-level interface to a Muse S Athena over BrainFlow (native BLE).

    :param mac_address: Device MAC address; empty string lets BrainFlow scan.
    :param serial_number: Optional device name, used when MAC is empty.
    :param preset: Muse streaming preset (e.g. ``"p21"`` for EEG-only + IMU).
    :param low_latency: Whether to request BrainFlow's low-latency mode.
    """

    def __init__(
        self,
        mac_address: str = "",
        serial_number: str = "",
        preset: str = "p21",
        low_latency: bool = True,
    ) -> None:
        self.board_id: int = BoardIds.MUSE_S_ATHENA_BOARD.value
        self.sample_rate: int = BoardShim.get_sampling_rate(self.board_id)
        self.eeg_channels: List[int] = BoardShim.get_eeg_channels(self.board_id)

        # On the Muse the IMU (accelerometer/gyroscope) is streamed on a separate
        # BrainFlow *auxiliary* preset (~52 Hz), NOT the default EEG preset, so it
        # must be queried with that preset. The device preset (e.g. p21) already
        # enables the IMU; no optics preset (p61) is needed for head tilt.
        self._accel_preset: int = BrainFlowPresets.AUXILIARY_PRESET.value
        try:
            self.accel_channels: List[int] = BoardShim.get_accel_channels(
                self.board_id, self._accel_preset
            )
            self.accel_sample_rate: int = BoardShim.get_sampling_rate(
                self.board_id, self._accel_preset
            )
        except BrainFlowError:
            self.accel_channels = []
            self.accel_sample_rate = 0

        params = BrainFlowInputParams()
        if mac_address:
            params.mac_address = mac_address
        if serial_number:
            params.serial_number = serial_number
        params.other_info = (
            f"preset={preset};low_latency={'true' if low_latency else 'false'}"
        )

        self._params = params
        self._board: Optional[BoardShim] = None
        self.is_streaming: bool = False

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------
    def connect(self, enable_logger: bool = False) -> bool:
        """
        Prepare the session and start streaming.

        :param enable_logger: Enable BrainFlow's internal logger (verbose).
        :return: True on success, False otherwise.
        """
        if enable_logger:
            # INFO level: shows discovery/connection, not the noisy TRACE stream.
            BoardShim.enable_board_logger()
        else:
            BoardShim.disable_board_logger()

        try:
            self._board = BoardShim(self.board_id, self._params)
            self._board.prepare_session()
            self._board.start_stream()
            self.is_streaming = True
            return True
        except BrainFlowError as exc:
            print(f"[MuseStream] Connection failed: {exc}")
            self._board = None
            self.is_streaming = False
            return False

    def disconnect(self) -> None:
        """
        Stop streaming and release the BrainFlow session.
        """
        if self._board is None:
            return
        try:
            if self.is_streaming:
                self._board.stop_stream()
            self._board.release_session()
        except BrainFlowError as exc:
            print(f"[MuseStream] Error during disconnect: {exc}")
        finally:
            self._board = None
            self.is_streaming = False

    # ------------------------------------------------------------------
    # Data access
    # ------------------------------------------------------------------
    def get_eeg_window(self, seconds: float) -> Optional[np.ndarray]:
        """
        Return the most recent EEG window without consuming the buffer.

        :param seconds: Desired window length in seconds.
        :return: Array of shape [n_channels, n_samples] in microvolts, or None.
        """
        if self._board is None:
            return None
        n_samples = int(seconds * self.sample_rate)
        data = self._board.get_current_board_data(n_samples)
        if data.size == 0:
            return None
        return data[self.eeg_channels, :]

    def get_available_samples(self) -> int:
        """
        Return the number of samples currently buffered by BrainFlow.

        :return: Sample count in the ring buffer (0 if not connected).
        """
        if self._board is None:
            return 0
        return self._board.get_board_data_count()

    def get_tilt(
        self,
        axis: int = 0,
        gain: float = 2.5,
        invert: bool = False,
        seconds: float = 0.5,
    ) -> float:
        """
        Estimate a normalised left/right head tilt from the accelerometer.

        The recent accelerometer window is averaged and the requested axis is
        expressed as a fraction of the gravity vector's magnitude (a direction
        cosine in roughly ``[-1, 1]``), then scaled by ``gain`` and clipped. The
        result is 0 when the head is level and approaches ±1 when tilted fully
        to one side.

        :param axis: Accelerometer channel index used for sideways tilt.
        :param gain: Multiplier applied to the normalised component.
        :param invert: If True, flip the left/right sign.
        :param seconds: Averaging window length in seconds.
        :return: Tilt value in [-1, 1] (0 if IMU data is unavailable).
        """
        if self._board is None or not self.accel_channels:
            return 0.0
        rate = self.accel_sample_rate or self.sample_rate
        n_samples = max(1, int(seconds * rate))
        # Accelerometer lives on the auxiliary preset buffer, not the default one.
        data = self._board.get_current_board_data(n_samples, self._accel_preset)
        if data.size == 0:
            return 0.0
        accel = data[self.accel_channels, :]
        mean = np.mean(accel, axis=1)
        if axis < 0 or axis >= mean.shape[0]:
            axis = 0
        norm = float(np.linalg.norm(mean)) + 1e-6
        value = float(mean[axis]) / norm * gain
        if invert:
            value = -value
        return float(np.clip(value, -1.0, 1.0))

    # ------------------------------------------------------------------
    # Signal quality
    # ------------------------------------------------------------------
    def get_signal_quality(self, window: Optional[np.ndarray] = None) -> List[int]:
        """
        Estimate a crude 0..100 signal-quality score per EEG channel.

        The raw Muse signal carries a large DC offset and drift, so each channel
        is first detrended and band-pass filtered (1-40 Hz). The standard
        deviation of the cleaned signal is then mapped to a score: flat channels
        (no contact) and very large amplitudes (poor contact / motion) score low,
        physiological amplitudes score high.

        :param window: Optional pre-fetched EEG window [channels, samples].
        :return: List of integer quality scores, one per EEG channel.
        """
        if window is None:
            window = self.get_eeg_window(1.0)
        if window is None or window.shape[1] < 32:
            return [0] * len(self.eeg_channels)

        quality: List[int] = []
        for ch in range(window.shape[0]):
            signal = np.ascontiguousarray(window[ch], dtype=np.float64)
            try:
                DataFilter.detrend(signal, DetrendOperations.LINEAR.value)
                DataFilter.perform_bandpass(
                    signal, self.sample_rate, 1.0, 40.0, 2,
                    FilterTypes.BUTTERWORTH.value, 0,
                )
            except BrainFlowError:
                pass
            std = float(np.std(signal))
            quality.append(self._std_to_quality(std))
        return quality

    @staticmethod
    def _std_to_quality(std: float) -> int:
        """
        Map a filtered-signal standard deviation (uV) to a 0..100 score.

        :param std: Standard deviation of the cleaned EEG in microvolts.
        :return: Quality score in 0..100.
        """
        if std < 1.5:
            return 0                      # flat -> no skin contact
        if std <= 60.0:
            return 100                    # healthy physiological range
        if std <= 150.0:
            return int(100 - (std - 60.0) / 90.0 * 60.0)  # 100 -> 40
        return 20                         # very large -> poor contact / motion

    def get_good_channels(
        self,
        window: Optional[np.ndarray] = None,
        min_quality: int = 50,
    ) -> List[int]:
        """
        Return indices of EEG channels whose quality meets a threshold.

        Indices are 0-based into the window's channel dimension, ready to pass
        to :meth:`src.features.FocusEngine.compute_raw`.

        :param window: Optional pre-fetched EEG window [channels, samples].
        :param min_quality: Minimum per-channel quality score to keep.
        :return: List of good channel indices (empty if none qualify).
        """
        quality = self.get_signal_quality(window)
        return [i for i, q in enumerate(quality) if q >= min_quality]

    def get_overall_quality(self, window: Optional[np.ndarray] = None) -> int:
        """
        Return the mean signal quality across channels (0..100).

        :param window: Optional pre-fetched EEG window [channels, samples].
        :return: Overall quality score.
        """
        per_channel = self.get_signal_quality(window)
        if not per_channel:
            return 0
        return int(round(sum(per_channel) / len(per_channel)))
