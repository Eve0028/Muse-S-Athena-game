"""
Game registry.

Lists the playable games shown in the selection menu. Add a new game by
importing its class and appending it to :data:`GAMES`.
"""

from __future__ import annotations

from typing import List, Type

from src.games.base import BaseGame
from src.games.race import RaceGame
from src.games.telekinesis import TelekinesisGame

#: Ordered list of game classes offered in the menu.
GAMES: List[Type[BaseGame]] = [RaceGame, TelekinesisGame]
