"""Tests for the Skyjo engine and both bots."""

from __future__ import annotations

import copy
import itertools
import random
import unittest

from skyjo_bot import (
    CARD_DISTRIBUTION,
    GODMODE_2P,
    GODMODE_MULTI,
    PROFI_2P,
    PROFI_MULTI,
    TOTAL_DECK_CARDS,
    Action,
    CardCell,
    Phase,
    apply_action,
    choose_bot_action,
    create_deck,
    create_game_state,
    get_bot_config,
    sanitize_state_for_player,
    start_new_round,
)
from skyjo_bot.final_turn import FinalTurn

H = None  # hidden card in the boards below


def make_state(phase, mine, other=None, drawn=None, top=5, closer=None):
    """Two players, boards given row by row."""
    state = create_game_state([{"id": "me"}, {"id": "opp"}], rng=random.Random(1).random)
    state.phase = phase
    state.drawn_card = drawn
    state.discard_pile = [top]
    state.round_ender_index = closer
    for player, board in zip(state.players, (mine, other or [H] * 12)):
        player.setup_flips_done = 2
        player.board = [CardCell(value=6 if v is H else v, revealed=v is not H) for v in board]
    return state


def play(bots, seed, target_points=100):
    rng = random.Random(seed).random
    state = create_game_state([{"id": f"p{i}"} for i in range(len(bots))], {"target_points": target_points}, rng)
    for _ in range(20000):
        if state.phase == Phase.GAME_OVER:
            return [p.total_score for p in state.players]
        if state.phase == Phase.ROUND_OVER:
            start_new_round(state, rng)
            continue
        i = state.active_player_index
        if state.phase == Phase.SETUP_FLIP:
            i = next(k for k, p in enumerate(state.players) if p.setup_flips_done < 2)
        action = choose_bot_action(state, f"p{i}", bots[i], rng)
        assert apply_action(state, f"p{i}", action, rng)["ok"]
    raise AssertionError("match does not end")


class TestEngine(unittest.TestCase):
    def test_official_150_card_deck(self) -> None:
        deck = create_deck(random.Random(42).random)
        self.assertEqual(len(deck), TOTAL_DECK_CARDS)
        for val, expected in CARD_DISTRIBUTION:
            self.assertEqual(deck.count(val), expected)

    def test_triple_discard_ordering(self) -> None:
        state = create_game_state(
            [{"id": "p1", "name": "A"}, {"id": "p2", "name": "B"}],
            {"end_mode": "points", "target_points": 100},
            random.Random(1).random,
        )
        state.phase = Phase.CHOOSE_DRAW
        state.active_player_index = 0
        state.players[0].setup_flips_done = 2
        state.players[1].setup_flips_done = 2
        for i in range(12):
            state.players[0].board[i] = CardCell(value=(i // 4) + 1, revealed=(i not in (8, 11)))
        state.players[0].board[0] = CardCell(value=9, revealed=True)
        state.players[0].board[4] = CardCell(value=9, revealed=True)
        state.players[0].board[8] = CardCell(value=5, revealed=False)
        state.discard_pile = [9]

        self.assertTrue(apply_action(state, "p1", Action("draw_discard"))["ok"])
        self.assertTrue(apply_action(state, "p1", Action("swap_card", 8))["ok"])

        for idx in (0, 4, 8):
            self.assertTrue(state.players[0].board[idx].removed)
        self.assertEqual(state.discard_pile[-4:], [5, 9, 9, 9])

    def test_doubling_rule_positive_vs_negative(self) -> None:
        # Positive tie -> ender MUST double
        s1 = create_game_state([{"id": "p1"}, {"id": "p2"}], rng=random.Random(2).random)
        s1.phase = Phase.MUST_FLIP
        s1.active_player_index = 0
        vals10 = [1, 1, 1, 1, 2, 2, 1, 1, 0, 0, 0, 0]
        for p in s1.players:
            p.board = [CardCell(value=v, revealed=(i != 11)) for i, v in enumerate(vals10)]
        self.assertTrue(apply_action(s1, "p1", Action("flip_card", 11))["ok"])
        s1.deck.append(12)
        self.assertTrue(apply_action(s1, "p2", Action("draw_deck"))["ok"])
        self.assertTrue(apply_action(s1, "p2", Action("discard_drawn"))["ok"])
        self.assertTrue(apply_action(s1, "p2", Action("flip_card", 11))["ok"])
        self.assertEqual(s1.phase, Phase.ROUND_OVER)
        self.assertTrue(s1.players[0].last_round_doubled)
        self.assertEqual(s1.players[0].last_round_score, 20)

        # Negative score -> NEVER double
        s2 = create_game_state([{"id": "p1"}, {"id": "p2"}], rng=random.Random(3).random)
        s2.phase = Phase.MUST_FLIP
        s2.active_player_index = 0
        s2.players[0].board = [CardCell(value=(-2 if i == 0 else 0), revealed=(i != 11), removed=(1 <= i <= 10)) for i in range(12)]
        s2.players[1].board = [CardCell(value=(-2 if i in (0, 1) else 0), revealed=(i != 11), removed=(2 <= i <= 10)) for i in range(12)]
        self.assertTrue(apply_action(s2, "p1", Action("flip_card", 11))["ok"])
        s2.deck.append(12)
        self.assertTrue(apply_action(s2, "p2", Action("draw_deck"))["ok"])
        self.assertTrue(apply_action(s2, "p2", Action("discard_drawn"))["ok"])
        self.assertTrue(apply_action(s2, "p2", Action("flip_card", 11))["ok"])
        self.assertFalse(s2.players[0].last_round_doubled)
        self.assertEqual(s2.players[0].last_round_score, -2)


class TestBots(unittest.TestCase):
    def test_values_per_table_size(self) -> None:
        self.assertIs(get_bot_config("profi", 2), PROFI_2P)
        self.assertIs(get_bot_config("profi", 3), PROFI_MULTI)
        self.assertIs(get_bot_config("godmode", 2), GODMODE_2P)
        self.assertIs(get_bot_config("godmode", 8), GODMODE_MULTI)
        with self.assertRaises(ValueError):
            get_bot_config("hard")

    def test_discard_or_deck(self) -> None:
        board = [0, 1, 1, 2, 2, 0, 1, 2, H, H, H, H]
        self.assertEqual(choose_bot_action(make_state(Phase.CHOOSE_DRAW, board, top=-2), "me").type, "draw_discard")
        self.assertEqual(choose_bot_action(make_state(Phase.CHOOSE_DRAW, board, top=9), "me").type, "draw_deck")

    def test_tempo_early_and_improvement_late(self) -> None:
        early = [H, 10, H, H, H, H, H, 1, H, H, H, H]
        self.assertEqual(choose_bot_action(make_state(Phase.DECIDE_DRAWN, early, drawn=8), "me"), Action("discard_drawn"))
        late = [2, 10, 1, 3, 2, 0, 1, 1, 2, 0, H, H]
        self.assertEqual(choose_bot_action(make_state(Phase.DECIDE_DRAWN, late, drawn=5), "me"), Action("swap_card", 1))

    def test_builds_pairs_and_completes_triples(self) -> None:
        board = [1, 2, H, 0, 7, 2, 8, H, H, 11, 7, H]
        self.assertEqual(choose_bot_action(make_state(Phase.DECIDE_DRAWN, board, drawn=8), "me"), Action("swap_card", 10))
        board = [9, 2, H, 0, 9, 1, H, H, H, 11, H, H]
        self.assertEqual(choose_bot_action(make_state(Phase.DECIDE_DRAWN, board, drawn=9), "me"), Action("swap_card", 8))

    def test_does_not_complete_the_next_players_triple(self) -> None:
        mine = [12, 1, 0, 2, 3, 9, 1, 0, 2, 0, H, H]
        dangerous = [12, 1, H, 5, 12, H, 2, 0, H, 4, H, 1]
        action = choose_bot_action(make_state(Phase.PLACE_DISCARD, mine, dangerous, drawn=0), "me")
        self.assertEqual(action, Action("swap_card", 5))

    def test_keeps_the_slot_next_to_a_pair(self) -> None:
        board = [9, 8, 2, H, H, H, 3, H, 9, H, 1, H]
        self.assertEqual(choose_bot_action(make_state(Phase.MUST_FLIP, board, top=6), "me"), Action("flip_card", 5))

    def test_does_not_pass_cards_back_and_forth(self) -> None:
        mine = [1, 2, -2, 0, -2, 6, 0, H, 1, 6, -1, 1]
        other = [0, 2, -1, 0, -1, 6, 0, 0, 0, 6, 0, H]
        self.assertEqual(choose_bot_action(make_state(Phase.CHOOSE_DRAW, mine, other, top=2), "me").type, "draw_deck")

    def test_last_turn_is_exact(self) -> None:
        """Compare the formula with trying out every combination of hidden cards."""
        for board, closer in (([12, 5, 0, 1, 12, 6, 0, 1, H, H, 3, 2], 20), ([3, 3, H, 1, 3, 4, H, 2, H, 5, 0, 1], 12)):
            hidden = [i for i, v in enumerate(board) if v is H]
            expected = 0.0
            for cards in itertools.product(CARD_DISTRIBUTION, repeat=len(hidden)):
                full, p = list(board), 1.0
                for slot, (value, count) in zip(hidden, cards):
                    full[slot] = value
                    p *= count / TOTAL_DECK_CARDS
                score = sum(sum(full[c::4]) for c in range(4) if len(set(full[c::4])) > 1)
                expected += p * ((closer if score <= closer else 0) - score)
            view = [99 if v is H else v for v in board]
            self.assertAlmostEqual(FinalTurn(view, closer, 2).value(), expected, places=9)

    def test_no_peeking(self) -> None:
        board = [0, 1, 9, 2, 5, 0, 1, 11, H, H, 9, H]
        closed = [1, 2, 0, 1, 1, 0, 2, 1, 0, 1, 1, 2]
        for bot in ("profi", "godmode"):
            for closer in (None, 1):
                for phase, drawn in ((Phase.CHOOSE_DRAW, None), (Phase.DECIDE_DRAWN, 3), (Phase.MUST_FLIP, None)):
                    a = make_state(phase, board, closed if closer else None, drawn=drawn, top=4, closer=closer)
                    b = copy.deepcopy(a)
                    for state, value in ((a, -2), (b, 12)):
                        state.deck = [value] * 50
                        for player in state.players:
                            for cell in player.board:
                                if not cell.revealed:
                                    cell.value = value
                    action = choose_bot_action(a, "me", bot)
                    self.assertEqual(action, choose_bot_action(b, "me", bot))
                    self.assertEqual(action, choose_bot_action(sanitize_state_for_player(a), "me", bot))

    def test_full_matches(self) -> None:
        for players in (2, 3, 8):
            self.assertGreaterEqual(max(play(["profi"] * players, seed=players)), 100)
        self.assertGreaterEqual(max(play(["godmode", "profi"], seed=1, target_points=50)), 50)


if __name__ == "__main__":
    unittest.main()
