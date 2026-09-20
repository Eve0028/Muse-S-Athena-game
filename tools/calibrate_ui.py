"""
Guided relax-vs-focus diagnostic with a live PyGame UI.

Shows large on-screen prompts (GET READY -> RELAX -> FOCUS) with a countdown and
live bars for both focus metrics (BrainFlow *Mindfulness* and the classic
Beta/(Alpha+Theta) *ratio*). It records per-phase samples and, at the end, prints
which metric separates the two mental states best - so we can pick the right
``FOCUS_METHOD`` for the game.

Run::

    .venv\\Scripts\\python.exe tools/calibrate_ui.py

Press ESC to abort early.
"""

from __future__ import annotations

import os
import sys
import time
from typing import Dict, List, Optional, Tuple

import numpy as np
import pygame

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from src.muse import MuseStream  # noqa: E402
from src.features import FocusEngine  # noqa: E402

# Phase schedule: (label, seconds, bucket, instruction).
_SCHEDULE: List[Tuple[str, float, Optional[str], str]] = [
    ("GET READY", 5.0, None, "Sit comfortably and hold still."),
    ("RELAX", 15.0, "relax", "Close your eyes. Breathe calmly. Think of nothing."),
    ("FOCUS", 15.0, "focus", "Eyes open. Count down from 1000 by 7 (1000, 993, 986...)."),
    ("RESULTS", 9999.0, None, "Press ESC to close."),
]

_RATIO_DISPLAY_SCALE = 3.0  # Maps ratio 0..3 onto the 0..1 display bar.


def _draw_bar(screen, font, label: str, value01: float, x: int, y: int,
              color: Tuple[int, int, int]) -> None:
    """
    Draw a labelled horizontal 0..1 bar.

    :param screen: Target PyGame surface.
    :param font: Font used for the label.
    :param label: Text label drawn above the bar.
    :param value01: Fill fraction in [0, 1].
    :param x: Left position in pixels.
    :param y: Top position in pixels.
    :param color: Fill color.
    """
    w, h = 460, 34
    screen.blit(font.render(label, True, config.COLOR_HUD_TEXT), (x, y - 26))
    pygame.draw.rect(screen, (30, 34, 52), (x, y, w, h), border_radius=6)
    fill = int(w * max(0.0, min(1.0, value01)))
    pygame.draw.rect(screen, color, (x, y, fill, h), border_radius=6)


def main() -> int:
    """
    Run the guided diagnostic and report metric separation.

    :return: Process exit code (0 = success).
    """
    stream = MuseStream(
        config.MUSE_MAC_ADDRESS, config.MUSE_SERIAL_NUMBER,
        config.MUSE_PRESET, config.MUSE_LOW_LATENCY,
    )
    print("Connecting to Muse S Athena...")
    if not stream.connect(enable_logger=False):
        print("[FAILED] Could not connect.")
        return 1
    time.sleep(2.0)

    ml = FocusEngine("mlmodel", stream.sample_rate, len(stream.eeg_channels))
    rt = FocusEngine("ratio", stream.sample_rate, len(stream.eeg_channels))

    pygame.init()
    screen = pygame.display.set_mode((900, 600))
    pygame.display.set_caption("NeuroRun - calibration diagnostic")
    clock = pygame.time.Clock()
    font_huge = pygame.font.SysFont("consolas", 92, bold=True)
    font_mid = pygame.font.SysFont("consolas", 30)
    font_small = pygame.font.SysFont("consolas", 22)

    buckets: Dict[str, Dict[str, List[float]]] = {
        "relax": {"ml": [], "ratio": []},
        "focus": {"ml": [], "ratio": []},
    }

    phase_idx = 0
    phase_start = time.time()
    last_sample = 0.0
    ml_val, ratio_val, quality = 0.0, 0.0, 0
    printed_results = False
    running = True

    while running:
        clock.tick(config.TARGET_FPS)
        now = time.time()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                running = False

        label, duration, bucket, instruction = _SCHEDULE[phase_idx]
        elapsed = now - phase_start
        remaining = max(0.0, duration - elapsed)

        # Sample metrics periodically (not every frame - keeps things light).
        if now - last_sample >= config.UPDATE_INTERVAL:
            last_sample = now
            window = stream.get_eeg_window(config.WINDOW_SECONDS)
            good = stream.get_good_channels(window, config.MIN_CALIBRATION_QUALITY)
            m = ml.compute_raw(window, good)
            r = rt.compute_raw(window, good)
            quality = stream.get_overall_quality(window)
            if m is not None:
                ml_val = m
            if r is not None:
                ratio_val = r
            if bucket and m is not None and r is not None:
                buckets[bucket]["ml"].append(m)
                buckets[bucket]["ratio"].append(r)

        # Advance phase when time is up (RESULTS phase never auto-advances).
        if elapsed >= duration and phase_idx < len(_SCHEDULE) - 1:
            phase_idx += 1
            phase_start = now

        # --- Render ---
        screen.fill(config.COLOR_BG_TOP)
        color = {
            "GET READY": (200, 200, 90),
            "RELAX": (90, 200, 255),
            "FOCUS": (90, 220, 120),
            "RESULTS": (235, 238, 245),
        }.get(label, config.COLOR_HUD_TEXT)

        title = font_huge.render(label, True, color)
        screen.blit(title, (450 - title.get_width() // 2, 40))

        if label != "RESULTS":
            countdown = font_mid.render(f"{remaining:4.1f}s", True, config.COLOR_HUD_TEXT)
            screen.blit(countdown, (450 - countdown.get_width() // 2, 150))

        instr = font_small.render(instruction, True, config.COLOR_HUD_TEXT)
        screen.blit(instr, (450 - instr.get_width() // 2, 205))

        _draw_bar(screen, font_small, f"Mindfulness  {ml_val:4.2f}",
                  ml_val, 220, 300, (90, 220, 120))
        _draw_bar(screen, font_small,
                  f"Beta/(Alpha+Theta)  {ratio_val:4.2f}",
                  ratio_val / _RATIO_DISPLAY_SCALE, 220, 380, (90, 200, 255))

        q_color = config.COLOR_QUALITY_GOOD if quality >= 50 else config.COLOR_QUALITY_BAD
        q_txt = font_small.render(f"signal quality {quality:3d}%", True, q_color)
        screen.blit(q_txt, (450 - q_txt.get_width() // 2, 450))

        if label == "RESULTS":
            _render_results(screen, font_small, buckets)
            if not printed_results:
                _print_results(buckets)
                printed_results = True

        pygame.display.flip()

    stream.disconnect()
    ml.release()
    rt.release()
    pygame.quit()
    return 0


def _summarise(buckets: Dict[str, Dict[str, List[float]]]) -> Dict[str, float]:
    """
    Compute per-metric means and focus-minus-relax deltas.

    :param buckets: Recorded samples per phase and metric.
    :return: Dict with mean/delta values for both metrics.
    """
    def mean(values: List[float]) -> float:
        return float(np.mean(values)) if values else 0.0

    return {
        "ml_relax": mean(buckets["relax"]["ml"]),
        "ml_focus": mean(buckets["focus"]["ml"]),
        "ratio_relax": mean(buckets["relax"]["ratio"]),
        "ratio_focus": mean(buckets["focus"]["ratio"]),
    }


def _render_results(screen, font, buckets: Dict[str, Dict[str, List[float]]]) -> None:
    """
    Render the summary text on the results screen.

    :param screen: Target PyGame surface.
    :param font: Font for the summary lines.
    :param buckets: Recorded samples per phase and metric.
    """
    s = _summarise(buckets)
    ml_d = s["ml_focus"] - s["ml_relax"]
    r_d = s["ratio_focus"] - s["ratio_relax"]
    lines = [
        f"Mindfulness: relax={s['ml_relax']:.3f}  focus={s['ml_focus']:.3f}"
        f"  delta={ml_d:+.3f}",
        f"Ratio:       relax={s['ratio_relax']:.3f}  focus={s['ratio_focus']:.3f}"
        f"  delta={r_d:+.3f}",
        f"Best separator: {'RATIO' if r_d > ml_d else 'MINDFULNESS'}",
    ]
    for i, line in enumerate(lines):
        screen.blit(font.render(line, True, config.COLOR_HUD_TEXT),
                    (150, 500 + i * 26))


def _print_results(buckets: Dict[str, Dict[str, List[float]]]) -> None:
    """
    Print the summary once to stdout for offline analysis.

    :param buckets: Recorded samples per phase and metric.
    """
    s = _summarise(buckets)
    ml_d = s["ml_focus"] - s["ml_relax"]
    r_d = s["ratio_focus"] - s["ratio_relax"]
    print("=" * 50)
    print(f"MINDFULNESS relax={s['ml_relax']:.3f} focus={s['ml_focus']:.3f} "
          f"delta={ml_d:+.3f}")
    print(f"RATIO       relax={s['ratio_relax']:.3f} focus={s['ratio_focus']:.3f} "
          f"delta={r_d:+.3f}")
    print(f"BEST: {'RATIO' if r_d > ml_d else 'MINDFULNESS'}")
    print("=" * 50)


if __name__ == "__main__":
    sys.exit(main())
