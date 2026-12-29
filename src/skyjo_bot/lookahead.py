"""Godmode's lookahead: how good is a board for my next one or two turns?

Opponents are ignored here, their influence is already part of the Profi rules.
"""

from __future__ import annotations

from .board import (
    BY_COLUMN,
    DECK,
    DECK_SIZE,
    HIDDEN,
    OTHERS,
    REMOVED,
    fill_priority,
    flip_priority,
)


def _put(board: tuple[int, ...], slot: int, card: int) -> tuple[tuple[int, ...], float]:
    """Board after placing ``card`` and the extra points of a completed column."""
    out = list(board)
    out[slot] = card
    a, b = OTHERS[slot]
    if out[a] == card and out[b] == card:
        out[slot] = out[a] = out[b] = REMOVED
        return tuple(out), 3 * card - 2 if card < 0 else 3 * card
    return tuple(out), 0


class Lookahead:
    """Created anew for every decision, remembers boards it has already evaluated."""

    def __init__(self, board: list[int], weight: float, second_turn: float, hidden_value: float) -> None:
        self.board = tuple(board)
        self.weight = weight
        self.second_turn = second_turn
        self.hidden_value = hidden_value
        self._one: dict[tuple[int, ...], float] = {}
        self._future: dict[tuple[int, ...], float] = {}
        self.base = self.future(self.board)
        self.flip_bonus = self._flip_bonus()

    def swap_bonus(self, slot: int, card: int) -> float:
        return self.weight * (self.future(_put(self.board, slot, card)[0]) - self.base)

    def _flip_bonus(self) -> float:
        """Average over all cards that may turn up when flipping the best hidden card."""
        if HIDDEN not in self.board:
            return 0.0
        slot = self._best_flip(self.board)
        total = 0.0
        for card, count in DECK:
            after, triple = _put(self.board, slot, card)
            total += count * (triple + self.weight * (self.future(after) - self.base))
        return total / DECK_SIZE

    @staticmethod
    def _best_flip(board: tuple[int, ...]) -> int:
        return max((s for s in BY_COLUMN if board[s] == HIDDEN), key=lambda s: flip_priority(board, s))

    def future(self, board: tuple[int, ...]) -> float:
        value = self._future.get(board)
        if value is None:
            if HIDDEN not in board:
                value = 0.0
            elif self.second_turn > 0:
                value = self._two_turns(board)
            else:
                value = self._one_turn(board)
            self._future[board] = value
        return value

    def _one_turn(self, board: tuple[int, ...]) -> float:
        """Average gain of one own turn, over all 15 card values."""
        value = self._one.get(board)
        if value is None:
            value = self._one[board] = self._compute_one_turn(board)
        return value

    def _compute_one_turn(self, board: tuple[int, ...]) -> float:
        hidden = board.count(HIDDEN)
        if hidden == 0:
            return 0.0
        highest = max((v for v in board if v < HIDDEN), default=None)
        triple_gain: dict[int, float] = {}  # card -> gain if it completes a column
        singles: set[int] = set()  # high cards that are alone in their column
        for c in range(4):
            col = (board[c], board[c + 4], board[c + 8])
            if col[0] == REMOVED:
                continue
            seen = [v for v in col if v != HIDDEN]
            if len(seen) == 1:
                if seen[0] >= 5:
                    singles.add(seen[0])
            elif len(seen) >= 2:
                pair = seen[0] if seen[0] in seen[1:] else seen[1] if seen[1] == seen[-1] and len(seen) == 3 else None
                if pair is not None and pair > 0:
                    third = self.hidden_value if len(seen) == 2 else next(v for v in seen if v != pair)
                    triple_gain[pair] = max(triple_gain.get(pair, -99.0), third + 2 * pair)

        tempo = min(1.0, (hidden + 1) / 5)
        replaced = self.hidden_value if highest is None else max(highest, self.hidden_value)
        total = 0.0
        for card, count in DECK:
            gain = max(replaced - card, triple_gain.get(card, -99.0))
            if card in singles:
                gain = max(gain, highest - card + 0.55 * card * tempo)
            if gain > 0:
                total += count * gain
        return total / DECK_SIZE

    def _two_turns(self, board: tuple[int, ...]) -> float:
        """Average gain of the next turn plus a share of the turn after it."""
        flip_slot = self._best_flip(board)
        flip = 0.0
        for card, count in DECK:
            after, triple = _put(board, flip_slot, card)
            flip += count * (triple + self.second_turn * self._one_turn(after))
        flip /= DECK_SIZE

        general, by_card = self._candidate_slots(board)
        total = 0.0
        for card, count in DECK:
            best = flip
            for slot in general | by_card.get(card, set()):
                old = self.hidden_value if board[slot] == HIDDEN else board[slot]
                after, triple = _put(board, slot, card)
                best = max(best, old - card + triple + self.second_turn * self._one_turn(after))
            total += count * best
        return total / DECK_SIZE

    @staticmethod
    def _candidate_slots(board: tuple[int, ...]) -> tuple[set[int], dict[int, set[int]]]:
        """Slots worth trying: for any card, and only for cards that complete or build a pair."""
        opened = [s for s in BY_COLUMN if board[s] < HIDDEN]
        hidden = [s for s in BY_COLUMN if board[s] == HIDDEN]
        general: set[int] = set()
        if opened:
            general.add(max(opened, key=lambda s: board[s]))
        loose = [s for s in opened if board[s] < 5 or all(board[o] != board[s] for o in OTHERS[s])]
        if loose:
            general.add(max(loose, key=lambda s: board[s]))
        if hidden:
            general.add(max(hidden, key=lambda s: fill_priority(board, s)))

        completes: dict[int, int] = {}
        builds: dict[int, int] = {}
        for slot in BY_COLUMN:
            if board[slot] == REMOVED:
                continue
            a, b = (board[i] for i in OTHERS[slot])
            if a < HIDDEN and a == b:
                completes[a] = slot
            if board[slot] < HIDDEN and (a == HIDDEN) != (b == HIDDEN):
                other = b if a == HIDDEN else a
                if other >= 5 and other != board[slot]:
                    builds[other] = slot
        by_card: dict[int, set[int]] = {}
        for slots in (completes, builds):
            for card, slot in slots.items():
                by_card.setdefault(card, set()).add(slot)
        return general, by_card
