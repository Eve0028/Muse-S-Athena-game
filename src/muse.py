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
)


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
            BoardShim.enable_dev_board_logger()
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

    # ------------------------------------------------------------------
    # Signal quality
    # ------------------------------------------------------------------
    def get_signal_quality(self, window: Optional[np.ndarray] = None) -> List[int]:
        """
        Estimate a crude 0..100 signal-quality score per EEG channel.

        Heuristic: channels that are flat (dead contact) or railed/extremely
        noisy (poor contact, motion) score low; physiological-amplitude signals
        score high.

        :param window: Optional pre-fetched EEG window [channels, samples].
        :return: List of integer quality scores, one per EEG channel.
        """
        if window is None:
            window = self.get_eeg_window(1.0)
        if window is None or window.shape[1] < 10:
            return [0] * len(self.eeg_channels)

        quality: List[int] = []
        for ch in range(window.shape[0]):
            std = float(np.std(window[ch]))
            # Dead / disconnected contact.
            if std < 1.0:
                quality.append(0)
                continue
            # Railed or heavily artefacted (very large amplitude).
            if std > 500.0:
                quality.append(20)
                continue
            # Map a plausible EEG std (roughly 3..80 uV) to 40..100.
            score = int(np.clip(40.0 + (std - 3.0) / (80.0 - 3.0) * 60.0, 40, 100))
            quality.append(score)
        return quality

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
