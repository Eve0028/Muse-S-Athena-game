"""
NeuroRun race game.

The player's runner accelerates with their EEG focus index while an adaptive
"rubber-band" computer opponent keeps the race close. Sustained high focus
triggers a temporary speed boost. Graphics are intentionally simple (solid
shapes over a pre-rendered gradient) so the loop stays comfortably at 60 FPS.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional

import pygame

import config
from src import hud
from src.games.base import BaseGame

# Internal game states.
_STATE_READY = "ready"
_STATE_RACING = "racing"
_STATE_FINISHED = "finished"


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


class RaceGame(BaseGame):
    """
    Focus-driven race against an adaptive rubber-band opponent.
    """

    NAME = "NeuroRun (Race)"
    DESCRIPTION = "Focus to sprint and beat the adaptive CPU opponent."
    LOG_NAME = "race"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        h = config.WINDOW_HEIGHT
        self.player = Runner("YOU", config.COLOR_PLAYER, lane_y=int(h * 0.55))
        self.opponent = Runner("CPU", config.COLOR_OPPONENT, lane_y=int(h * 0.72))

        self.state = _STATE_READY
        self.winner = ""
        self.last_stats: Dict[str, float] = {}

        # Sustained-focus boost tracking.
        self._boost_timer = 0.0
        self._boost_active = False

        # Per-race statistics.
        self._race_start = 0.0
        self._focus_sum = 0.0
        self._focus_count = 0
        self._focus_min = 1.0
        self._focus_max = 0.0
        self._boost_time = 0.0

        # On-screen scaling.
        self._px_per_m = 5.0
        self._anchor_x = int(config.WINDOW_WIDTH * 0.68)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def reset(self, nick: str, method: str,
              options: Optional[Dict[str, bool]] = None) -> None:
        """
        Return to the pre-race ready screen.

        :param nick: Player nickname.
        :param method: Focus method in use.
        :param options: Unused (the race has no pre-launch options).
        """
        super().reset(nick, method, options)
        self.state = _STATE_READY
        self.last_stats = {}

    def _start_race(self) -> None:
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

        self._race_start = self._now()
        self._focus_sum = 0.0
        self._focus_count = 0
        self._focus_min = 1.0
        self._focus_max = 0.0
        self._boost_time = 0.0

        self.state = _STATE_RACING

    @staticmethod
    def _now() -> float:
        """
        Return the current time in seconds from PyGame's clock.

        :return: Seconds since PyGame init.
        """
        return pygame.time.get_ticks() / 1000.0

    def handle_event(self, event) -> None:
        """
        Handle keyboard input for the race screens.

        :param event: A PyGame event.
        """
        if self.handle_common_event(event) or event.type != pygame.KEYDOWN:
            return
        if event.key == pygame.K_SPACE and self.state == _STATE_READY:
            self._start_race()
        elif event.key == pygame.K_r and self.state == _STATE_FINISHED:
            self.state = _STATE_READY

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------
    def update(self, focus: float, dt: float, tilt: float = 0.0) -> None:
        """
        Advance the race while in the racing state.

        :param focus: Current focus index in [0, 1].
        :param dt: Delta time in seconds.
        :param tilt: Unused (the race is not steered by head tilt).
        """
        # pylint: disable=unused-argument
        if self.state != _STATE_RACING:
            return
        self._update_player(focus, dt)
        self._update_opponent(dt)
        self._check_finish()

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

        self._focus_sum += focus
        self._focus_count += 1
        self._focus_min = min(self._focus_min, focus)
        self._focus_max = max(self._focus_max, focus)
        if self._boost_active:
            self._boost_time += dt

    def _update_opponent(self, dt: float) -> None:
        """
        Update the adaptive rubber-band opponent.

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
        Compute race statistics and queue a CSV record for the shell.
        """
        race_time = max(1e-6, self._now() - self._race_start)
        mean_focus = (
            self._focus_sum / self._focus_count if self._focus_count else 0.0
        )
        boost_pct = self._boost_time / race_time * 100.0
        self.last_stats = {
            "time_s": race_time,
            "mean_focus": mean_focus,
            "min_focus": self._focus_min,
            "max_focus": self._focus_max,
            "boost_pct": boost_pct,
        }
        self.pending_record = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "nick": self.nick,
            "winner": self.winner,
            "time_s": round(race_time, 2),
            "mean_focus": round(mean_focus, 4),
            "min_focus": round(self._focus_min, 4),
            "max_focus": round(self._focus_max, 4),
            "boost_pct": round(boost_pct, 1),
            "method": self.method,
        }

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def draw(self, focus: float, quality: int) -> None:
        """
        Render the track, HUD and any overlay for the current state.

        :param focus: Current focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
        self._draw_track()
        self._draw_progress_bar()
        self._draw_hud(focus, quality)
        if self.state == _STATE_READY:
            hud.draw_center_text(
                self.ctx, "NeuroRun",
                "Focus to run. SPACE to race, ESC for menu.",
            )
        elif self.state == _STATE_FINISHED:
            hud.draw_center_text(self.ctx, self.winner, "R to race again, ESC for menu.")
            self._draw_results()

    def _draw_runner(self, runner: Runner, screen_x: int) -> None:
        """
        Draw a simple animated stick-runner at the given screen position.

        :param runner: The runner to draw.
        :param screen_x: Horizontal screen position in pixels.
        """
        screen = self.ctx.screen
        y = runner.lane_y
        pygame.draw.rect(
            screen, runner.color, (screen_x - 6, y - 34, 12, 30), border_radius=4,
        )
        pygame.draw.circle(screen, runner.color, (screen_x, y - 44), 9)
        swing = math.sin(runner.phase) * 12
        pygame.draw.line(screen, runner.color,
                         (screen_x, y - 6), (screen_x - swing, y + 14), 4)
        pygame.draw.line(screen, runner.color,
                         (screen_x, y - 6), (screen_x + swing, y + 14), 4)

    def _draw_track(self) -> None:
        """
        Draw ground, parallax speed lines and both runners.
        """
        screen = self.ctx.screen
        h = self.ctx.height
        w = self.ctx.width
        camera = max(self.player.distance, self.opponent.distance)

        pygame.draw.rect(screen, config.COLOR_GROUND,
                         (0, int(h * 0.78), w, h - int(h * 0.78)))

        spacing = 120
        offset = int((camera * self._px_per_m) % spacing)
        for i in range(-1, w // spacing + 2):
            x = i * spacing - offset
            pygame.draw.line(screen, (60, 66, 96),
                             (x, int(h * 0.80)), (x + 40, int(h * 0.80)), 3)

        for runner in (self.player, self.opponent):
            screen_x = self._anchor_x - int((camera - runner.distance) * self._px_per_m)
            screen_x = max(50, screen_x)
            self._draw_runner(runner, screen_x)

    def _draw_progress_bar(self) -> None:
        """
        Draw the top race-progress bar with both racers' positions.
        """
        screen = self.ctx.screen
        w = self.ctx.width
        bar_x, bar_y, bar_w, bar_h = 40, 30, w - 80, 16
        pygame.draw.rect(screen, (25, 28, 44),
                         (bar_x, bar_y, bar_w, bar_h), border_radius=8)
        for runner in (self.player, self.opponent):
            frac = min(1.0, runner.distance / config.RACE_DISTANCE)
            marker_x = bar_x + int(frac * bar_w)
            pygame.draw.circle(screen, runner.color,
                               (marker_x, bar_y + bar_h // 2), 9)
        pygame.draw.rect(screen, (230, 230, 230),
                         (bar_x + bar_w - 3, bar_y - 6, 6, bar_h + 12))

    def _draw_hud(self, focus: float, quality: int) -> None:
        """
        Draw the race HUD: focus bar, signal quality and distances.

        :param focus: Current focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
        hud.draw_focus_bar(self.ctx, focus, "BOOST!" if self._boost_active else "")
        hud.draw_quality(self.ctx, quality)
        dist_text = self.ctx.font_small.render(
            f"YOU {self.player.distance:5.0f}m   CPU {self.opponent.distance:5.0f}m"
            f"   /  {config.RACE_DISTANCE:.0f}m",
            True, config.COLOR_HUD_TEXT,
        )
        self.ctx.screen.blit(dist_text, (40, self.ctx.height - 40))

    def _draw_results(self) -> None:
        """
        Draw the post-race statistics beneath the winner banner.
        """
        s = self.last_stats
        hud.draw_stat_lines(self.ctx, hud.basic_stat_lines(s) + [
            f"range: {s['min_focus'] * 100:3.0f}% - {s['max_focus'] * 100:3.0f}%",
            f"time in boost: {s['boost_pct']:4.0f}%",
        ])
