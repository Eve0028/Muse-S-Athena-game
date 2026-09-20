"""
NeuroLab app shell.

Owns the single PyGame window and the flow shared by every game: profile/nickname
selection, the two-stage personalised calibration (rest -> focus), the
game-selection menu and a per-game options screen. Once the player picks a game
the shell drives it through the :class:`src.games.base.BaseGame` contract and
returns to the menu afterwards.

Returning players can pick a saved profile to reuse their stored calibration
(skipping calibration entirely); new nicknames are validated and existing names
are detected so the user can load or overwrite that profile.

The shell is decoupled from acquisition: it drives a *focus controller* exposing
``poll()``, ``focus``, ``quality``, ``tilt``, ``last_raw``, ``is_calibrated``,
``set_calibration()`` and ``apply_calibration()`` (see
:mod:`src.focus_controller`).
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pygame

import config
from src import hud, storage
from src.games import GAMES

# App states.
_STATE_PROFILE = "profile"
_STATE_NICK = "nick"
_STATE_CALIB_READY = "calib_ready"
_STATE_CALIB_REST = "calib_rest"
_STATE_CALIB_FOCUS = "calib_focus"
_STATE_MENU = "menu"
_STATE_OPTIONS = "options"
_STATE_GAME = "game"

_CALIB_READY_SECONDS = 5.0


class NeuroApp:
    """
    Top-level application: window, calibration, menu and game hosting.

    :param controller: Focus source (real or simulated).
    :param skip_calibration: If True, skip the in-window calibration.
    :param persistence: If True, ask for a nickname and save calibration/results.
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
        screen = pygame.display.set_mode(
            (config.WINDOW_WIDTH, config.WINDOW_HEIGHT), flags
        )
        pygame.display.set_caption("NeuroLab")
        self.ctx = hud.RenderContext(
            screen=screen,
            font_small=pygame.font.SysFont("consolas", 22),
            font_mid=pygame.font.SysFont("consolas", 30),
            font_big=pygame.font.SysFont("consolas", 56, bold=True),
            background=hud.render_background(
                config.WINDOW_WIDTH, config.WINDOW_HEIGHT
            ),
            width=config.WINDOW_WIDTH,
            height=config.WINDOW_HEIGHT,
        )
        self.clock = pygame.time.Clock()
        self.running = True

        self._nick = "" if persistence else "SIM"
        self._anchors: Tuple[Optional[float], Optional[float]] = (None, None)

        # Profile / nickname state.
        self._users: List[str] = (
            storage.get_users(config.FOCUS_METHOD) if persistence else []
        )
        self._profile_index = 0
        self._nick_msg = ""
        self._nick_exists = False

        # Menu / options / game state.
        self._menu_index = 0
        self._options_index = 0
        self._pending_game = 0
        self._options: Dict[str, object] = {}
        self._game = None

        # Calibration sample buffers.
        self._calib_rest: List[float] = []
        self._calib_focus: List[float] = []

        # Choose the initial state.
        if not persistence or skip_calibration or controller.is_calibrated:
            self.state = _STATE_MENU
        elif self._users:
            self.state = _STATE_PROFILE
        else:
            self.state = _STATE_NICK
        self._phase_start = self._now()

    @staticmethod
    def _now() -> float:
        """
        Return the current time in seconds from PyGame's clock.

        :return: Seconds since PyGame init.
        """
        return pygame.time.get_ticks() / 1000.0

    def _enter_state(self, state: str) -> None:
        """
        Transition to a new state and reset the phase timer.

        :param state: Target state constant.
        """
        self.state = state
        self._phase_start = self._now()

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
                self._enter_state(_STATE_MENU)

    def _is_calibrating(self) -> bool:
        """
        Return whether the app is in any calibration state.

        :return: True during calibration phases.
        """
        return self.state in (
            _STATE_CALIB_READY, _STATE_CALIB_REST, _STATE_CALIB_FOCUS,
        )

    # ------------------------------------------------------------------
    # Event handling
    # ------------------------------------------------------------------
    def _handle_events(self) -> None:
        """
        Process the PyGame event queue and route by state.
        """
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if self.state == _STATE_PROFILE:
                    self._handle_profile_key(event)
                elif self.state == _STATE_NICK:
                    self._handle_nick_key(event)
                elif self.state == _STATE_MENU:
                    self._handle_menu_key(event)
                elif self.state == _STATE_OPTIONS:
                    self._handle_options_key(event)
                elif self.state == _STATE_GAME and self._game is not None:
                    self._game.handle_event(event)
                elif event.key == pygame.K_ESCAPE:
                    self.running = False

    # ------------------------------------------------------------------
    # Profile / nickname
    # ------------------------------------------------------------------
    def _handle_profile_key(self, event) -> None:
        """
        Handle navigation on the profile-selection screen.

        The last row is the "new profile" action; the rest are saved users.

        :param event: A PyGame KEYDOWN event.
        """
        count = len(self._users) + 1  # +1 for the "new profile" row.
        if event.key == pygame.K_ESCAPE:
            self.running = False
        elif event.key in (pygame.K_UP, pygame.K_w):
            self._profile_index = (self._profile_index - 1) % count
        elif event.key in (pygame.K_DOWN, pygame.K_s):
            self._profile_index = (self._profile_index + 1) % count
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self._profile_index >= len(self._users):
                self._nick = ""
                self._nick_msg = ""
                self._nick_exists = False
                self._enter_state(_STATE_NICK)
            else:
                self._load_user(self._users[self._profile_index])

    def _load_user(self, nick: str) -> None:
        """
        Load a saved user's calibration and jump straight to the menu.

        :param nick: Nickname of the saved profile to load.
        """
        record = storage.get_latest_calibration(nick, config.FOCUS_METHOD)
        if record is not None:
            low = float(record["low_anchor"])
            high = float(record["high_anchor"])
            self.controller.set_calibration(low, high)
            self._anchors = (low, high)
        self._nick = nick
        self._enter_state(_STATE_MENU)

    def _handle_nick_key(self, event) -> None:
        """
        Handle text entry and existing-name resolution on the nickname screen.

        :param event: A PyGame KEYDOWN event.
        """
        # When the typed name already exists, offer load/overwrite shortcuts.
        if self._nick_exists:
            if event.key == pygame.K_l:
                self._load_user(self._nick.strip())
                return
            if event.key == pygame.K_o:
                self._nick = self._nick.strip()
                self._enter_state(_STATE_CALIB_READY)
                return
            self._nick_exists = False
            self._nick_msg = ""

        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._submit_nick()
        elif event.key == pygame.K_BACKSPACE:
            self._nick = self._nick[:-1]
            self._nick_msg = ""
        elif event.key == pygame.K_ESCAPE:
            if self._users:
                self._enter_state(_STATE_PROFILE)
            else:
                self.running = False
        elif event.unicode and (
            event.unicode.isalnum() or event.unicode in " _-"
        ):
            if len(self._nick) < storage.MAX_NICK_LEN:
                self._nick += event.unicode
                self._nick_msg = ""

    def _submit_nick(self) -> None:
        """
        Validate the typed nickname and branch to calibration or an info prompt.
        """
        nick = self._nick.strip()
        if not storage.is_valid_nick(nick):
            self._nick_msg = (
                "Invalid name: 1-16 chars, letters/digits/space/_/- only."
            )
            return
        if storage.user_exists(nick, config.FOCUS_METHOD):
            self._nick = nick
            self._nick_exists = True
            self._nick_msg = (
                f"'{nick}' already exists  -  [L] load calibration   "
                f"[O] recalibrate"
            )
            return
        self._nick = nick
        self._enter_state(_STATE_CALIB_READY)

    # ------------------------------------------------------------------
    # Menu / options
    # ------------------------------------------------------------------
    def _handle_menu_key(self, event) -> None:
        """
        Handle navigation on the game-selection menu.

        :param event: A PyGame KEYDOWN event.
        """
        if event.key == pygame.K_ESCAPE:
            self.running = False
        elif event.key in (pygame.K_UP, pygame.K_w):
            self._menu_index = (self._menu_index - 1) % len(GAMES)
        elif event.key in (pygame.K_DOWN, pygame.K_s):
            self._menu_index = (self._menu_index + 1) % len(GAMES)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            self._choose_game(self._menu_index)

    def _choose_game(self, index: int) -> None:
        """
        Show the options screen if the game defines any, else start it.

        :param index: Index into :data:`src.games.GAMES`.
        """
        self._pending_game = index
        options = GAMES[index].OPTIONS
        if options:
            self._options = {opt.key: opt.initial_value() for opt in options}
            self._options_index = 0
            self._enter_state(_STATE_OPTIONS)
        else:
            self._start_game(index, {})

    def _cycle_option(self, opt, delta: int) -> None:
        """
        Change one option's value (toggle a boolean or cycle a choice).

        :param opt: The :class:`GameOption` to change.
        :param delta: Direction for choice cycling (+1 next, -1 previous).
        """
        current = self._options[opt.key]
        if opt.choices:
            index = (opt.choices.index(current) + delta) % len(opt.choices)
            self._options[opt.key] = opt.choices[index]
        else:
            self._options[opt.key] = not current

    def _handle_options_key(self, event) -> None:
        """
        Handle the pre-launch options screen (adjust options, then start).

        :param event: A PyGame KEYDOWN event.
        """
        options = GAMES[self._pending_game].OPTIONS
        opt = options[self._options_index]
        if event.key == pygame.K_ESCAPE:
            self._enter_state(_STATE_MENU)
        elif event.key in (pygame.K_UP, pygame.K_w):
            self._options_index = (self._options_index - 1) % len(options)
        elif event.key in (pygame.K_DOWN, pygame.K_s):
            self._options_index = (self._options_index + 1) % len(options)
        elif event.key in (pygame.K_LEFT, pygame.K_a):
            self._cycle_option(opt, -1)
        elif event.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_SPACE):
            self._cycle_option(opt, +1)
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._start_game(self._pending_game, dict(self._options))

    def _start_game(self, index: int, options: Dict[str, bool]) -> None:
        """
        Instantiate and reset the selected game with the chosen options.

        :param index: Index into :data:`src.games.GAMES`.
        :param options: Chosen option values (key -> bool).
        """
        self._game = GAMES[index](self.ctx)
        self._game.reset(self._nick, config.FOCUS_METHOD, options)
        self._enter_state(_STATE_GAME)

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def _draw_profile(self) -> None:
        """
        Draw the profile-selection screen (saved users + "new profile").
        """
        screen = self.ctx.screen
        cx = self.ctx.width // 2
        title = self.ctx.font_big.render(
            "Select profile", True, config.COLOR_HUD_TEXT
        )
        screen.blit(title, (cx - title.get_width() // 2, 80))
        sub = self.ctx.font_small.render(
            "UP/DOWN choose, ENTER select, ESC quit",
            True, config.COLOR_HUD_TEXT,
        )
        screen.blit(sub, (cx - sub.get_width() // 2, 160))

        rows = self._users + ["[ + New profile ]"]
        y0 = 240
        for i, label in enumerate(rows):
            selected = i == self._profile_index
            color = config.COLOR_FOCUS_BAR if selected else config.COLOR_HUD_TEXT
            prefix = "> " if selected else "  "
            surf = self.ctx.font_mid.render(prefix + label, True, color)
            screen.blit(surf, (cx - 260, y0 + i * 48))

    def _draw_nick(self) -> None:
        """
        Draw the nickname entry screen (with validation/info messages).
        """
        cursor = "_" if int(self._now() * 2) % 2 == 0 else " "
        hud.draw_center_text(
            self.ctx, "Enter nickname",
            "Type your nick, then press ENTER (ESC to go back)",
        )
        box = self.ctx.font_big.render(
            self._nick + cursor, True, config.COLOR_FOCUS_BAR
        )
        self.ctx.screen.blit(
            box,
            (self.ctx.width // 2 - box.get_width() // 2,
             self.ctx.height // 2 + 70),
        )
        if self._nick_msg:
            color = (
                config.COLOR_QUALITY_BAD if not self._nick_exists
                else config.COLOR_HUD_TEXT
            )
            msg = self.ctx.font_small.render(self._nick_msg, True, color)
            self.ctx.screen.blit(
                msg,
                (self.ctx.width // 2 - msg.get_width() // 2,
                 self.ctx.height // 2 + 150),
            )

    def _draw_options(self) -> None:
        """
        Draw the pre-launch options screen for the pending game.
        """
        screen = self.ctx.screen
        cx = self.ctx.width // 2
        game = GAMES[self._pending_game]
        title = self.ctx.font_big.render(game.NAME, True, config.COLOR_HUD_TEXT)
        screen.blit(title, (cx - title.get_width() // 2, 80))
        sub = self.ctx.font_small.render(
            "UP/DOWN choose, LEFT/RIGHT change, ENTER start, ESC back",
            True, config.COLOR_HUD_TEXT,
        )
        screen.blit(sub, (cx - sub.get_width() // 2, 160))

        y0 = 260
        for i, opt in enumerate(game.OPTIONS):
            selected = i == self._options_index
            color = config.COLOR_FOCUS_BAR if selected else config.COLOR_HUD_TEXT
            value = self._options.get(opt.key)
            if opt.choices:
                shown = f"< {value} >"
            else:
                shown = "[x]" if value else "[ ]"
            prefix = "> " if selected else "  "
            surf = self.ctx.font_mid.render(
                f"{prefix}{opt.label}:  {shown}", True, color
            )
            screen.blit(surf, (cx - 320, y0 + i * 56))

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

        hud.draw_center_text(self.ctx, title, instr)
        countdown = self.ctx.font_big.render(
            f"{max(0.0, remaining):3.0f}", True, config.COLOR_FOCUS_BAR
        )
        self.ctx.screen.blit(
            countdown,
            (self.ctx.width // 2 - countdown.get_width() // 2,
             self.ctx.height // 2 + 60),
        )
        hud.draw_focus_bar(self.ctx, focus)
        hud.draw_quality(self.ctx, quality)

    def _draw_menu(self, quality: int) -> None:
        """
        Draw the game-selection menu.

        :param quality: Signal quality 0..100.
        """
        screen = self.ctx.screen
        cx = self.ctx.width // 2
        title = self.ctx.font_big.render("NeuroLab", True, config.COLOR_HUD_TEXT)
        screen.blit(title, (cx - title.get_width() // 2, 80))
        sub = self.ctx.font_small.render(
            "UP/DOWN to choose, ENTER to play, ESC to quit",
            True, config.COLOR_HUD_TEXT,
        )
        screen.blit(sub, (cx - sub.get_width() // 2, 160))

        y0 = 240
        for i, game in enumerate(GAMES):
            selected = i == self._menu_index
            color = config.COLOR_FOCUS_BAR if selected else config.COLOR_HUD_TEXT
            prefix = "> " if selected else "  "
            name = self.ctx.font_mid.render(prefix + game.NAME, True, color)
            screen.blit(name, (cx - 260, y0 + i * 80))
            desc = self.ctx.font_small.render(
                game.DESCRIPTION, True, (150, 158, 180)
            )
            screen.blit(desc, (cx - 260 + 24, y0 + i * 80 + 36))

        hud.draw_quality(self.ctx, quality)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run(self) -> None:
        """
        Run the app until the window is closed.
        """
        while self.running:
            dt = self.clock.tick(config.TARGET_FPS) / 1000.0
            self._handle_events()

            self.controller.poll()
            focus = max(0.0, min(1.0, self.controller.focus))
            quality = self.controller.quality
            tilt = getattr(self.controller, "tilt", 0.0)

            # --- Update ---
            if self._is_calibrating():
                self._update_calibration()
            elif self.state == _STATE_GAME and self._game is not None:
                self._game.update(focus, dt, tilt)
                if self._game.pending_record is not None:
                    if self._persistence:
                        storage.log_result(
                            self._game.LOG_NAME, self._game.pending_record
                        )
                    self._game.pending_record = None
                if self._game.return_to_menu:
                    self._game = None
                    self._enter_state(_STATE_MENU)

            # --- Draw ---
            hud.draw_background(self.ctx)
            if self.state == _STATE_PROFILE:
                self._draw_profile()
            elif self.state == _STATE_NICK:
                self._draw_nick()
            elif self._is_calibrating():
                self._draw_calibration(focus, quality)
            elif self.state == _STATE_MENU:
                self._draw_menu(quality)
            elif self.state == _STATE_OPTIONS:
                self._draw_options()
            elif self.state == _STATE_GAME and self._game is not None:
                self._game.draw(focus, quality)

            pygame.display.flip()

        pygame.quit()
