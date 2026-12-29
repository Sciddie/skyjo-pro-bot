"""Two Skyjo bots: Profi and Godmode.

Profi scores every possible move with a handful of rules plus learned corrections (see
``knowledge.py``) and compares it with the average result of the unknown deck card. It looks
exactly one move ahead.

Godmode is Profi plus a small bonus for boards that are good for its own next turns. The learned
corrections already contain that knowledge, so it is weaker than Profi and only kept for comparison.

Both only use public information (see ``board.py``) and are deterministic, apart from the two
random start cards.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import inf, sqrt
import random
from typing import Callable, Optional, Sequence, Union

from .board import (
    DECK,
    DECK_SIZE,
    HIDDEN,
    OTHERS,
    REMOVED,
    fill_priority,
    hidden_count,
    open_neighbours,
    public_view,
    visible_score,
)
from .engine import DECK_EXPECTED_VALUE, Action, GameState, Phase
from .final_turn import TIE, FinalTurn
from .knowledge import discard_bonus, feed_bonus, flip_value, place_bonus
from .lookahead import Lookahead


@dataclass(frozen=True)
class BotConfig:
    """All values are in points of the round score, unless noted otherwise."""

    name: str

    # What a hidden card counts while the round is open (the real average is 5.07)
    hidden_value: float

    # Early on, open cards above the cap hardly count, they get replaced anyway
    high_card_cap: float
    high_card_discount: float  # share of the excess that is ignored, 0..1
    high_card_span: float  # full discount from this many hidden cards (+1) on

    # Tempo: bonus for discarding and flipping while 2 or more cards are hidden
    flip_bonus: float
    flip_span: float

    # Pairs in a column
    pair_build: float  # building a pair of 5+, per point of the card
    pair_break: float  # destroying a pair of 5+, per point of the card
    small_pair_bonus: float  # building a pair of 2 to 4
    pair_third_slot: float  # chance per hidden card that the pair becomes a triple
    negative_triple_penalty: float  # on top of the negative points that vanish

    # Cards the next player would like to have
    feed_scale: float
    feed_minus_two: float
    feed_zero: float  # -1 and 0
    feed_one: float
    feed_pair_rate: float  # card completes the next player's pair, per point of the card
    feed_pair_max: float

    # Closing the round with the last hidden card
    close_scale: float
    close_opponent_drop: float  # points opponents save on their last turn
    close_opponent_drop_hidden: float  # the same per hidden card of the opponent
    close_safe_margin: float
    close_max_penalty: float
    close_cushion: float  # per opponent with 3+ players
    close_risk_base: float  # probability of being doubled at equal scores
    close_flip_extra: float  # closing by a blind flip is riskier than by a known card
    close_cost: float
    bust_penalty: float  # doubling would end the match
    comeback_penalty: float  # closing would lose the match
    safe_close_bonus: float  # closing would win the match
    draw_margin_last: float  # with 1 hidden card, drawing keeps more options than the discard pile

    table: str  # learned corrections: "duo" or "multi"

    # Godmode only
    lookahead: float = 0.0  # weight of the own next turn
    lookahead_second: float = 0.0  # share of the turn after that


PROFI_2P = BotConfig(
    name="Profi",
    hidden_value=4.71,
    high_card_cap=4.55,
    high_card_discount=0.99,
    high_card_span=6.76,
    flip_bonus=2.48,
    flip_span=1.05,
    pair_build=0.72,
    pair_break=1.23,
    small_pair_bonus=3.51,
    pair_third_slot=0.23,
    negative_triple_penalty=6.22,
    feed_scale=2.61,
    feed_minus_two=2.46,
    feed_zero=2.61,
    feed_one=1.44,
    feed_pair_rate=1.2,
    feed_pair_max=11.5,
    close_scale=0.73,
    close_opponent_drop=6.49,
    close_opponent_drop_hidden=0.43,
    close_safe_margin=9.01,
    close_max_penalty=22.63,
    close_cushion=-0.42,
    close_risk_base=0.55,
    close_flip_extra=4.12,
    close_cost=-0.62,
    bust_penalty=4.45,
    comeback_penalty=2.39,
    safe_close_bonus=-0.14,
    draw_margin_last=1.63,
    table="duo",
)

PROFI_MULTI = BotConfig(
    name="Profi",
    hidden_value=4.02,
    high_card_cap=4.03,
    high_card_discount=1.0,
    high_card_span=6.56,
    flip_bonus=2.38,
    flip_span=1.08,
    pair_build=0.84,
    pair_break=2.04,
    small_pair_bonus=4.19,
    pair_third_slot=0.53,
    negative_triple_penalty=5.65,
    feed_scale=2.61,
    feed_minus_two=3.35,
    feed_zero=3.57,
    feed_one=1.47,
    feed_pair_rate=0.71,
    feed_pair_max=10.92,
    close_scale=2.72,
    close_opponent_drop=3.64,
    close_opponent_drop_hidden=0.15,
    close_safe_margin=14.95,
    close_max_penalty=27.35,
    close_cushion=-0.27,
    close_risk_base=0.55,
    close_flip_extra=1.56,
    close_cost=-2.82,
    bust_penalty=16.66,
    comeback_penalty=0.97,
    safe_close_bonus=-0.13,
    draw_margin_last=1.92,
    table="multi",
)

GODMODE_2P = replace(PROFI_2P, name="Godmode", lookahead=0.1, lookahead_second=0.4)
GODMODE_MULTI = replace(PROFI_MULTI, name="Godmode", lookahead=0.2, lookahead_second=0.4)

BOTS = {"profi": (PROFI_2P, PROFI_MULTI), "godmode": (GODMODE_2P, GODMODE_MULTI)}


def get_bot_config(bot: Union[str, BotConfig], num_players: int = 2) -> BotConfig:
    """Values for ``"profi"`` or ``"godmode"`` at a table with ``num_players`` players."""
    if isinstance(bot, BotConfig):
        return bot
    if bot not in BOTS:
        raise ValueError(f"Unknown bot {bot!r}, choose one of: {', '.join(BOTS)}")
    return BOTS[bot][num_players > 2]


def choose_bot_action(
    state: GameState,
    player_id: str,
    bot: Union[str, BotConfig] = "profi",
    rng: Callable[[], float] = random.random,
) -> Optional[Action]:
    """Best action for ``player_id``, or None if there is nothing to do.

    Works on the full state as well as on ``sanitize_state_for_player(state)``.
    """
    index = next((i for i, p in enumerate(state.players) if p.id == player_id), None)
    if index is None:
        return None
    player = state.players[index]
    boards = [public_view(p.board) for p in state.players]
    board = boards[index]

    if state.phase == Phase.SETUP_FLIP:
        return _start_card(board, rng)
    if state.phase == Phase.MUST_FLIP:
        return Action("flip_card", _flip_slot(board, get_bot_config(bot, len(state.players)).table))
    if state.phase not in (Phase.CHOOSE_DRAW, Phase.PLACE_DISCARD, Phase.DECIDE_DRAWN):
        return None

    top = state.discard_top
    if state.phase == Phase.CHOOSE_DRAW and top is None:
        return Action("draw_deck")

    if state.round_ender_index is not None:
        final = FinalTurn(board, visible_score(boards[state.round_ender_index]), len(boards))
        if state.phase == Phase.CHOOSE_DRAW:
            return Action("draw_discard" if final.takes_discard(top) else "draw_deck")
        slot = final.swap_slot(state.drawn_card, may_discard=state.phase == Phase.DECIDE_DRAWN)
        return Action("discard_drawn") if slot is None else Action("swap_card", slot)

    turn = _Turn(state, index, boards, get_bot_config(bot, len(state.players)))
    if state.phase == Phase.CHOOSE_DRAW:
        # At least a tiny gain, otherwise two bots could pass the same card back and forth
        needed = max(0.05, turn.deck_value()) + (turn.cfg.draw_margin_last if turn.hidden == 1 else 0.0)
        value, slot = turn.best_swap(top)
        takes = value > needed and (turn.hidden > 1 or turn.improves(slot, top))
        return Action("draw_discard" if takes else "draw_deck")
    value, slot = turn.best_swap(state.drawn_card)
    if state.phase == Phase.DECIDE_DRAWN and value <= turn.discard_value(state.drawn_card):
        return Action("discard_drawn")
    return Action("swap_card", slot)


def _start_card(board: Sequence[int], rng: Callable[[], float]) -> Optional[Action]:
    """Random start cards in two different columns."""
    hidden = [s for s in range(12) if board[s] == HIDDEN]
    if not hidden:
        return None
    if len(hidden) == 11:
        used = next(s for s in range(12) if board[s] != HIDDEN) % 4
        hidden = [s for s in hidden if s % 4 != used]
    return Action("setup_flip", hidden[int(rng() * len(hidden))])


def _flip_slot(board: Sequence[int], table: str) -> int:
    hidden = hidden_count(board)
    best, best_slot = -inf, -1
    for slot in range(12):
        if board[slot] == HIDDEN:
            a, b = (board[i] for i in OTHERS[slot])
            value = flip_value(table, hidden, a, b)
            if value > best + TIE:
                best, best_slot = value, slot
    return best_slot


class _Turn:
    """One turn while the round is still open."""

    def __init__(self, state: GameState, index: int, boards: list[list[int]], cfg: BotConfig) -> None:
        self.cfg = cfg
        self.board = boards[index]
        self.next_board = boards[(index + 1) % len(boards)]
        self.hidden = hidden = hidden_count(self.board)
        # Per slot: open neighbours, and all neighbours in ascending order. The same for all 15 cards.
        self.columns = [
            (open_neighbours(self.board, s), *sorted(self.board[i] for i in OTHERS[s])) for s in range(12)
        ]
        self.feed_costs: dict[int, float] = {}
        self.discount = 0.0
        self.flip_bonus = 0.0
        if hidden >= 2:
            self.discount = cfg.high_card_discount * min(1.0, (hidden - 1) / cfg.high_card_span)
            self.flip_bonus = cfg.flip_bonus * min(1.0, (hidden - 1) / cfg.flip_span)
        self.pair_tempo = min(1.0, (hidden + 1) / 5)  # pairs need time to become triples
        self.third_slot = min(0.7, 1 - (1 - cfg.pair_third_slot) ** hidden)
        self.closing = _Closing(state, index, boards, cfg) if hidden == 1 else None
        self.lookahead = None
        if cfg.lookahead > 0:
            self.lookahead = Lookahead(self.board, cfg.lookahead, cfg.lookahead_second, cfg.hidden_value)

    def deck_value(self) -> float:
        """Average value of drawing an unknown card."""
        total = 0.0
        for card, count in DECK:
            total += count * max(self.best_swap(card)[0], self.discard_value(card))
        return total / DECK_SIZE

    def discard_value(self, card: int) -> float:
        """Value of discarding ``card`` and flipping a hidden one."""
        if self.hidden == 0:
            return -inf
        value = 0.0
        if self.closing:
            value -= self.closing.risk(self.closing.visible + DECK_EXPECTED_VALUE + self.cfg.close_flip_extra)
        value += self.flip_bonus
        if self.lookahead:
            value += self.lookahead.flip_bonus
        value -= self.feed_cost(card)
        return value + discard_bonus(self.cfg.table, self.hidden, card)

    def best_swap(self, card: int) -> tuple[float, int]:
        """Best slot for ``card`` and its value."""
        best, best_slot, best_priority = -inf, -1, 0
        for slot in range(12):
            if self.board[slot] == REMOVED:
                continue
            value = self.swap_value(slot, card)
            priority = fill_priority(self.board, slot) if self.board[slot] == HIDDEN else 0
            if value > best + TIE or (abs(value - best) <= TIE and priority > best_priority):
                best, best_slot, best_priority = value, slot, priority
        return best, best_slot

    def improves(self, slot: int, card: int) -> bool:
        """False if ``card`` would only be passed on: two waiting players could do that forever."""
        old = self.board[slot]
        return old == HIDDEN or old > card or all(self.board[i] == card for i in OTHERS[slot])

    def swap_value(self, slot: int, card: int) -> float:
        cfg = self.cfg
        old = self.board[slot]
        is_hidden = old == HIDDEN
        column, low, high = self.columns[slot]
        pair = column[0] if len(column) == 2 and column[0] == column[1] else None
        completes = pair == card

        if is_hidden:
            value = cfg.hidden_value - card
        else:
            value = self._weight(old) - self._weight(card)

        if completes:
            if card > 0:
                value += 3 * card
            elif card < 0:
                value += 3 * card - cfg.negative_triple_penalty
        else:
            if not is_hidden and pair is not None and pair >= 5 and value > 0:
                value *= 1 - self.third_slot  # this card will probably vanish with the pair
            if not is_hidden and old >= 5 and old in column:
                value -= cfg.pair_break * old * self.pair_tempo
            if len(column) == 1 and column[0] == card:
                if card >= 5:
                    if not is_hidden:
                        value += cfg.pair_build * card * self.pair_tempo
                elif card >= 2:
                    value += cfg.small_pair_bonus

        if self.hidden:
            value += place_bonus(cfg.table, self.hidden, old, low, high, card)
        if self.lookahead:
            value += self.lookahead.swap_bonus(slot, card)
        if is_hidden and self.closing:
            final = self.closing.visible - 2 * card if completes else self.closing.visible + card
            value -= self.closing.risk(final)
        if not is_hidden and not completes:
            value -= self.feed_cost(old)
        return value

    def _weight(self, card: int) -> float:
        """High open cards count less while many cards are still hidden."""
        cap = self.cfg.high_card_cap
        if self.discount <= 0 or card <= cap:
            return card
        return cap + (card - cap) * (1 - self.discount)

    def feed_cost(self, card: int) -> float:
        """What it costs to leave ``card`` to the next player."""
        cost = self.feed_costs.get(card)
        if cost is None:
            matches = max(self.next_board[c::4].count(card) for c in range(4))
            cost = self.cfg.feed_scale * self.feed_penalty(card) - feed_bonus(self.cfg.table, card, matches)
            self.feed_costs[card] = cost
        return cost

    def feed_penalty(self, card: int) -> float:
        """How much the next player likes to find ``card`` on the discard pile."""
        cfg = self.cfg
        penalty = 0.0
        if card == -2:
            penalty = cfg.feed_minus_two
        elif card <= 0:
            penalty = cfg.feed_zero
        elif card == 1:
            penalty = cfg.feed_one
        elif card >= 4:
            for c in range(4):
                if self.next_board[c::4].count(card) == 2:
                    return min(cfg.feed_pair_max, card * cfg.feed_pair_rate)
        return penalty


class _Closing:
    """Risk of closing the round: whoever closes without the lowest score is doubled."""

    def __init__(self, state: GameState, index: int, boards: list[list[int]], cfg: BotConfig) -> None:
        settings = state.settings
        self.cfg = cfg
        self.visible = visible_score(boards[index])
        self.my_total = state.players[index].total_score
        self.by_points = settings.end_mode == "points"
        self.target = settings.target_points
        self.lowest_opponent = inf
        self.lowest_opponent_total = inf
        decides_match = not self.by_points and state.round_number >= settings.target_rounds
        for i, board in enumerate(boards):
            if i == index:
                continue
            hidden = hidden_count(board)
            expected = visible_score(board) + hidden * DECK_EXPECTED_VALUE - cfg.close_opponent_drop
            expected -= cfg.close_opponent_drop_hidden * hidden
            cushion = cfg.close_cushion * sqrt(hidden + 1) if len(boards) > 2 else 0.0
            total = state.players[i].total_score + expected
            self.lowest_opponent = min(self.lowest_opponent, expected - cushion)
            self.lowest_opponent_total = min(self.lowest_opponent_total, total)
            if self.by_points and total >= self.target - 5:
                decides_match = True
        self.decides_match = decides_match
        self.max_penalty = cfg.close_max_penalty
        turns_per_round = state.turn_counter / max(1, state.round_number)
        if turns_per_round > 140:  # never stall forever
            self.max_penalty = max(0.0, self.max_penalty - (turns_per_round - 140) * 0.3)

    def risk(self, final: float) -> float:
        cfg = self.cfg
        penalty, doubled = cfg.close_cost, 0.0
        if final > 0:
            margin = self.lowest_opponent - final
            doubled = max(0.0, min(0.95, cfg.close_risk_base - margin / (cfg.close_safe_margin * 2)))
            penalty += doubled * final
            if self.by_points and self.my_total + final * 2 >= self.target and doubled > 0.15:
                penalty += cfg.bust_penalty * doubled
        if self.decides_match:
            my_total = self.my_total + final + doubled * final
            if my_total > self.lowest_opponent_total + 2.5:
                penalty += cfg.comeback_penalty
            elif my_total < self.lowest_opponent_total - 2.0 and doubled < 0.25:
                penalty -= cfg.safe_close_bonus
        return min(self.max_penalty, penalty) * cfg.close_scale
