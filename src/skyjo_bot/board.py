"""What a player can legally see of a board, as a plain list of 12 numbers.

Every decision of the bots is made on this view. Values of face-down cards never enter it,
so the bots cannot peek, not even by accident.
"""

from __future__ import annotations

from typing import Sequence

from .engine import CARD_DISTRIBUTION, CardCell

HIDDEN = 99
REMOVED = 100

DECK = CARD_DISTRIBUTION  # (value, count) for -2..12
DECK_COUNT = dict(CARD_DISTRIBUTION)
DECK_SIZE = 150

# Slots column by column: 0, 4, 8, 1, 5, 9, ...
BY_COLUMN = tuple(col + row for col in range(4) for row in (0, 4, 8))
OTHERS = tuple(tuple(i for i in (s % 4, s % 4 + 4, s % 4 + 8) if i != s) for s in range(12))


def public_view(cells: Sequence[CardCell]) -> list[int]:
    return [REMOVED if c.removed else c.value if c.revealed else HIDDEN for c in cells]


def is_open(value: int) -> bool:
    return value < HIDDEN


def hidden_count(board: Sequence[int]) -> int:
    return board.count(HIDDEN)


def visible_score(board: Sequence[int]) -> int:
    return sum(v for v in board if v < HIDDEN)


def open_neighbours(board: Sequence[int], slot: int) -> list[int]:
    """Open cards in the same column as ``slot``."""
    return [board[i] for i in OTHERS[slot] if board[i] < HIDDEN]


def fill_priority(board: Sequence[int], slot: int) -> int:
    """Which hidden slot to cover when several are worth the same (higher is better)."""
    seen = open_neighbours(board, slot)
    if len(seen) == 2 and seen[0] == seen[1]:
        if seen[0] < 0:
            return 1000  # break up a negative pair before it becomes a triple
        if seen[0] > 0:
            return -1000  # the free slot of a pair is far too valuable
        return 100
    if len(seen) == 0:
        return 300
    if len(seen) == 2:
        return 150
    if seen[0] >= 5:
        return -100  # keep the chance for a pair
    return 20 if seen[0] < 0 else 50


def flip_priority(board: Sequence[int], slot: int) -> int:
    """Which hidden card to turn over (higher is better)."""
    seen = open_neighbours(board, slot)
    if len(seen) == 2 and seen[0] == seen[1]:
        if seen[0] > 0:
            return 200 + seen[0] * 10  # free shot at a triple
        return -1000 if seen[0] < 0 else 30
    if len(seen) == 1 and seen[0] >= 5:
        return 100 + seen[0]
    if len(seen) == 0:
        return 60
    if len(seen) == 1 and seen[0] >= 0:
        return 40
    return 20 if len(seen) == 2 else 10
