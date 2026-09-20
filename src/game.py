"""
NeuroRun game (PyGame).

A minimalist 2D race: the player's runner accelerates with their EEG focus
index while an adaptive "rubber-band" computer opponent keeps the race close.
Graphics are intentionally simple (solid shapes + a pre-rendered gradient) so the
loop stays comfortably at 60 FPS.

The game is decoupled from EEG: it only needs two callables, ``focus_fn`` (returns
the current focus in ``[0, 1]``) and ``quality_fn`` (returns 0..100 signal
quality). This keeps acquisition and rendering cleanly separated.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import pygame

import config

# Game states.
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


class NeuroRunGame:
    """
    Main game object: owns the PyGame window, the race state and rendering.

    :param focus_fn: Callable returning the current focus index in [0, 1].
    :param quality_fn: Callable returning signal quality in 0..100.
    """

    def __init__(
        self,
        focus_fn: Callable[[], float],
        quality_fn: Callable[[], int],
    ) -> None:
        self._focus_fn = focus_fn
        self._quality_fn = quality_fn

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
        self.state = _STATE_READY
        self.winner: str = ""

        h = config.WINDOW_HEIGHT
        self.player = Runner("YOU", config.COLOR_PLAYER, lane_y=int(h * 0.55))
        self.opponent = Runner("CPU", config.COLOR_OPPONENT, lane_y=int(h * 0.72))

        # Sustained-focus boost tracking.
        self._boost_timer = 0.0
        self._boost_active = False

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

    # ------------------------------------------------------------------
    # Simulation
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
        # Smooth acceleration towards the target speed.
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
            self.state = _STATE_FINISHED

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
        # Body.
        pygame.draw.rect(
            self.screen, runner.color, (screen_x - 6, y - 34, 12, 30),
            border_radius=4,
        )
        # Head.
        pygame.draw.circle(self.screen, runner.color, (screen_x, y - 44), 9)
        # Legs (animated).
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

        # Ground band.
        pygame.draw.rect(self.screen, config.COLOR_GROUND,
                         (0, int(h * 0.78), w, h - int(h * 0.78)))

        # Parallax speed markers scrolling with the camera.
        spacing = 120
        offset = int((camera * self._px_per_m) % spacing)
        for i in range(-1, w // spacing + 2):
            x = i * spacing - offset
            pygame.draw.line(self.screen, (60, 66, 96),
                             (x, int(h * 0.80)), (x + 40, int(h * 0.80)), 3)

        # Runners: leader anchored right, trailing one behind (clamped).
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
        # Finish flag.
        pygame.draw.rect(self.screen, (230, 230, 230),
                         (bar_x + bar_w - 3, bar_y - 6, 6, bar_h + 12))

    def _draw_hud(self, focus: float, quality: int) -> None:
        """
        Draw the focus bar, signal quality and speeds.

        :param focus: Current focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
        # Focus bar (left).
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

        # Signal quality (right).
        q_color = config.COLOR_QUALITY_GOOD if quality >= 50 else config.COLOR_QUALITY_BAD
        q_text = self.font.render(f"signal {quality:3d}%", True, q_color)
        self.screen.blit(q_text, (config.WINDOW_WIDTH - q_text.get_width() - 40, 70))

        # Distances.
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
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_SPACE and self.state == _STATE_READY:
                    self._reset_race()
                elif event.key == pygame.K_r and self.state == _STATE_FINISHED:
                    self.state = _STATE_READY

    def run(self) -> None:
        """
        Run the game until the window is closed.
        """
        while self.running:
            dt = self.clock.tick(config.TARGET_FPS) / 1000.0
            self._handle_events()

            focus = max(0.0, min(1.0, self._focus_fn()))
            quality = self._quality_fn()

            if self.state == _STATE_RACING:
                self._update_player(focus, dt)
                self._update_opponent(dt)
                self._check_finish()

            # --- Draw ---
            self.screen.blit(self._bg, (0, 0))
            self._draw_track()
            self._draw_progress_bar()
            self._draw_hud(focus, quality)

            if self.state == _STATE_READY:
                self._draw_center_text("NeuroRun",
                                       "Focus to run. Press SPACE to race the CPU.")
            elif self.state == _STATE_FINISHED:
                self._draw_center_text(self.winner, "Press R to race again.")

            pygame.display.flip()

        pygame.quit()
