# skyjo-pro-bot

Two strong bots for the card game **Skyjo**, with a complete game engine. Pure Python, no dependencies.

- **Profi** plays by a handful of understandable rules and looks exactly one move ahead. About 0.3 ms per move.
- **Godmode** is Profi plus a small lookahead on its own next turns. The strongest version here, but only slightly better and about 100 times slower.

Both use **only what is visible on the table**. They never see face-down cards or the order of the deck, and they do not count cards.

---

## Play like the Profi: a cheat sheet for humans

You do not need a computer to use most of what the search found. These six rules win **88 %** of two-player matches against a naive player (take 4 or less, put it on the highest card) and still **28 %** against the Profi itself.

1. **Complete columns.** Three equal positive cards always beat everything else.
2. **Collect pairs.** Put a card (2 or higher) next to an equal one while you have 3 or more hidden cards, as long as the open card you replace is not much lower. Up to 6 it may also cover a hidden card.
3. **Low cards go on hidden cards first.** From the discard pile take only 2 or lower, from the deck keep 3 or lower. With 5 or more hidden cards, cover a hidden one. Later, replace your highest open card.
4. **Otherwise discard and flip.** Do not swap for small gains. Swap a higher card only late (4 or fewer hidden) and only if it saves at least 6 points.
5. **Close the round only with a clear lead.** Count 5 points per hidden card of your opponents. You should be at least 8 points below the best of them.
6. **After someone else has closed**, only points count: take the biggest saving you can get.

The most surprising lesson: **early in the round, a high open card is not urgent.** It gets replaced sooner or later anyway. Turning over cards is worth more than swapping a 10 for an 8.

The cheat sheet is part of the [benchmark](benchmarks/benchmark.py), so you can check these numbers yourself.

---

## How Profi decides

For a card in hand, Profi scores every slot: the points saved right now, plus the bonuses and penalties below. Before drawing, it computes the average result of the unknown deck card over all 15 card values. It takes the discard pile only if that is better.

| Rule | What it does | Values in [`bot.py`](src/skyjo_bot/bot.py) |
| :--- | :--- | :--- |
| **Tempo** | Flipping a card is worth about 2.4 extra points while 2 or more cards are hidden | `flip_bonus`, `flip_span` |
| **Hidden cards** | Count about 4.8 points, not the true average of 5.07 | `hidden_value` |
| **High cards early** | Points above 4 to 5 on an open card hardly count at the start | `high_card_…` |
| **Pairs** | Build pairs, even small ones, and do not break high ones | `pair_…`, `small_pair_bonus` |
| **Negative cards** | Do not complete a column of three negative cards | `negative_triple_penalty` |
| **Do not feed** | Avoid discarding low cards or a card that completes the next player's pair | `feed_…` |
| **Closing** | Weigh the risk of being doubled, including the state of the match | `close_…`, `bust_penalty`, `comeback_penalty` |
| **Last turn** | Solved exactly, including the chance to get the closer doubled | [`final_turn.py`](src/skyjo_bot/final_turn.py) |

There are two sets of values: `PROFI_2P` for two players and `PROFI_MULTI` for three to eight.

**Godmode** ([`lookahead.py`](src/skyjo_bot/lookahead.py)) additionally asks how good the resulting board is for its own next two turns. This gets only a small weight (0.1 to 0.2), because opponents are ignored in that calculation.

---

## Results

One bot plays against copies of the opponent. Every deck is played from every seat, so card luck largely cancels out. All matches go to 100 points, on decks that were never used for tuning.

**New versions against the previous release** (Profi v4 and Godmode v3.1 from version 2.0):

| Match | Players | Win rate | Equal |
| :--- | ---: | ---: | ---: |
| **Profi** vs. old Profi | 2 | **66.1 %** | 50 % |
| **Profi** vs. old Profi | 3 | **46.3 %** | 33.3 % |
| **Profi** vs. old Profi | 4 | **36.1 %** | 25 % |
| **Profi** vs. old Profi | 6 | **24.3 %** | 16.7 % |
| **Profi** vs. old Profi | 8 | **20.3 %** | 12.5 % |
| **Profi** vs. old Godmode | 2 | **58.2 %** | 50 % |
| **Profi** vs. old Godmode | 4 | **33.4 %** | 25 % |
| **Godmode** vs. old Godmode | 2 | **60.1 %** | 50 % |
| **Godmode** vs. old Godmode | 4 | **35.1 %** | 25 % |
| **Godmode** vs. new Profi | 2 | **51.4 %** | 50 % |
| **Godmode** vs. new Profi | 4 | **26.0 %** | 25 % |

The margin of error is below ±0.5 percentage points everywhere (95 %).

"Equal" is the win rate of a bot that is exactly as strong as its opponents. Remarkably, the new one-move Profi now clearly beats the old Godmode, which looked three moves ahead.

**What changed against the previous Profi:** separate values for two and for more players, small pairs count, a flat tempo bonus instead of a slowly fading one, much more care about what the next player gets, a stricter closing rule and an exact last turn. The old "last buffer" rule had no measurable effect and is gone.

---

## How the values were found

1. **A fast simulator.** The bots were rewritten in C++, which plays tens of thousands of matches per second on a laptop. It is not part of this repository. This Python version was compared with it move by move over more than 2,000 complete matches, without a single difference.
2. **Search instead of intuition.** An evolutionary search (CMA-ES) varied all values together. It was scored on win rate and points of complete matches, not of single rounds.
3. **Different opponents.** Training only against the old Profi would teach its weaknesses. So the opponents also included earlier search results and bots with quite different styles.
4. **Fresh decks for every claim.** The numbers above come from decks the search never saw. The advantage is just as large there, so the values are not fitted to certain decks.
5. **Stress test.** Against seven other styles (such as closing as fast as possible, only collecting pairs or blocking the neighbour), the new Profi did better than the old one every time, with two and with four players.

**What did not help:** counting cards (too many of the 150 cards are unknown) and a strong lookahead. With the new values, even the best lookahead adds little. That is why Profi is the version to use in practice.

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

bots = {"anna": "profi", "ben": "godmode"}
state = create_game_state([{"id": name} for name in bots], {"target_points": 100})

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
    apply_action(state, player.id, choose_bot_action(view, player.id, bots[player.id]))

print("Winner:", state.winners, {p.id: p.total_score for p in state.players})
```

To try your own values, pass a config: `choose_bot_action(view, "anna", replace(PROFI_2P, flip_bonus=3.0))` with `dataclasses.replace`.

### Tests and benchmark

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 benchmarks/benchmark.py
PYTHONPATH=src python3 benchmarks/benchmark.py --hero beginner --opponent profi --decks 1500
```

### New in version 3

Only the two strongest bots remain. The weaker levels, the Elo ratings and the names `easy`, `medium`, `hard`, `expert`, `elo:…` and `adaptive:…` are gone, use `"profi"` or `"godmode"`.

## License

MIT
