"""Official 150-card Skyjo game engine (zero external dependencies).

Official deck distribution (150 cards, exact mean 760 / 150 = 5.0667):
  -  5 × -2
  - 10 × -1
  - 15 ×  0
  - 10 ×  1..12

Board layout: 4 vertical columns × 3 rows (indices 0..11).
Vertical column ``c`` (0..3) has indices ``(c, c + 4, c + 8)``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
import random
from typing import Any, Callable, Optional, Sequence

CARD_DISTRIBUTION: tuple[tuple[int, int], ...] = (
    (-2, 5),
    (-1, 10),
    (0, 15),
    (1, 10),
    (2, 10),
    (3, 10),
    (4, 10),
    (5, 10),
    (6, 10),
    (7, 10),
    (8, 10),
    (9, 10),
    (10, 10),
    (11, 10),
    (12, 10),
)

TOTAL_DECK_CARDS: int = 150
DECK_EXPECTED_VALUE: float = 760.0 / 150.0  # 5.066666...

COLUMNS: tuple[tuple[int, int, int], ...] = (
    (0, 4, 8),
    (1, 5, 9),
    (2, 6, 10),
    (3, 7, 11),
)


class Phase(str, Enum):
    SETUP_FLIP = "setup_flip"
    CHOOSE_DRAW = "choose_draw"
    PLACE_DISCARD = "place_discard"
    DECIDE_DRAWN = "decide_drawn"
    MUST_FLIP = "must_flip"
    ROUND_OVER = "round_over"
    GAME_OVER = "game_over"


@dataclass
class CardCell:
    value: Optional[int]
    revealed: bool = False
    removed: bool = False


@dataclass
class Action:
    type: str  # 'setup_flip' | 'draw_deck' | 'draw_discard' | 'swap_card' | 'discard_drawn' | 'flip_card'
    cell_index: Optional[int] = None


@dataclass
class GameSettings:
    end_mode: str = "points"  # 'points' | 'rounds'
    target_points: int = 100
    target_rounds: int = 5


@dataclass
class PlayerState:
    id: str
    name: str
    is_bot: bool = True
    bot_difficulty: str = "profi"
    board: list[CardCell] = field(default_factory=list)
    total_score: int = 0
    last_round_score: Optional[int] = None
    last_round_raw_score: Optional[int] = None
    last_round_doubled: bool = False
    setup_flips_done: int = 0


@dataclass
class GameState:
    settings: GameSettings
    players: list[PlayerState]
    round_number: int = 0
    phase: Phase = Phase.SETUP_FLIP
    deck: list[int] = field(default_factory=list)
    discard_pile: list[int] = field(default_factory=list)
    active_player_index: int = 0
    drawn_card: Optional[int] = None
    drawn_source: Optional[str] = None
    round_ender_index: Optional[int] = None
    previous_round_ender_index: Optional[int] = None
    final_turns_remaining: Optional[int] = None
    round_history: list[dict[str, Any]] = field(default_factory=list)
    last_event: Optional[dict[str, Any]] = None
    winners: list[str] = field(default_factory=list)
    turn_counter: int = 0

    @property
    def discard_top(self) -> Optional[int]:
        return self.discard_pile[-1] if self.discard_pile else None


RngFn = Callable[[], float]


def _default_rng() -> float:
    return random.random()


def shuffle_list(items: Sequence[int], rng: RngFn = _default_rng) -> list[int]:
    """Fisher-Yates shuffle using a uniform [0, 1) RNG callable."""
    copy = list(items)
    for i in range(len(copy) - 1, 0, -1):
        j = int(rng() * (i + 1))
        if j > i:
            j = i
        copy[i], copy[j] = copy[j], copy[i]
    return copy


def create_deck(rng: RngFn = _default_rng) -> list[int]:
    deck: list[int] = []
    for value, count in CARD_DISTRIBUTION:
        deck.extend([value] * count)
    return shuffle_list(deck, rng)


def create_board_from_deck(deck: list[int]) -> list[CardCell]:
    return [CardCell(value=deck.pop(), revealed=False, removed=False) for _ in range(12)]


def count_hidden_cards(board: Sequence[CardCell]) -> int:
    return sum(1 for c in board if not c.removed and not c.revealed)


def count_revealed_cards(board: Sequence[CardCell]) -> int:
    return sum(1 for c in board if not c.removed and c.revealed)


def get_visible_score(board: Sequence[CardCell]) -> int:
    return sum(
        c.value
        for c in board
        if not c.removed and c.revealed and isinstance(c.value, int)
    )


def get_total_board_score(board: Sequence[CardCell]) -> int:
    return sum(
        c.value
        for c in board
        if not c.removed and isinstance(c.value, int)
    )


def create_game_state(
    players: Sequence[dict[str, Any] | PlayerState],
    settings: Optional[GameSettings | dict[str, Any]] = None,
    rng: RngFn = _default_rng,
) -> GameState:
    if isinstance(settings, GameSettings):
        norm = GameSettings(
            end_mode="rounds" if settings.end_mode == "rounds" else "points",
            target_points=max(50, min(200, int(settings.target_points))),
            target_rounds=max(1, min(20, int(settings.target_rounds))),
        )
    elif isinstance(settings, dict):
        norm = GameSettings(
            end_mode="rounds" if settings.get("end_mode") == "rounds" else "points",
            target_points=max(50, min(200, int(settings.get("target_points", 100)))),
            target_rounds=max(1, min(20, int(settings.get("target_rounds", 5)))),
        )
    else:
        norm = GameSettings()

    player_objs: list[PlayerState] = []
    for p in players:
        if isinstance(p, PlayerState):
            player_objs.append(
                PlayerState(
                    id=p.id,
                    name=p.name,
                    is_bot=p.is_bot,
                    bot_difficulty=p.bot_difficulty,
                )
            )
        else:
            player_objs.append(
                PlayerState(
                    id=str(p["id"]),
                    name=str(p.get("name", p["id"])),
                    is_bot=bool(p.get("is_bot", True)),
                    bot_difficulty=str(p.get("bot_difficulty", "profi")),
                )
            )

    state = GameState(settings=norm, players=player_objs)
    start_new_round(state, rng)
    return state


def start_new_round(state: GameState, rng: RngFn = _default_rng) -> GameState:
    state.round_number += 1
    state.deck = create_deck(rng)
    state.discard_pile = []
    state.drawn_card = None
    state.drawn_source = None
    state.round_ender_index = None
    state.final_turns_remaining = None
    state.phase = Phase.SETUP_FLIP
    state.last_event = {"type": "round_started", "round_number": state.round_number}

    for player in state.players:
        player.board = create_board_from_deck(state.deck)
        player.setup_flips_done = 0
        player.last_round_score = None
        player.last_round_raw_score = None
        player.last_round_doubled = False

    state.discard_pile.append(state.deck.pop())
    return state


def _ensure_deck_has_card(state: GameState, rng: RngFn = _default_rng) -> bool:
    if state.deck:
        return True
    if len(state.discard_pile) <= 1:
        return False
    top_discard = state.discard_pile.pop()
    state.deck = shuffle_list(state.discard_pile, rng)
    state.discard_pile = [top_discard]
    return bool(state.deck)


def clear_completed_columns(state: GameState, player_index: int) -> list[dict[str, Any]]:
    """Remove completed vertical triples and push them onto discard_pile AFTER swapped-out card."""
    board = state.players[player_index].board
    cleared: list[dict[str, Any]] = []

    for col_idx, indices in enumerate(COLUMNS):
        cells = [board[i] for i in indices]
        if (
            all(not c.removed and c.revealed for c in cells)
            and cells[0].value == cells[1].value == cells[2].value
        ):
            val = cells[0].value
            assert isinstance(val, int)
            for i in indices:
                board[i].removed = True
                state.discard_pile.append(val)
            cleared.append({"col": col_idx, "value": val, "indices": list(indices)})

    return cleared


def _resolve_starting_player(state: GameState, rng: RngFn = _default_rng) -> int:
    if (
        state.round_number > 1
        and state.previous_round_ender_index is not None
        and 0 <= state.previous_round_ender_index < len(state.players)
    ):
        return state.previous_round_ender_index

    best_sum = -math.inf
    best_max = -math.inf
    candidates: list[int] = []

    for i, player in enumerate(state.players):
        rev_vals = [
            c.value
            for c in player.board
            if not c.removed and c.revealed and isinstance(c.value, int)
        ]
        s = sum(rev_vals)
        mx = max(rev_vals) if rev_vals else -math.inf
        if s > best_sum or (s == best_sum and mx > best_max):
            best_sum = s
            best_max = mx
            candidates = [i]
        elif s == best_sum and mx == best_max:
            candidates.append(i)

    pick = int(rng() * len(candidates))
    return candidates[min(pick, len(candidates) - 1)]


def apply_action(
    state: GameState,
    player_id: str,
    action: Action,
    rng: RngFn = _default_rng,
) -> dict[str, Any]:
    """Validate and apply a legal Skyjo move to ``state``."""
    player_index = next((i for i, p in enumerate(state.players) if p.id == player_id), -1)
    if player_index == -1:
        return {"ok": False, "error": "Player not found.", "events": []}

    player = state.players[player_index]
    events: list[dict[str, Any]] = []

    if state.phase == Phase.SETUP_FLIP:
        if action.type != "setup_flip":
            return {"ok": False, "error": "Must flip 2 initial cards first.", "events": []}
        if player.setup_flips_done >= 2:
            return {"ok": False, "error": "Already flipped 2 initial cards.", "events": []}
        idx = action.cell_index
        if idx is None or not (0 <= idx < 12):
            return {"ok": False, "error": "Invalid cell index.", "events": []}
        cell = player.board[idx]
        if cell.removed or cell.revealed:
            return {"ok": False, "error": "Card is already revealed.", "events": []}

        cell.revealed = True
        player.setup_flips_done += 1
        events.append({"type": "setup_flipped", "player_id": player_id, "cell_index": idx, "value": cell.value})

        if all(p.setup_flips_done >= 2 for p in state.players):
            state.active_player_index = _resolve_starting_player(state, rng)
            state.phase = Phase.CHOOSE_DRAW
            state.turn_counter += 1
            events.append({"type": "play_started", "starting_player_id": state.players[state.active_player_index].id})

        state.last_event = events[-1]
        return {"ok": True, "events": events}

    if state.phase in (Phase.ROUND_OVER, Phase.GAME_OVER):
        return {"ok": False, "error": "Round is already over.", "events": []}

    if player_index != state.active_player_index:
        return {"ok": False, "error": "Not this player's turn.", "events": []}

    if state.phase == Phase.CHOOSE_DRAW:
        if action.type == "draw_discard":
            if not state.discard_pile:
                return {"ok": False, "error": "Discard pile is empty.", "events": []}
            card = state.discard_pile.pop()
            state.drawn_card = card
            state.drawn_source = "discard"
            state.phase = Phase.PLACE_DISCARD
            events.append({"type": "drew_discard", "player_id": player_id, "value": card})
            state.last_event = events[-1]
            return {"ok": True, "events": events}

        if action.type == "draw_deck":
            if not _ensure_deck_has_card(state, rng):
                return {"ok": False, "error": "No cards left in deck.", "events": []}
            card = state.deck.pop()
            _ensure_deck_has_card(state, rng)
            state.drawn_card = card
            state.drawn_source = "deck"
            state.phase = Phase.DECIDE_DRAWN
            events.append({"type": "drew_deck", "player_id": player_id, "value": card})
            state.last_event = events[-1]
            return {"ok": True, "events": events}

        return {"ok": False, "error": "Must draw from deck or discard pile.", "events": []}

    if state.phase == Phase.PLACE_DISCARD:
        if action.type != "swap_card":
            return {"ok": False, "error": "Card drawn from discard pile must be swapped.", "events": []}
        return _execute_swap(state, player_index, action.cell_index, events)

    if state.phase == Phase.DECIDE_DRAWN:
        if action.type == "swap_card":
            return _execute_swap(state, player_index, action.cell_index, events)
        if action.type == "discard_drawn":
            if count_hidden_cards(player.board) == 0:
                return {"ok": False, "error": "No hidden card left to flip.", "events": []}
            discarded = state.drawn_card
            assert isinstance(discarded, int)
            state.discard_pile.append(discarded)
            state.drawn_card = None
            state.drawn_source = None
            state.phase = Phase.MUST_FLIP
            events.append({"type": "discarded_drawn", "player_id": player_id, "value": discarded})
            state.last_event = events[-1]
            return {"ok": True, "events": events}
        return {"ok": False, "error": "Must swap or discard drawn card.", "events": []}

    if state.phase == Phase.MUST_FLIP:
        if action.type != "flip_card":
            return {"ok": False, "error": "Must flip one hidden card.", "events": []}
        idx = action.cell_index
        if idx is None or not (0 <= idx < 12):
            return {"ok": False, "error": "Invalid cell index.", "events": []}
        cell = player.board[idx]
        if cell.removed or cell.revealed:
            return {"ok": False, "error": "Choose a hidden card to flip.", "events": []}

        cell.revealed = True
        events.append({"type": "flipped_card", "player_id": player_id, "cell_index": idx, "value": cell.value})
        for col_info in clear_completed_columns(state, player_index):
            events.append({"type": "column_cleared", "player_id": player_id, **col_info})

        _finish_turn(state, player_index, events)
        state.last_event = events[-1]
        return {"ok": True, "events": events}

    return {"ok": False, "error": "Invalid game state.", "events": []}


def _execute_swap(
    state: GameState,
    player_index: int,
    cell_index: Optional[int],
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    player = state.players[player_index]
    if cell_index is None or not (0 <= cell_index < 12):
        return {"ok": False, "error": "Invalid cell index.", "events": []}
    cell = player.board[cell_index]
    if cell.removed:
        return {"ok": False, "error": "Column already removed.", "events": []}

    new_val = state.drawn_card
    old_val = cell.value
    was_revealed = cell.revealed
    assert isinstance(new_val, int) and isinstance(old_val, int)

    cell.value = new_val
    cell.revealed = True

    # Official rule: swapped-out card goes onto discard pile BEFORE any cleared triple
    state.discard_pile.append(old_val)
    state.drawn_card = None
    state.drawn_source = None

    events.append(
        {
            "type": "swapped_card",
            "player_id": player.id,
            "cell_index": cell_index,
            "new_value": new_val,
            "old_value": old_val,
            "was_revealed": was_revealed,
        }
    )

    for col_info in clear_completed_columns(state, player_index):
        events.append({"type": "column_cleared", "player_id": player.id, **col_info})

    _finish_turn(state, player_index, events)
    state.last_event = events[-1]
    return {"ok": True, "events": events}


def _finish_turn(state: GameState, player_index: int, events: list[dict[str, Any]]) -> None:
    player = state.players[player_index]

    if state.round_ender_index is None and count_hidden_cards(player.board) == 0:
        state.round_ender_index = player_index
        state.final_turns_remaining = len(state.players) - 1
        events.append({"type": "round_end_triggered", "player_id": player.id})
    elif state.round_ender_index is not None:
        assert state.final_turns_remaining is not None
        state.final_turns_remaining -= 1

    if state.round_ender_index is not None and (state.final_turns_remaining or 0) <= 0:
        _finalize_round(state, events)
        return

    state.active_player_index = (player_index + 1) % len(state.players)
    state.phase = Phase.CHOOSE_DRAW
    state.turn_counter += 1


def _finalize_round(state: GameState, events: list[dict[str, Any]]) -> None:
    for i, player in enumerate(state.players):
        for cell in player.board:
            if not cell.removed and not cell.revealed:
                cell.revealed = True
        for col_info in clear_completed_columns(state, i):
            events.append({"type": "column_cleared", "player_id": player.id, **col_info})

    raw_scores = [get_total_board_score(p.board) for p in state.players]
    ender_idx = state.round_ender_index
    assert ender_idx is not None
    min_other = min(raw_scores[i] for i in range(len(raw_scores)) if i != ender_idx)

    round_entry: dict[str, Any] = {
        "round_number": state.round_number,
        "ender_id": state.players[ender_idx].id,
        "scores": {},
    }

    for i, player in enumerate(state.players):
        raw = raw_scores[i]
        should_double = i == ender_idx and raw > 0 and min_other <= raw
        final_score = raw * 2 if should_double else raw

        player.last_round_raw_score = raw
        player.last_round_doubled = should_double
        player.last_round_score = final_score
        player.total_score += final_score

        round_entry["scores"][player.id] = {
            "raw": raw,
            "final": final_score,
            "doubled": should_double,
            "total": player.total_score,
        }

    state.round_history.append(round_entry)
    state.previous_round_ender_index = ender_idx

    reached_points = state.settings.end_mode == "points" and any(
        p.total_score >= state.settings.target_points for p in state.players
    )
    reached_rounds = (
        state.settings.end_mode == "rounds"
        and state.round_number >= state.settings.target_rounds
    )

    if reached_points or reached_rounds:
        min_total = min(p.total_score for p in state.players)
        state.winners = [p.id for p in state.players if p.total_score == min_total]
        state.phase = Phase.GAME_OVER
        events.append({"type": "game_over", "winners": state.winners, "round_entry": round_entry})
    else:
        state.phase = Phase.ROUND_OVER
        events.append({"type": "round_over", "round_entry": round_entry})


def sanitize_state_for_player(state: GameState) -> GameState:
    """Return a fair public view where all unrevealed board cards have value=None and deck is empty."""
    is_done = state.phase in (Phase.ROUND_OVER, Phase.GAME_OVER)
    return GameState(
        settings=GameSettings(
            end_mode=state.settings.end_mode,
            target_points=state.settings.target_points,
            target_rounds=state.settings.target_rounds,
        ),
        round_number=state.round_number,
        phase=state.phase,
        deck=[],
        discard_pile=list(state.discard_pile),
        active_player_index=state.active_player_index,
        drawn_card=state.drawn_card,
        drawn_source=state.drawn_source,
        round_ender_index=state.round_ender_index,
        previous_round_ender_index=state.previous_round_ender_index,
        final_turns_remaining=state.final_turns_remaining,
        round_history=list(state.round_history),
        last_event=dict(state.last_event) if state.last_event else None,
        winners=list(state.winners),
        turn_counter=state.turn_counter,
        players=[
            PlayerState(
                id=p.id,
                name=p.name,
                is_bot=p.is_bot,
                bot_difficulty=p.bot_difficulty,
                total_score=p.total_score,
                last_round_score=p.last_round_score,
                last_round_raw_score=p.last_round_raw_score,
                last_round_doubled=p.last_round_doubled,
                setup_flips_done=p.setup_flips_done,
                board=[
                    CardCell(
                        value=c.value if (c.revealed or is_done) else None,
                        revealed=c.revealed,
                        removed=c.removed,
                    )
                    for c in p.board
                ],
            )
            for p in state.players
        ],
    )
