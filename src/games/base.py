"""
Common game interface.

Every playable mode subclasses :class:`BaseGame`. The app shell (see
:mod:`src.app`) owns the window, nickname entry and calibration, then drives the
selected game through this small contract: :meth:`reset`, :meth:`handle_event`,
:meth:`update` and :meth:`draw`. Games receive the already-computed focus index
each frame, so they never touch the acquisition layer directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

import pygame

from src.hud import RenderContext


@dataclass
class GameOption:
    """
    A pre-launch option shown on the options screen.

    Two kinds are supported:

    * **toggle** - a boolean checkbox (``choices`` is ``None``); the value passed
      to the game is a ``bool``.
    * **choice** - a cycle through ``choices`` (e.g. difficulty levels); the value
      passed to the game is the selected string.

    :param key: Identifier passed to the game in the options mapping.
    :param label: Human-readable label shown on the options screen.
    :param default: Initial state for a boolean toggle.
    :param choices: Ordered choice labels; when set, this is a choice option.
    :param default_index: Index of the initially selected choice.
    """

    key: str
    label: str
    default: bool = False
    choices: Optional[List[str]] = None
    default_index: int = 0

    def initial_value(self):
        """
        Return the option's initial value (a bool toggle or a choice string).

        :return: ``choices[default_index]`` for a choice option, else ``default``.
        """
        if self.choices:
            return self.choices[self.default_index]
        return self.default


class BaseGame:
    """
    Base class for focus-driven games hosted by the app shell.

    Subclasses should override :data:`NAME`, :data:`DESCRIPTION`,
    :data:`LOG_NAME`, optionally :data:`OPTIONS`, and the lifecycle methods.

    :param ctx: Shared rendering context (surface + fonts + background).
    """

    #: Human-readable name shown in the game-selection menu.
    NAME: str = "Game"
    #: One-line description shown in the menu.
    DESCRIPTION: str = ""
    #: Basename used for the per-game results CSV.
    LOG_NAME: str = "game"
    #: Pre-launch toggles shown on the options screen (empty = start directly).
    OPTIONS: List[GameOption] = []

    def __init__(self, ctx: RenderContext) -> None:
        self.ctx = ctx
        self.nick: str = ""
        self.method: str = ""
        self.options: Dict[str, bool] = {}
        #: Set True by the game to ask the shell to return to the menu.
        self.return_to_menu: bool = False
        #: Full CSV record to persist once, or None. The shell logs and clears it.
        self.pending_record: Optional[Dict] = None

    def reset(self, nick: str, method: str,
              options: Optional[Dict[str, bool]] = None) -> None:
        """
        Prepare a fresh session of the game.

        :param nick: Player nickname (for result logging).
        :param method: Focus method in use ("mlmodel" or "ratio").
        :param options: Chosen pre-launch option values (key -> bool).
        """
        self.nick = nick
        self.method = method
        self.options = dict(options) if options else {}
        self.return_to_menu = False
        self.pending_record = None

    def handle_common_event(self, event) -> bool:
        """
        Handle events shared by all games (ESC returns to the menu).

        :param event: A PyGame event.
        :return: True if the event was consumed here.
        """
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.return_to_menu = True
            return True
        return False

    def handle_event(self, event) -> None:
        """
        Handle a single PyGame event.

        :param event: A PyGame event (typically KEYDOWN).
        """

    def update(self, focus: float, dt: float, tilt: float = 0.0) -> None:
        """
        Advance the game simulation by one frame.

        :param focus: Current focus index in [0, 1].
        :param dt: Delta time in seconds.
        :param tilt: Head-tilt value in [-1, 1] (left/right), 0 if unused.
        """

    def draw(self, focus: float, quality: int) -> None:
        """
        Render the current frame (background is already blitted by the shell).

        :param focus: Current focus index in [0, 1].
        :param quality: Signal quality 0..100.
        """
