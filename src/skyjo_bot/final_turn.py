"""Exact solution of the last turn of a round (somebody else has already closed it).

Nothing comes after this turn, so there is nothing to estimate. Two things count:

* the expected own score, and
* the chance to end at or below the player who closed the round, because that doubles
  their score.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Optional, Sequence

from .board import DECK, DECK_COUNT, DECK_SIZE, HIDDEN, REMOVED
from .engine import DECK_EXPECTED_VALUE

TIE = 1e-9


@lru_cache(maxsize=None)
def _sum_distribution(cards: int) -> dict[int, float]:
    """Probability of every possible sum of ``cards`` unknown cards."""
    if cards == 0:
        return {0: 1.0}
    out: dict[int, float] = {}
    for total, p in _sum_distribution(cards - 1).items():
        for value, count in DECK:
            out[total + value] = out.get(total + value, 0.0) + p * count / DECK_SIZE
    return out


@lru_cache(maxsize=None)
def _sum_at_most(cards: int, limit: int) -> float:
    if limit < -2 * cards:
        return 0.0
    if limit >= 12 * cards:
        return 1.0
    return sum(p for total, p in _sum_distribution(cards).items() if total <= limit)


def _score_at_most(free: int, pairs: tuple[int, ...], limit: int) -> float:
    """P(hidden part of the board <= limit).

    ``free`` hidden cards simply count. A column with a pair of ``v`` and one hidden card
    vanishes completely if that card is another ``v``.
    """
    if not pairs:
        return _sum_at_most(free, limit)
    v, rest = pairs[-1], pairs[:-1]
    p = DECK_COUNT[v] / DECK_SIZE
    return _score_at_most(free + 1, rest, limit) + p * (
        _score_at_most(free, rest, limit + 2 * v) - _score_at_most(free, rest, limit - v)
    )


class FinalTurn:
    def __init__(self, board: Sequence[int], closer_score: int, num_players: int) -> None:
        self.board = list(board)
        self.closer_score = closer_score
        # Doubling the closer helps against one of several opponents
        self.doubling = closer_score / (num_players - 1) if closer_score > 0 else 0.0

    def value(self) -> float:
        """Value of the current board if the round ended now (higher is better)."""
        base = free = 0
        pairs: list[int] = []
        for c in range(4):
            col = (self.board[c], self.board[c + 4], self.board[c + 8])
            if col[0] == REMOVED:
                continue
            seen = [v for v in col if v != HIDDEN]
            if len(seen) == 3 and seen[0] == seen[1] == seen[2]:
                continue
            base += sum(seen)
            if len(seen) == 2 and seen[0] == seen[1]:
                pairs.append(seen[0])
            else:
                free += 3 - len(seen)

        expected = base + (free + len(pairs)) * DECK_EXPECTED_VALUE
        for v in pairs:
            expected -= (3 * v * DECK_COUNT[v]) / DECK_SIZE
        if self.doubling == 0:
            return -expected
        return self.doubling * _score_at_most(free, tuple(pairs), self.closer_score - base) - expected

    def best_swap(self, card: int) -> tuple[float, int]:
        best, best_slot = float("-inf"), -1
        for slot in range(12):
            old = self.board[slot]
            if old == REMOVED:
                continue
            self.board[slot] = card
            value = self.value()
            self.board[slot] = old
            if value > best + TIE:
                best, best_slot = value, slot
        return best, best_slot

    def discard_value(self) -> float:
        """Discarding and flipping changes nothing on average."""
        return self.value() if HIDDEN in self.board else float("-inf")

    def takes_discard(self, top: int) -> bool:
        keep = self.discard_value()
        deck = sum(count / DECK_SIZE * max(keep, self.best_swap(card)[0]) for card, count in DECK)
        return self.best_swap(top)[0] > deck + TIE

    def swap_slot(self, card: int, may_discard: bool) -> Optional[int]:
        """Slot for ``card``, or None if discarding it is at least as good."""
        value, slot = self.best_swap(card)
        if may_discard and self.discard_value() >= value - TIE:
            return None
        return slot
