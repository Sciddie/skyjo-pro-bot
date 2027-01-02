# skyjo-pro-bot

A strong bot for the card game **Skyjo**, with a complete game engine. Pure Python, no dependencies.

**Profi** plays by a handful of understandable rules plus learned corrections and looks exactly one move ahead. It needs about 0.1 ms per move, uses **only what is visible on the table** and does not count cards. It never sees face-down cards or the order of the deck.

---

## Play like the Profi: a cheat sheet for humans

You do not need a computer to use much of what the search found. These seven rules win **87 %** of two-player matches against a naive player (take 4 or less, put it on the highest card) and still **17 %** against the Profi itself.

1. **Complete columns.** Three equal positive cards always beat everything else.
2. **Collect pairs.** Put a card (2 or higher) next to an equal one while you have 3 or more hidden cards, as long as the open card you replace is not much lower. Up to 6 it may also cover a hidden card.
3. **Low cards go on hidden cards first.** From the discard pile take only 2 or lower, from the deck keep 3 or lower. With 5 or more hidden cards, cover a hidden one. Later, replace your highest open card.
4. **Otherwise discard and flip.** Start with two different columns. Then flip next to a single high card, **not next to a pair**: that slot is kept for the third card. Swap a higher card only late (4 or fewer hidden) and only if it saves at least 6 points.
5. **Do not complete your neighbour's pair.** If the next player has two equal cards in a column, keep the third one on your board.
6. **Close the round only with a clear lead.** Count 5 points per hidden card of your opponents. You should be at least 8 points below the best of them.
7. **After someone else has closed**, only points count: take the biggest saving you can get.

The most surprising lesson: **early in the round, a high open card is not urgent.** It gets replaced sooner or later anyway. Turning over cards is worth more than swapping a 10 for an 8.

The cheat sheet is part of the [benchmark](benchmarks/benchmark.py), so you can check these numbers yourself.

---

## How Profi decides

For a card in hand, Profi scores every slot: the points saved right now, plus the bonuses and penalties below, plus a learned correction. Before drawing, it computes the average result of the unknown deck card over all 15 card values. It takes the discard pile only if that is better.

| Rule | What it does | Values in [`bot.py`](src/skyjo_bot/bot.py) |
| :--- | :--- | :--- |
| **Tempo** | Flipping a card is worth about 2.4 extra points while 2 or more cards are hidden | `flip_bonus`, `flip_span` |
| **High cards early** | Points above 4 to 5 on an open card hardly count at the start — unless an opponent has only 1 hidden card left, in which case they count in full | `high_card_…`, `opp1_high_discount_scale` |
| **Pairs** | Build pairs, even small ones, and do not break high ones | `pair_…`, `small_pair_bonus` |
| **Negative cards** | Do not complete a column of three negative cards | `negative_triple_penalty` |
| **Do not feed** | Avoid discarding low cards or a card that completes the next player's pair | `feed_…` |
| **Closing** | Weigh the risk of being doubled, including the state of the match and (with 3+ players) how far the average opponent sits above the lowest | `close_…`, `close_avg_spread`, `bust_penalty`, `comeback_penalty` |
| **No passing** | With 1 hidden card, take the discard only for a real improvement. Otherwise two waiting players could pass the same card forever. | `_Turn.improves()` |
| **Last turn** | Solved exactly, including the chance to get the closer doubled | [`final_turn.py`](src/skyjo_bot/final_turn.py) |

There are two sets of values: `PROFI_2P` for two players and `PROFI_MULTI` for three to eight.

**Learned corrections** ([`knowledge.py`](src/skyjo_bot/knowledge.py), [`tables.py`](src/skyjo_bot/tables.py)): the rules are not exact in every position. The tables hold small corrections in hundredths of a point, sorted by simple features: hidden cards left, new card, replaced card, neighbours in the column. This is no neural net. The bot adds up a handful of numbers. Two examples of what they contain:

- Early in the round, do not flip next to a pair. Flip next to a single high card.
- Do not leave a 2 or 3 to a neighbour who already has two of them in a column. That costs 2 to 5 points.

### Design rules

**Profi: every single move must be explainable from the current position alone.**

- The position is: open cards, top discard, drawn card, scores, and whether someone has closed the round.
- No memory of earlier moves or discarded cards. Profi never counts cards, even where that would measurably help (for example with 8 players).
- Learned corrections are fine as long as they depend only on the position.
- Extremely simple rules that every human player has a feeling for are fine too, such as one based on the number of turns. So far there is one: if rounds take unusually long, Profi is less afraid to close.

**Godmode** (currently not part of this repository) has the opposite goal: be as strong as possible.

- Computing time is secondary, and its moves do not have to be explainable.
- It may use everything a perfect observer can know: all discarded cards, which cards must still be in play, the contents of the deck after a reshuffle, the course of the game and the behaviour of the opponents.
- It never sees face-down cards or the order of the deck. That would be cheating.

---

## Results

One bot plays against copies of the opponent. Every deck is played from every seat, so card luck largely cancels out. All matches go to 100 points, on decks that were never used for tuning.

| Players | vs. Profi of version 4 | vs. Profi of version 3 | vs. Profi of version 2 | Equal |
| ---: | ---: | ---: | ---: | ---: |
| 2 | **50.7 %** | **70.1 %** | **83.0 %** | 50 % |
| 3 | **35.2 %** | **52.5 %** | **65.4 %** | 33.3 % |
| 4 | **27.0 %** | **43.9 %** | **56.2 %** | 25 % |
| 5 | **21.9 %** | **38.3 %** | **49.4 %** | 20 % |
| 6 | **18.4 %** | **33.2 %** | **41.6 %** | 16.7 % |
| 7 | **16.5 %** | **30.3 %** | **38.4 %** | 14.3 % |
| 8 | **14.7 %** | **28.1 %** | **36.0 %** | 12.5 % |

"Equal" is the win rate of a bot that is exactly as strong as its opponents. The margin of error is below ±0.3 percentage points (95 %).

**Other public Skyjo bots.** The strategies of several public bots, including two neural nets, were rebuilt in the simulator. Against this Profi, none of them won more than **6 %** of two-player matches.

---

## How the values were found

1. **A fast simulator.** The bots were rewritten in C++, which plays tens of thousands of matches per second on a laptop. It is not part of this repository. This Python version was compared with it move by move over several hundred complete matches, without a single difference.
2. **Search instead of intuition.** An evolutionary search (CMA-ES) varied the values of the rules together. It was scored on win rate and points of complete matches, not of single rounds.
3. **Learning from playouts.** In about three million self-play positions, every legal move was played out 60 to 100 times. Where the rules were wrong on average, the difference became a correction. The improved bot then produced new positions, four times in total, until nothing more was gained.
4. **Fresh decks for every claim.** The numbers above come from decks the search never saw.
5. **Stress test.** Against seven other styles (such as closing as fast as possible, only collecting pairs or blocking the neighbour), the new Profi did better than the previous one every time, with two and with four players.

**What did not help:** counting cards (no gain with 2 and 4 players, only a small one with 8, and Profi does not do it by design), looking further ahead, and more detailed features such as the rest of the own board or the progress of the opponents.

---

## Usage

Requires Python 3.10 or newer.

```bash
git clone https://github.com/Sciddie/skyjo-pro-bot.git
cd skyjo-pro-bot
pip install -e .
```

```python
from skyjo_bot import (
    Phase,
    apply_action,
    choose_bot_action,
    create_game_state,
    sanitize_state_for_player,
    start_new_round,
)

names = ["anna", "ben"]
state = create_game_state([{"id": name} for name in names], {"target_points": 100})

while state.phase != Phase.GAME_OVER:
    if state.phase == Phase.ROUND_OVER:
        start_new_round(state)
        continue
    if state.phase == Phase.SETUP_FLIP:
        player = next(p for p in state.players if p.setup_flips_done < 2)
    else:
        player = state.players[state.active_player_index]
    # What the player may see: hidden cards are None, the deck is empty
    view = sanitize_state_for_player(state)
    apply_action(state, player.id, choose_bot_action(view, player.id))

print("Winner:", state.winners, {p.id: p.total_score for p in state.players})
```

To try your own values, pass a config: `choose_bot_action(view, "anna", replace(PROFI_2P, flip_bonus=3.0))` with `dataclasses.replace`.

### Tests and benchmark

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 benchmarks/benchmark.py
PYTHONPATH=src python3 benchmarks/benchmark.py --hero beginner --opponent profi --decks 1500
```

### New in version 5

- **Fixed multiplayer pair-feed bias (cards 9–12):** In 3–8 player games, version 4 over-penalised discarding 9–12 against a neighbour's pair (sometimes placing a 9, 11 or 12 onto its own hidden slot). Retrained with unbiased rollout filtering across 660,000 3P/4P/6P/8P positions.
- **Urgency when an opponent has 1 hidden card (`opp1_high_discount_scale = 0.0`):** High open cards immediately count in full once any opponent is one flip away from closing (improves both 2P and 3–8P).
- **Multiplayer closing spread (`close_avg_spread = 0.06`):** With 3+ players, closing receives a bonus when the average opponent sits far above the lowest opponent.
- **Refitted 2P tables and endgame** (360,000 positions + CMA-ES).

### New in version 4

`"godmode"` is gone. Profi's learned corrections already contain what its lookahead knew, so with both combined it won only 46 % against Profi with two players.

Profi is much stronger thanks to the learned corrections. `BotConfig` has new fields (`table`, `close_opponent_drop_hidden`, `close_flip_extra`, `close_cost`, `draw_margin_last`), so configs built from scratch must add them. Configs made with `replace(PROFI_2P, …)` keep working.

### New in version 3

Only the strongest bots remain. The weaker levels, the Elo ratings and the names `easy`, `medium`, `hard`, `expert`, `elo:…` and `adaptive:…` are gone, use `"profi"`.

## License

MIT
