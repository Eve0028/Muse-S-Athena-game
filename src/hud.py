"""
Shared rendering context and HUD helpers.

Groups the PyGame surface and fonts used by every screen into a single
:class:`RenderContext` and provides small drawing primitives (gradient
background, focus bar, signal-quality readout, centred titles) reused by the
app shell and all games.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

import pygame

import config


@dataclass
class RenderContext:
    """
    Bundle of the shared rendering resources handed to every screen and game.

    :param screen: Target PyGame surface.
    :param font_small: Small font (HUD text).
    :param font_mid: Medium font (labels, countdowns).
    :param font_big: Large bold font (titles).
    :param background: Pre-rendered gradient background surface.
    :param width: Window width in pixels.
    :param height: Window height in pixels.
    """

    screen: pygame.Surface
    font_small: pygame.font.Font
    font_mid: pygame.font.Font
    font_big: pygame.font.Font
    background: pygame.Surface
    width: int
    height: int


def render_background(width: int, height: int) -> pygame.Surface:
    """
    Pre-render the vertical gradient sky once for cheap per-frame blits.

    :param width: Surface width in pixels.
    :param height: Surface height in pixels.
    :return: A surface of the requested size.
    """
    surf = pygame.Surface((width, height))
    top = config.COLOR_BG_TOP
    bottom = config.COLOR_BG_BOTTOM
    for y in range(height):
        t = y / height
        color = (
            int(top[0] + (bottom[0] - top[0]) * t),
            int(top[1] + (bottom[1] - top[1]) * t),
            int(top[2] + (bottom[2] - top[2]) * t),
        )
        pygame.draw.line(surf, color, (0, y), (width, y))
    return surf


def draw_background(ctx: RenderContext) -> None:
    """
    Blit the pre-rendered gradient background.

    :param ctx: Shared rendering context.
    """
    ctx.screen.blit(ctx.background, (0, 0))


def draw_focus_bar(ctx: RenderContext, focus: float, extra: str = "") -> None:
    """
    Draw the focus bar (top-left) with an optional trailing label.

    :param ctx: Shared rendering context.
    :param focus: Current focus index in [0, 1].
    :param extra: Optional text appended after the percentage (e.g. "BOOST!").
    """
    bx, by, bw, bh = 40, 70, 260, 22
    pygame.draw.rect(ctx.screen, (25, 28, 44), (bx, by, bw, bh), border_radius=6)
    pygame.draw.rect(
        ctx.screen, config.COLOR_FOCUS_BAR,
        (bx, by, int(bw * max(0.0, min(1.0, focus))), bh), border_radius=6,
    )
    label = f"FOCUS {focus * 100:3.0f}%"
    if extra:
        label += f"  {extra}"
    ctx.screen.blit(
        ctx.font_small.render(label, True, config.COLOR_HUD_TEXT),
        (bx + 6, by + bh + 4),
    )


def draw_quality(ctx: RenderContext, quality: int) -> None:
    """
    Draw the signal-quality readout (top-right).

    :param ctx: Shared rendering context.
    :param quality: Signal quality 0..100.
    """
    color = config.COLOR_QUALITY_GOOD if quality >= 50 else config.COLOR_QUALITY_BAD
    text = ctx.font_small.render(f"signal {quality:3d}%", True, color)
    ctx.screen.blit(text, (ctx.width - text.get_width() - 40, 70))


def basic_stat_lines(stats) -> List[str]:
    """
    Build the time + mean-focus lines common to every game's result screen.

    :param stats: Mapping with ``time_s`` and ``mean_focus`` keys.
    :return: List of formatted stat lines.
    """
    return [
        f"time: {stats['time_s']:5.1f} s",
        f"mean focus: {stats['mean_focus'] * 100:4.0f}%",
    ]


def draw_stat_lines(ctx: RenderContext, lines, y_offset: int = 60) -> None:
    """
    Draw a block of centred statistic lines below the screen centre.

    :param ctx: Shared rendering context.
    :param lines: Iterable of pre-formatted text lines.
    :param y_offset: Vertical offset from the screen centre, in pixels.
    """
    cx = ctx.width // 2
    y0 = ctx.height // 2 + y_offset
    for i, line in enumerate(lines):
        surf = ctx.font_small.render(line, True, config.COLOR_HUD_TEXT)
        ctx.screen.blit(surf, (cx - surf.get_width() // 2, y0 + i * 28))


def draw_center_text(ctx: RenderContext, title: str, subtitle: str) -> None:
    """
    Draw a large centred title with a smaller subtitle beneath it.

    :param ctx: Shared rendering context.
    :param title: Main heading text.
    :param subtitle: Secondary instruction text.
    """
    t = ctx.font_big.render(title, True, config.COLOR_HUD_TEXT)
    s = ctx.font_small.render(subtitle, True, config.COLOR_HUD_TEXT)
    cx = ctx.width // 2
    cy = ctx.height // 2
    ctx.screen.blit(t, (cx - t.get_width() // 2, cy - 60))
    ctx.screen.blit(s, (cx - s.get_width() // 2, cy + 10))
