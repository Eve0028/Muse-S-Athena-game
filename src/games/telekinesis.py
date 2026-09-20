"""
Telekinesis game.

A "direct prefrontal navigation" mode: the player levitates an orb purely with
their EEG focus index. Higher focus lifts the orb; when focus drops the orb sinks
under a gentle pull. The goal is to raise the orb into a target ring near the top
of the screen and hold it there long enough (a cumulative timer that decays while
the orb is outside the ring), rewarding a stable, sustained flow state.

With the optional IMU head-tilt steering enabled the ring is offset sideways and
the player must also tilt their head to move the orb horizontally into it, adding
a second, motion-based control axis on top of the focus-driven height.

The orb's glowing aura scales with focus for immediate visual feedback, echoing
the "resource & power scaling" idea from the design notes.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import pygame

import config
from src import hud
from src.games.base import BaseGame, GameOption

# Internal game states.
_STATE_READY = "ready"
_STATE_LIFTING = "lifting"
_STATE_FINISHED = "finished"

_HORIZONTAL_MARGIN = 40


@dataclass(frozen=True)
class _Level:
    """
    A telekinesis difficulty level bundling the mechanics it enables.

    Higher levels add axes (IMU steering, a moving ring) and a longer hold, but
    compensate with a larger ring and gentler motion so the combination stays
    fair rather than punishing.

    :param name: Display name (also the option choice label).
    :param hold: Cumulative seconds inside the ring required to win.
    :param tol: Vertical ring half-height in pixels (larger = easier).
    :param x_tol: Horizontal ring half-width in pixels (IMU levels).
    :param imu: Whether head-tilt horizontal steering is enabled.
    :param moving: Whether the ring drifts during the round.
    :param amp_f: Vertical drift amplitude in focus units (moving levels).
    :param spd_y: Vertical drift speed in rad/s (moving levels).
    :param amp_x: Horizontal drift amplitude as a fraction of width (IMU+moving).
    :param spd_x: Horizontal drift speed in rad/s (IMU+moving).
    """

    name: str
    hold: float
    tol: int
    x_tol: int
    imu: bool
    moving: bool
    amp_f: float = 0.0
    spd_y: float = 0.0
    amp_x: float = 0.0
    spd_x: float = 0.0


# Progressive difficulty: up/down only -> longer hold -> steering -> moving ->
# the full combination (kept achievable via a bigger ring and gentler drift).
_LEVELS: List[_Level] = [
    _Level("1 - Novice", hold=2.5, tol=90, x_tol=130, imu=False, moving=False),
    _Level("2 - Steady", hold=4.0, tol=70, x_tol=120, imu=False, moving=False),
    _Level("3 - Steer", hold=4.0, tol=70, x_tol=125, imu=True, moving=False),
    _Level("4 - Drift", hold=4.5, tol=80, x_tol=120, imu=False, moving=True,
           amp_f=0.10, spd_y=0.7),
    _Level("5 - Master", hold=5.5, tol=95, x_tol=140, imu=True, moving=True,
           amp_f=0.08, spd_y=0.6, amp_x=0.12, spd_x=0.5),
]


class TelekinesisGame(BaseGame):
    """
    Lift an orb with your mind and hold it inside the target ring.
    """

    NAME = "Telekinesis"
    DESCRIPTION = "Focus to levitate the orb into the ring and hold it steady."
    LOG_NAME = "telekinesis"
    OPTIONS = [
        GameOption("level", "Difficulty",
                   choices=[lv.name for lv in _LEVELS], default_index=0),
    ]

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        h = self.ctx.height
        self._ground_y = h * config.TK_GROUND_FRAC
        self._top_reach = self._ground_y - h * config.TK_LIFT_RANGE_FRAC
        self._center_x = self.ctx.width // 2

        # Target state (randomised per round; oscillated when the level moves).
        self._move_t = 0.0
        self._target_focus = config.TK_TARGET_FOCUS_MAX
        self._orb_x = float(self._center_x)
        self._base_x = float(self._center_x)
        self._target_x = float(self._center_x)
        self._apply_level(_LEVELS[0])
        self._base_y = self._focus_to_y(self._target_focus)
        self._target_y = self._base_y

        self.state = _STATE_READY
        self._orb_y = self._ground_y
        self._hold = 0.0
        self._elapsed = 0.0
        self._success = False
        self.last_stats: Dict[str, float] = {}

        # Focus statistics for the current round.
        self._focus_sum = 0.0
        self._focus_count = 0
        self._focus_max = 0.0

        # Decorative background particles (starfield-like drift).
        self._particles: List[Tuple[int, int, int]] = [
            (random.randint(0, self.ctx.width),
             random.randint(0, self.ctx.height),
             random.randint(1, 3))
            for _ in range(60)
        ]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    @staticmethod
    def _level_by_name(name: Optional[str]) -> _Level:
        """
        Resolve a level name to a :class:`_Level` (falling back to the easiest).

        :param name: Level name from the options mapping, or None.
        :return: The matching level, or the first level if not found.
        """
        for level in _LEVELS:
            if level.name == name:
                return level
        return _LEVELS[0]

    def _level_index(self) -> int:
        """
        Return the index of the active level within :data:`_LEVELS`.

        :return: Zero-based level index.
        """
        return _LEVELS.index(self._level)

    def _has_next_level(self) -> bool:
        """
        Report whether a harder level follows the active one.

        :return: True if the active level is not the last.
        """
        return self._level_index() < len(_LEVELS) - 1

    def _apply_level(self, level: _Level) -> None:
        """
        Copy a level's mechanics into the active per-round parameters.

        :param level: The level to apply.
        """
        self._level = level
        self._imu = level.imu
        self._moving = level.moving
        self._hold_target = level.hold
        self._tol = level.tol
        self._x_tol = level.x_tol
        self._move_focus_amp = level.amp_f
        self._move_speed_y = level.spd_y
        self._move_amp_x = level.amp_x
        self._move_speed_x = level.spd_x

    def _focus_to_y(self, focus_level: float) -> float:
        """
        Map a required focus level to the ring's vertical position.

        :param focus_level: Focus in [0, 1] needed to reach the height.
        :return: Vertical position in pixels.
        """
        return self._ground_y - focus_level * (self._ground_y - self._top_reach)

    def _randomize_target(self) -> None:
        """
        Pick a fresh, always-reachable random ring position for a new round.
        """
        self._move_t = 0.0
        self._target_focus = random.uniform(
            config.TK_TARGET_FOCUS_MIN, config.TK_TARGET_FOCUS_MAX
        )
        self._base_y = self._focus_to_y(self._target_focus)
        if self._imu:
            margin = _HORIZONTAL_MARGIN + self._x_tol
            self._base_x = random.uniform(margin, self.ctx.width - margin)
        else:
            self._base_x = float(self._center_x)
        self._target_y = self._base_y
        self._target_x = self._base_x

    def _advance_moving_target(self, dt: float) -> None:
        """
        Oscillate the ring around its base position (moving-target option).

        Vertical motion modulates the required focus level (so it works without
        the IMU); horizontal motion is added only when steering is enabled.

        :param dt: Delta time in seconds.
        """
        self._move_t += dt
        level = (
            self._target_focus
            + math.sin(self._move_t * self._move_speed_y) * self._move_focus_amp
        )
        self._target_y = self._focus_to_y(min(0.96, max(0.4, level)))
        if self._imu:
            amp = self.ctx.width * self._move_amp_x
            x = self._base_x + math.sin(self._move_t * self._move_speed_x) * amp
            self._target_x = min(
                self.ctx.width - _HORIZONTAL_MARGIN,
                max(_HORIZONTAL_MARGIN, x),
            )

    def reset(self, nick: str, method: str,
              options: Optional[Dict[str, bool]] = None) -> None:
        """
        Return to the ready screen with a grounded orb and a fresh ring.

        :param nick: Player nickname.
        :param method: Focus method in use.
        :param options: Chosen options; ``level`` selects the difficulty, which
            bundles the hold time, ring size, IMU steering and moving target.
        """
        super().reset(nick, method, options)
        self._apply_level(self._level_by_name(self.options.get("level")))
        self.state = _STATE_READY
        self._orb_y = self._ground_y
        self._orb_x = float(self._center_x)
        self._randomize_target()
        self._hold = 0.0
        self._elapsed = 0.0
        self._success = False
        self.last_stats = {}

    def _start(self) -> None:
        """
        Begin a fresh levitation round with a newly randomised ring.
        """
        self._orb_y = self._ground_y
        self._orb_x = float(self._center_x)
        self._randomize_target()
        self._hold = 0.0
        self._elapsed = 0.0
        self._success = False
        self._focus_sum = 0.0
        self._focus_count = 0
        self._focus_max = 0.0
        self.state = _STATE_LIFTING

    def handle_event(self, event) -> None:
        """
        Handle keyboard input for the telekinesis screens.

        :param event: A PyGame event.
        """
        if self.handle_common_event(event) or event.type != pygame.KEYDOWN:
            return
        if event.key == pygame.K_SPACE and self.state == _STATE_READY:
            self._start()
        elif (event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
              and self.state == _STATE_FINISHED
              and self._success and self._has_next_level()):
            # Smoothly progress to the next level and begin it right away.
            self._apply_level(_LEVELS[self._level_index() + 1])
            self._start()
        elif event.key == pygame.K_r and self.state == _STATE_FINISHED:
            self.state = _STATE_READY
            self._orb_y = self._ground_y
            self._orb_x = float(self._center_x)
            self._randomize_target()

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------
    def _is_in_ring(self) -> bool:
        """
        Report whether the orb is currently inside the target ring.

        :return: True if within vertical tolerance (and horizontal too when
            IMU steering is enabled).
        """
        if abs(self._orb_y - self._target_y) > self._tol:
            return False
        if self._imu and abs(self._orb_x - self._target_x) > self._x_tol:
            return False
        return True

    def update(self, focus: float, dt: float, tilt: float = 0.0) -> None:
        """
        Ease the orb toward the focus-driven height (and tilt-driven x) and
        track how long it stays inside the ring.

        :param focus: Current focus index in [0, 1].
        :param dt: Delta time in seconds.
        :param tilt: Head-tilt value in [-1, 1]; only used when IMU steering is on.
        """
        if self.state != _STATE_LIFTING:
            return

        # Drift the ring while the round is live (moving-target option).
        if self._moving:
            self._advance_moving_target(dt)

        # Focus maps to a target height between the ground and the top reach.
        target_y = self._focus_to_y(focus)
        follow = min(1.0, dt * config.TK_RESPONSE)
        self._orb_y += (target_y - self._orb_y) * follow

        # Head tilt drives horizontal motion when steering is enabled.
        if self._imu:
            self._orb_x += tilt * config.TK_TILT_SPEED * dt
            self._orb_x = min(
                self.ctx.width - _HORIZONTAL_MARGIN,
                max(_HORIZONTAL_MARGIN, self._orb_x),
            )

        # Accumulate hold time inside the ring; decay slowly when outside.
        if self._is_in_ring():
            self._hold += dt
        else:
            self._hold = max(0.0, self._hold - dt * config.TK_HOLD_DECAY)

        self._elapsed += dt
        self._focus_sum += focus
        self._focus_count += 1
        self._focus_max = max(self._focus_max, focus)

        if self._hold >= self._hold_target:
            self._success = True
            self._finish()
        elif config.TK_TIME_LIMIT > 0.0 and self._elapsed >= config.TK_TIME_LIMIT:
            self._success = False
            self._finish()

    def _finish(self) -> None:
        """
        Finalise the round: compute stats and queue a CSV record.
        """
        mean_focus = (
            self._focus_sum / self._focus_count if self._focus_count else 0.0
        )
        self.last_stats = {
            "time_s": self._elapsed,
            "mean_focus": mean_focus,
            "max_focus": self._focus_max,
            "success": self._success,
        }
        self.pending_record = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "nick": self.nick,
            "level": self._level.name,
            "success": int(self._success),
            "imu": int(self._imu),
            "moving": int(self._moving),
            "time_s": round(self._elapsed, 2),
            "mean_focus": round(mean_focus, 4),
            "max_focus": round(self._focus_max, 4),
            "method": self.method,
        }
        self.state = _STATE_FINISHED

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def draw(self, focus: float, quality: int) -> None:
        """
        Render the particle field, target ring, orb and HUD.

        :param focus: Current focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
        self._draw_particles()
        self._draw_ground()
        self._draw_target()
        self._draw_orb(focus)
        self._draw_hud(focus, quality)

        if self.state == _STATE_READY:
            hints = []
            if self._imu:
                hints.append("Tilt your head to aim.")
            if self._moving:
                hints.append("The ring will move.")
            extra = (" " + " ".join(hints)) if hints else ""
            hud.draw_center_text(
                self.ctx, "Telekinesis",
                f"Focus to lift the orb.{extra} SPACE to begin, ESC for menu.",
            )
        elif self.state == _STATE_FINISHED:
            if self._success and self._has_next_level():
                nxt = _LEVELS[self._level_index() + 1].name
                title, subtitle = (
                    "STABILISED!",
                    f"ENTER: next level ({nxt})    R: retry    ESC: menu",
                )
            elif self._success:
                title, subtitle = (
                    "TOP LEVEL CLEARED!", "R to try again, ESC for menu.",
                )
            else:
                title, subtitle = "LOST FOCUS", "R to try again, ESC for menu."
            hud.draw_center_text(self.ctx, title, subtitle)
            self._draw_results()

    def _draw_particles(self) -> None:
        """
        Draw the drifting decorative background particles.
        """
        for x, y, r in self._particles:
            pygame.draw.circle(self.ctx.screen, (70, 78, 120), (x, y), r)

    def _draw_ground(self) -> None:
        """
        Draw the ground line the orb rests on.
        """
        pygame.draw.rect(
            self.ctx.screen, config.COLOR_GROUND,
            (0, int(self._ground_y), self.ctx.width,
             self.ctx.height - int(self._ground_y)),
        )

    def _draw_target(self) -> None:
        """
        Draw the target ring the orb must be held inside.
        """
        screen = self.ctx.screen
        tol = self._tol
        color = config.COLOR_TK_TARGET if self._is_in_ring() else (90, 110, 130)
        width = self._x_tol * 2 if self._imu else 180
        rect = pygame.Rect(0, 0, width, tol * 2)
        rect.center = (int(self._target_x), int(self._target_y))
        pygame.draw.ellipse(screen, color, rect, 3)

    def _draw_orb(self, focus: float) -> None:
        """
        Draw the orb with a focus-scaled glowing aura.

        :param focus: Current focus index in [0, 1].
        """
        screen = self.ctx.screen
        cx, cy = int(self._orb_x), int(self._orb_y)
        aura = int(24 + focus * 60)

        glow = pygame.Surface((aura * 2, aura * 2), pygame.SRCALPHA)
        alpha = int(60 + focus * 120)
        pygame.draw.circle(glow, (*config.COLOR_TK_AURA, alpha), (aura, aura), aura)
        screen.blit(glow, (cx - aura, cy - aura))

        pygame.draw.circle(screen, config.COLOR_TK_ORB, (cx, cy), 22)
        pygame.draw.circle(screen, (235, 238, 245), (cx, cy), 22, 2)

    def _draw_hud(self, focus: float, quality: int) -> None:
        """
        Draw the focus bar, signal quality and hold-progress bar.

        :param focus: Current focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
        hud.draw_focus_bar(self.ctx, focus)
        hud.draw_quality(self.ctx, quality)

        # Hold-progress bar (bottom).
        frac = min(1.0, self._hold / self._hold_target)
        bx, bw, bh = 40, 260, 22
        by = self.ctx.height - 50
        pygame.draw.rect(self.ctx.screen, (25, 28, 44), (bx, by, bw, bh),
                         border_radius=6)
        pygame.draw.rect(self.ctx.screen, config.COLOR_TK_TARGET,
                         (bx, by, int(bw * frac), bh), border_radius=6)
        label = f"HOLD {self._hold:4.1f}/{self._hold_target:.0f}s   {self._level.name}"
        self.ctx.screen.blit(
            self.ctx.font_small.render(label, True, config.COLOR_HUD_TEXT),
            (bx + 6, by - 26),
        )

    def _draw_results(self) -> None:
        """
        Draw the post-round statistics beneath the banner.
        """
        s = self.last_stats
        hud.draw_stat_lines(self.ctx, hud.basic_stat_lines(s) + [
            f"peak focus: {s['max_focus'] * 100:4.0f}%",
        ])
