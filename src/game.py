"""
NeuroRun game (PyGame).

A minimalist 2D race: the player's runner accelerates with their EEG focus index
while an adaptive "rubber-band" computer opponent keeps the race close. The game
also hosts the in-window personalised calibration (rest -> focus) so the whole
experience lives in a single window. Graphics are intentionally simple (solid
shapes + a pre-rendered gradient) so the loop stays comfortably at 60 FPS.

The game is decoupled from acquisition: it drives a *focus controller* exposing
``poll()``, ``focus``, ``quality``, ``last_raw``, ``is_calibrated`` and
``apply_calibration()`` (see :mod:`src.focus_controller`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import pygame

import config
from src import storage

# Game states.
_STATE_NICK = "nick"
_STATE_CALIB_READY = "calib_ready"
_STATE_CALIB_REST = "calib_rest"
_STATE_CALIB_FOCUS = "calib_focus"
_STATE_READY = "ready"
_STATE_RACING = "racing"
_STATE_FINISHED = "finished"

_CALIB_READY_SECONDS = 5.0
_MAX_NICK_LEN = 16


@dataclass
class Runner:
    """
    A racer moving along the 1-D track.

    :param name: Display label.
    :param color: Fill color (R, G, B).
    :param lane_y: Vertical lane centre in pixels.
    """

    name: str
    color: tuple
    lane_y: int
    distance: float = 0.0
    speed: float = 0.0
    phase: float = field(default=0.0, repr=False)

    def advance(self, dt: float) -> None:
        """
        Move the runner forward and update its leg-animation phase.

        :param dt: Delta time in seconds.
        """
        self.distance += self.speed * dt
        self.phase += (0.5 + self.speed * 0.15) * dt * math.tau


class NeuroRunGame:
    """
    Main game object: owns the window, calibration, race state and rendering.

    :param controller: Focus source (real or simulated).
    :param skip_calibration: If True, jump straight to the race.
    :param persistence: If True, ask for a nickname and save calibration/races.
    """

    def __init__(
        self,
        controller,
        skip_calibration: bool = False,
        persistence: bool = True,
    ) -> None:
        self.controller = controller
        self._persistence = persistence

        pygame.init()
        flags = pygame.FULLSCREEN if config.FULLSCREEN else 0
        self.screen = pygame.display.set_mode(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), flags
        )
        pygame.display.set_caption("NeuroRun - focus race")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("consolas", 22)
        self.font_big = pygame.font.SysFont("consolas", 56, bold=True)

        self._bg = self._render_background()
        self.running = True

        self._nick = "" if persistence else "SIM"
        self._anchors: Tuple[Optional[float], Optional[float]] = (None, None)

        # Choose the initial state.
        if not persistence or skip_calibration or controller.is_calibrated:
            self.state = _STATE_READY
        else:
            self.state = _STATE_NICK
        self._phase_start = pygame.time.get_ticks() / 1000.0
        self._calib_rest: List[float] = []
        self._calib_focus: List[float] = []

        self.winner = ""
        self._last_stats: Dict[str, float] = {}

        h = config.WINDOW_HEIGHT
        self.player = Runner("YOU", config.COLOR_PLAYER, lane_y=int(h * 0.55))
        self.opponent = Runner("CPU", config.COLOR_OPPONENT, lane_y=int(h * 0.72))

        # Sustained-focus boost tracking.
        self._boost_timer = 0.0
        self._boost_active = False

        # Race statistics (accumulated while racing).
        self._race_start = 0.0
        self._focus_sum = 0.0
        self._focus_count = 0
        self._focus_min = 1.0
        self._focus_max = 0.0
        self._boost_time = 0.0

        # On-screen scaling: pixels per metre for the runner gap.
        self._px_per_m = 5.0
        self._anchor_x = int(config.WINDOW_WIDTH * 0.68)

    # ------------------------------------------------------------------
    # Setup helpers
    # ------------------------------------------------------------------
    def _render_background(self) -> pygame.Surface:
        """
        Pre-render the vertical gradient sky once for cheap per-frame blits.

        :return: A surface the size of the window.
        """
        surf = pygame.Surface((config.WINDOW_WIDTH, config.WINDOW_HEIGHT))
        top = config.COLOR_BG_TOP
        bottom = config.COLOR_BG_BOTTOM
        h = config.WINDOW_HEIGHT
        for y in range(h):
            t = y / h
            color = (
                int(top[0] + (bottom[0] - top[0]) * t),
                int(top[1] + (bottom[1] - top[1]) * t),
                int(top[2] + (bottom[2] - top[2]) * t),
            )
            pygame.draw.line(surf, color, (0, y), (config.WINDOW_WIDTH, y))
        return surf

    def _now(self) -> float:
        """
        Return the current time in seconds from PyGame's clock.

        :return: Seconds since PyGame init.
        """
        return pygame.time.get_ticks() / 1000.0

    # ------------------------------------------------------------------
    # Calibration
    # ------------------------------------------------------------------
    def _update_calibration(self) -> None:
        """
        Drive the calibration state machine and collect raw samples.
        """
        elapsed = self._now() - self._phase_start

        if self.state == _STATE_CALIB_READY:
            if elapsed >= _CALIB_READY_SECONDS:
                self._enter_state(_STATE_CALIB_REST)
        elif self.state == _STATE_CALIB_REST:
            self._calib_rest.append(self.controller.last_raw)
            if elapsed >= config.CALIBRATION_REST_SECONDS:
                self._enter_state(_STATE_CALIB_FOCUS)
        elif self.state == _STATE_CALIB_FOCUS:
            self._calib_focus.append(self.controller.last_raw)
            if elapsed >= config.CALIBRATION_FOCUS_SECONDS:
                low, high = self.controller.apply_calibration(
                    self._calib_rest, self._calib_focus
                )
                self._anchors = (low, high)
                if self._persistence:
                    storage.save_calibration(
                        self._nick, low, high, config.FOCUS_METHOD
                    )
                self._enter_state(_STATE_READY)

    def _enter_state(self, state: str) -> None:
        """
        Transition to a new state and reset the phase timer.

        :param state: Target state constant.
        """
        self.state = state
        self._phase_start = self._now()

    # ------------------------------------------------------------------
    # Race simulation
    # ------------------------------------------------------------------
    def _reset_race(self) -> None:
        """
        Reset both runners and race state for a new race.
        """
        self.player.distance = 0.0
        self.opponent.distance = 0.0
        self.player.speed = 0.0
        self.opponent.speed = 0.0
        self._boost_timer = 0.0
        self._boost_active = False
        self.winner = ""

        # Reset per-race statistics.
        self._race_start = self._now()
        self._focus_sum = 0.0
        self._focus_count = 0
        self._focus_min = 1.0
        self._focus_max = 0.0
        self._boost_time = 0.0

        self.state = _STATE_RACING

    def _update_player(self, focus: float, dt: float) -> None:
        """
        Map focus to the player's speed, including the sustained boost.

        :param focus: Current focus index in [0, 1].
        :param dt: Delta time in seconds.
        """
        base = config.PLAYER_SPEED_MIN + focus * (
            config.PLAYER_SPEED_MAX - config.PLAYER_SPEED_MIN
        )

        if focus >= config.BOOST_FOCUS_THRESHOLD:
            self._boost_timer += dt
        else:
            self._boost_timer = 0.0
        self._boost_active = self._boost_timer >= config.BOOST_TIME

        self.player.speed = base * (
            config.BOOST_MULTIPLIER if self._boost_active else 1.0
        )
        self.player.advance(dt)

        # Accumulate race statistics.
        self._focus_sum += focus
        self._focus_count += 1
        self._focus_min = min(self._focus_min, focus)
        self._focus_max = max(self._focus_max, focus)
        if self._boost_active:
            self._boost_time += dt

    def _update_opponent(self, dt: float) -> None:
        """
        Update the adaptive rubber-band opponent.

        The opponent speeds up when the player pulls ahead and eases off when
        the player falls behind, keeping the race tense.

        :param dt: Delta time in seconds.
        """
        lead = self.player.distance - self.opponent.distance
        target = config.OPPONENT_BASE_SPEED + config.OPPONENT_ADAPT_STRENGTH * lead
        target = max(config.OPPONENT_SPEED_MIN, min(config.OPPONENT_SPEED_MAX, target))
        self.opponent.speed += (target - self.opponent.speed) * min(1.0, dt * 3.0)
        self.opponent.advance(dt)

    def _check_finish(self) -> None:
        """
        Determine whether the race is over and record the winner.
        """
        p_done = self.player.distance >= config.RACE_DISTANCE
        o_done = self.opponent.distance >= config.RACE_DISTANCE
        if p_done or o_done:
            if self.player.distance >= self.opponent.distance:
                self.winner = "YOU WIN!"
            else:
                self.winner = "CPU WINS"
            self._finalise_race()
            self.state = _STATE_FINISHED

    def _finalise_race(self) -> None:
        """
        Compute race statistics, store them and append a CSV log row.
        """
        race_time = max(1e-6, self._now() - self._race_start)
        mean_focus = (
            self._focus_sum / self._focus_count if self._focus_count else 0.0
        )
        boost_pct = self._boost_time / race_time * 100.0
        self._last_stats = {
            "time_s": race_time,
            "mean_focus": mean_focus,
            "min_focus": self._focus_min,
            "max_focus": self._focus_max,
            "boost_pct": boost_pct,
        }

        if not self._persistence:
            return
        low, high = self._anchors
        storage.log_race({
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "nick": self._nick,
            "winner": self.winner,
            "time_s": round(race_time, 2),
            "mean_focus": round(mean_focus, 4),
            "min_focus": round(self._focus_min, 4),
            "max_focus": round(self._focus_max, 4),
            "boost_pct": round(boost_pct, 1),
            "low_anchor": "" if low is None else round(low, 6),
            "high_anchor": "" if high is None else round(high, 6),
            "method": config.FOCUS_METHOD,
        })

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def _draw_runner(self, runner: Runner, screen_x: int) -> None:
        """
        Draw a simple animated stick-runner at the given screen position.

        :param runner: The runner to draw.
        :param screen_x: Horizontal screen position in pixels.
        """
        y = runner.lane_y
        pygame.draw.rect(
            self.screen, runner.color, (screen_x - 6, y - 34, 12, 30),
            border_radius=4,
        )
        pygame.draw.circle(self.screen, runner.color, (screen_x, y - 44), 9)
        swing = math.sin(runner.phase) * 12
        pygame.draw.line(self.screen, runner.color,
                         (screen_x, y - 6), (screen_x - swing, y + 14), 4)
        pygame.draw.line(self.screen, runner.color,
                         (screen_x, y - 6), (screen_x + swing, y + 14), 4)

    def _draw_track(self) -> None:
        """
        Draw ground, parallax speed lines and both runners.
        """
        h = config.WINDOW_HEIGHT
        w = config.WINDOW_WIDTH
        camera = max(self.player.distance, self.opponent.distance)

        pygame.draw.rect(self.screen, config.COLOR_GROUND,
                         (0, int(h * 0.78), w, h - int(h * 0.78)))

        spacing = 120
        offset = int((camera * self._px_per_m) % spacing)
        for i in range(-1, w // spacing + 2):
            x = i * spacing - offset
            pygame.draw.line(self.screen, (60, 66, 96),
                             (x, int(h * 0.80)), (x + 40, int(h * 0.80)), 3)

        for runner in (self.player, self.opponent):
            screen_x = self._anchor_x - int((camera - runner.distance) * self._px_per_m)
            screen_x = max(50, screen_x)
            self._draw_runner(runner, screen_x)

    def _draw_progress_bar(self) -> None:
        """
        Draw the top race-progress bar with both racers' positions.
        """
        w = config.WINDOW_WIDTH
        bar_x, bar_y, bar_w, bar_h = 40, 30, w - 80, 16
        pygame.draw.rect(self.screen, (25, 28, 44),
                         (bar_x, bar_y, bar_w, bar_h), border_radius=8)
        for runner in (self.player, self.opponent):
            frac = min(1.0, runner.distance / config.RACE_DISTANCE)
            marker_x = bar_x + int(frac * bar_w)
            pygame.draw.circle(self.screen, runner.color,
                               (marker_x, bar_y + bar_h // 2), 9)
        pygame.draw.rect(self.screen, (230, 230, 230),
                         (bar_x + bar_w - 3, bar_y - 6, 6, bar_h + 12))

    def _draw_focus_bar(self, focus: float) -> None:
        """
        Draw the focus bar with optional boost label.

        :param focus: Current focus index in [0, 1].
        """
        bx, by, bw, bh = 40, 70, 260, 22
        pygame.draw.rect(self.screen, (25, 28, 44), (bx, by, bw, bh),
                         border_radius=6)
        pygame.draw.rect(self.screen, config.COLOR_FOCUS_BAR,
                         (bx, by, int(bw * focus), bh), border_radius=6)
        label = f"FOCUS {focus * 100:3.0f}%"
        if self._boost_active:
            label += "  BOOST!"
        self.screen.blit(self.font.render(label, True, config.COLOR_HUD_TEXT),
                         (bx + 6, by + bh + 4))

    def _draw_quality(self, quality: int) -> None:
        """
        Draw the signal-quality readout (top-right).

        :param quality: Signal quality 0..100.
        """
        color = config.COLOR_QUALITY_GOOD if quality >= 50 else config.COLOR_QUALITY_BAD
        text = self.font.render(f"signal {quality:3d}%", True, color)
        self.screen.blit(text, (config.WINDOW_WIDTH - text.get_width() - 40, 70))

    def _draw_hud(self, focus: float, quality: int) -> None:
        """
        Draw the race HUD: focus bar, signal quality and distances.

        :param focus: Current focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
        self._draw_focus_bar(focus)
        self._draw_quality(quality)
        dist_text = self.font.render(
            f"YOU {self.player.distance:5.0f}m   CPU {self.opponent.distance:5.0f}m"
            f"   /  {config.RACE_DISTANCE:.0f}m",
            True, config.COLOR_HUD_TEXT,
        )
        self.screen.blit(dist_text, (40, config.WINDOW_HEIGHT - 40))

    def _draw_center_text(self, title: str, subtitle: str) -> None:
        """
        Draw a large centred title with a smaller subtitle beneath it.

        :param title: Main heading text.
        :param subtitle: Secondary instruction text.
        """
        t = self.font_big.render(title, True, config.COLOR_HUD_TEXT)
        s = self.font.render(subtitle, True, config.COLOR_HUD_TEXT)
        cx = config.WINDOW_WIDTH // 2
        cy = config.WINDOW_HEIGHT // 2
        self.screen.blit(t, (cx - t.get_width() // 2, cy - 60))
        self.screen.blit(s, (cx - s.get_width() // 2, cy + 10))

    def _draw_calibration(self, focus: float, quality: int) -> None:
        """
        Draw the calibration screen for the current phase.

        :param focus: Current (display) focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
        elapsed = self._now() - self._phase_start
        if self.state == _STATE_CALIB_READY:
            title, remaining, instr = (
                "GET READY",
                _CALIB_READY_SECONDS - elapsed,
                "Calibration: sit comfortably and hold still.",
            )
        elif self.state == _STATE_CALIB_REST:
            title, remaining, instr = (
                "RELAX",
                config.CALIBRATION_REST_SECONDS - elapsed,
                "Close your eyes. Breathe calmly. Think of nothing.",
            )
        else:  # _STATE_CALIB_FOCUS
            title, remaining, instr = (
                "FOCUS",
                config.CALIBRATION_FOCUS_SECONDS - elapsed,
                "Eyes open. Count down from 1000 by 7 (1000, 993, 986...).",
            )

        self._draw_center_text(title, instr)
        countdown = self.font_big.render(f"{max(0.0, remaining):3.0f}",
                                         True, config.COLOR_FOCUS_BAR)
        self.screen.blit(countdown,
                         (config.WINDOW_WIDTH // 2 - countdown.get_width() // 2,
                          config.WINDOW_HEIGHT // 2 + 60))
        self._draw_focus_bar(focus)
        self._draw_quality(quality)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def _handle_events(self) -> None:
        """
        Process the PyGame event queue.
        """
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if self.state == _STATE_NICK:
                    self._handle_nick_key(event)
                elif event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_SPACE and self.state == _STATE_READY:
                    self._reset_race()
                elif event.key == pygame.K_r and self.state == _STATE_FINISHED:
                    self.state = _STATE_READY

    def _handle_nick_key(self, event) -> None:
        """
        Handle text entry on the nickname screen.

        :param event: A PyGame KEYDOWN event.
        """
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self._nick.strip():
                self._enter_state(_STATE_CALIB_READY)
        elif event.key == pygame.K_BACKSPACE:
            self._nick = self._nick[:-1]
        elif event.key == pygame.K_ESCAPE:
            self.running = False
        elif event.unicode and event.unicode.isprintable():
            if len(self._nick) < _MAX_NICK_LEN and event.unicode != "\t":
                self._nick += event.unicode

    def _draw_nick(self) -> None:
        """
        Draw the nickname entry screen.
        """
        cursor = "_" if int(self._now() * 2) % 2 == 0 else " "
        self._draw_center_text("Enter nickname", "Type your nick, then press ENTER")
        box = self.font_big.render(self._nick + cursor, True, config.COLOR_FOCUS_BAR)
        self.screen.blit(
            box,
            (config.WINDOW_WIDTH // 2 - box.get_width() // 2,
             config.WINDOW_HEIGHT // 2 + 70),
        )

    def _draw_results(self) -> None:
        """
        Draw the post-race statistics beneath the winner banner.
        """
        stats = self._last_stats
        if not stats:
            return
        lines = [
            f"time: {stats['time_s']:5.1f} s",
            f"mean focus: {stats['mean_focus'] * 100:4.0f}%",
            f"range: {stats['min_focus'] * 100:3.0f}% - {stats['max_focus'] * 100:3.0f}%",
            f"time in boost: {stats['boost_pct']:4.0f}%",
        ]
        cx = config.WINDOW_WIDTH // 2
        y0 = config.WINDOW_HEIGHT // 2 + 60
        for i, line in enumerate(lines):
            surf = self.font.render(line, True, config.COLOR_HUD_TEXT)
            self.screen.blit(surf, (cx - surf.get_width() // 2, y0 + i * 28))

    def _is_calibrating(self) -> bool:
        """
        Return whether the game is in any calibration state.

        :return: True during calibration phases.
        """
        return self.state in (
            _STATE_CALIB_READY, _STATE_CALIB_REST, _STATE_CALIB_FOCUS,
        )

    def run(self) -> None:
        """
        Run the game until the window is closed.
        """
        while self.running:
            dt = self.clock.tick(config.TARGET_FPS) / 1000.0
            self._handle_events()

            self.controller.poll()
            focus = max(0.0, min(1.0, self.controller.focus))
            quality = self.controller.quality

            if self._is_calibrating():
                self._update_calibration()
            elif self.state == _STATE_RACING:
                self._update_player(focus, dt)
                self._update_opponent(dt)
                self._check_finish()

            # --- Draw ---
            self.screen.blit(self._bg, (0, 0))

            if self.state == _STATE_NICK:
                self._draw_nick()
            elif self._is_calibrating():
                self._draw_calibration(focus, quality)
            else:
                self._draw_track()
                self._draw_progress_bar()
                self._draw_hud(focus, quality)
                if self.state == _STATE_READY:
                    self._draw_center_text(
                        "NeuroRun",
                        "Focus to run. Press SPACE to race the CPU.",
                    )
                elif self.state == _STATE_FINISHED:
                    self._draw_center_text(self.winner, "Press R to race again.")
                    self._draw_results()

            pygame.display.flip()

        pygame.quit()
