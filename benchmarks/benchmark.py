"""Mirrored matches: every deck is played once from every seat, so card luck cancels out.

    PYTHONPATH=src python3 benchmarks/benchmark.py
    PYTHONPATH=src python3 benchmarks/benchmark.py --hero godmode --opponent profi --decks 100
    PYTHONPATH=src python3 benchmarks/benchmark.py --players 4

One hero plays against copies of the opponent. Bots: profi, godmode, beginner, naive.
Godmode needs more than a second per match.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import math
import random
import time

from skyjo_bot import (
    BOTS,
    Action,
    GameState,
    Phase,
    apply_action,
    choose_bot_action,
    count_hidden_cards,
    create_game_state,
    get_visible_score,
    start_new_round,
)


def human_action(state: GameState, player_id: str, cheat_sheet: bool, rng) -> Action:
    """Two human ways to play as reference.

    naive:    take 4 or less, put it on the highest open card, otherwise discard and flip.
    beginner: the cheat sheet from the README.
    """
    me = next(i for i, p in enumerate(state.players) if p.id == player_id)
    board = state.players[me].board
    hidden = [s for s in range(12) if not board[s].removed and not board[s].revealed]
    opened = [s for s in range(12) if not board[s].removed and board[s].revealed]

    def column(slot: int) -> list[int]:
        """Other open cards in the same column."""
        return [board[s].value for s in (slot % 4, slot % 4 + 4, slot % 4 + 8) if s != slot and s in opened]

    def has_pair(slot: int) -> bool:
        seen = column(slot)
        return len(seen) == 2 and seen[0] == seen[1] > 0

    if state.phase == Phase.SETUP_FLIP:
        if cheat_sheet:  # 4. two different columns
            hidden = [s for s in hidden if not column(s)]
        return Action("setup_flip", hidden[int(rng() * len(hidden))])
    if state.phase == Phase.MUST_FLIP:
        if cheat_sheet:  # 4. next to a single high card, never next to a pair
            hidden.sort(key=lambda s: (has_pair(s), not (len(column(s)) == 1 and column(s)[0] >= 5)))
        return Action("flip_card", hidden[0])

    choosing = state.phase == Phase.CHOOSE_DRAW
    card = state.discard_top if choosing else state.drawn_card
    loose = [s for s in opened if board[s].value not in column(s)] or opened if cheat_sheet else opened
    if cheat_sheet and state.round_ender_index is None:  # 5. keep what completes the neighbour's pair
        neighbour = state.players[(me + 1) % len(state.players)].board
        seen = [[c.value for c in neighbour[k::4] if c.revealed and not c.removed] for k in range(4)]
        wanted = {v for col in seen for v in col if col.count(v) == 2}
        loose = [s for s in loose if board[s].value not in wanted] or loose
    highest = max(loose, key=lambda s: board[s].value, default=None)
    high = board[highest].value if highest is not None else -9
    free = [s for s in hidden if not has_pair(s)] or hidden
    slot = None

    if not cheat_sheet:
        if card <= 4:
            slot = highest if high > 5 or not hidden else hidden[0]
    elif card > 0 and any(column(s) == [card, card] for s in opened + hidden):
        slot = next(s for s in opened + hidden if column(s) == [card, card])  # 1. triple
    elif state.round_ender_index is not None:  # 7. last turn: only the points count
        slot = free[0] if hidden and card < 5 and high < 5 else highest if card < high else None
    else:
        if card >= 2 and len(hidden) >= 3:  # 2. pairs
            on_open = [s for s in loose if column(s) == [card] and card - 1 <= board[s].value != card]
            on_hidden = [s for s in hidden if column(s) == [card] and card <= 6]
            slot = max(on_open + on_hidden, key=lambda s: board[s].value if s in opened else 5, default=None)
        if slot is None and card <= (2 if choosing else 3):  # 3. low cards
            slot = free[0] if len(hidden) >= 5 or (hidden and high < 5) else highest
        elif slot is None and len(hidden) < 5 and card <= high - 6:  # 4. big savings
            slot = highest
        if len(hidden) == 1:  # 6. close the round only with a clear lead
            limit = min(
                get_visible_score(p.board) + 5 * count_hidden_cards(p.board)
                for i, p in enumerate(state.players)
                if i != me
            ) - 8
            score = get_visible_score(board)
            if slot in hidden and score + card > limit:
                slot = highest if card < high else None
            if slot is None and not choosing and score + 5 > limit:
                slot = highest

    if choosing:
        return Action("draw_deck" if slot is None else "draw_discard")
    if slot is None and state.phase == Phase.DECIDE_DRAWN and hidden:
        return Action("discard_drawn")
    return Action("swap_card", slot if slot is not None else highest)


def act(bot: str, state: GameState, player_id: str, rng) -> Action:
    if bot in BOTS:
        return choose_bot_action(state, player_id, bot, rng)
    return human_action(state, player_id, bot == "beginner", rng)


def play_deck(hero: str, opponent: str, players: int, deck: int) -> tuple[float, float]:
    """Share of wins and average point difference of the hero over all seats."""
    wins = diff = 0.0
    for seat in range(players):
        cards = random.Random(f"deck {deck} round 1").random
        choices = random.Random(f"choices {deck} {seat}").random
        state = create_game_state([{"id": f"p{i}"} for i in range(players)], None, cards)
        while state.phase != Phase.GAME_OVER:
            if state.phase == Phase.ROUND_OVER:
                cards = random.Random(f"deck {deck} round {state.round_number + 1}").random
                start_new_round(state, cards)
                continue
            i = state.active_player_index
            if state.phase == Phase.SETUP_FLIP:
                i = next(k for k, p in enumerate(state.players) if p.setup_flips_done < 2)
            action = act(hero if i == seat else opponent, state, f"p{i}", choices)
            result = apply_action(state, f"p{i}", action, cards)
            assert result["ok"], result["error"]
        scores = [p.total_score for p in state.players]
        if scores[seat] == min(scores):
            wins += 1 / len(state.winners)
        diff += scores[seat] - (sum(scores) - scores[seat]) / (players - 1)
    return wins / players, diff / players


def run(hero: str, opponent: str, players: int, decks: int) -> None:
    start = time.perf_counter()
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(partial(play_deck, hero, opponent, players), range(decks), chunksize=2))
    rates = [w for w, _ in results]
    mean = sum(rates) / decks
    error = 1.96 * math.sqrt(sum((w - mean) ** 2 for w in rates) / max(1, decks - 1) / decks)
    points = sum(d for _, d in results) / decks
    print(
        f"{hero:>8} vs. {opponent:<8} {players} players: {100 * mean:5.1f} % wins ±{100 * error:.1f} "
        f"(equal: {100 / players:.1f}), {points:+.1f} points, {time.perf_counter() - start:.0f} s",
        flush=True,
    )


def main() -> None:
    names = [*BOTS, "beginner", "naive"]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hero", choices=names)
    parser.add_argument("--opponent", choices=names)
    parser.add_argument("--players", type=int, default=2, choices=range(2, 9))
    parser.add_argument("--decks", type=int, default=200)
    args = parser.parse_args()
    if args.hero or args.opponent:
        matchups = [(args.hero or "profi", args.opponent or "profi")]
    else:
        matchups = [("profi", "naive"), ("profi", "beginner"), ("beginner", "naive")]
    for hero, opponent in matchups:
        run(hero, opponent, args.players, args.decks)


if __name__ == "__main__":
    main()
