"""What the bots learned about positions: small corrections in points on top of the rules.

In hundreds of thousands of self-play positions every legal move was played out about 100 times.
Where the rules were wrong on average, the difference was stored in ``tables.py``, sorted by
simple features of the position. This is no neural net: the bot adds up a handful of numbers
and remembers each sum.

Feature names (keys in the tables):

- Stage 1 = 1 hidden card, 2 = 2-3, 3 = 4-6, 4 = 7+. ``k`` = card, ``h`` = number of hidden cards.
- ``D`` discard and flip, ``V`` place on a hidden slot, ``O`` place on an open card,
  ``W`` the open card that goes away, ``E`` makes a pair, ``B`` breaks a pair, ``T`` completes a triple.
- Column neighbours: ``leer`` none open, ``=`` same as the new card, ``P5-6`` a pair of 5s or 6s,
  ``1-2/9-12`` two different open cards, ``=+`` one of them equals the new card.
"""

from __future__ import annotations

from functools import lru_cache

from .board import HIDDEN, REMOVED
from .tables import TABLES

_GROUPS = ["neg", "neg", "0", "1-2", "1-2", "3-4", "3-4", "5-6", "5-6", "7-8", "7-8"] + ["9-12"] * 4


def _group(card: int) -> str:
    if card == HIDDEN:
        return "verd"
    return "weg" if card == REMOVED else _GROUPS[card + 2]


def _neighbours(a: int, b: int, card: int) -> str:
    seen = [v for v in (a, b) if v < HIDDEN]
    if not seen:
        return "leer"
    if len(seen) == 1:
        return "=" if seen[0] == card else _group(seen[0])
    if a == b:
        return "P" + _group(a)
    return ("=+" if card in seen else "") + f"{_group(min(a, b))}/{_group(max(a, b))}"


def _stage(hidden: int) -> int:
    return 1 if hidden == 1 else 2 if hidden < 4 else 3 if hidden < 7 else 4


def _place_features(hidden: int, card: int, old: int, a: int, b: int) -> list[str]:
    s = _stage(hidden)
    if a == card and b == card:
        return [f"T{s}k{card}", f"T{s}{_group(old)}"]
    z = "V" if old == HIDDEN else "O"
    n = _neighbours(a, b, card)
    g = _group(card)
    out = [f"{z}{s}k{card}", f"{z}h{hidden}", f"{z}{n}", f"{z}{n}{s}", f"{z}{g}{n}{s}"]
    if n == "=":
        out += [f"{z}E{card}s{s}", f"{z}E{g}h{hidden}"]
    elif n[0] == "P":
        out.append(f"{z}{n}h{hidden}")
    if z == "O":
        pair = "P" if old in (a, b) else ""
        if pair:
            out.append(f"B{_group(old)}h{hidden}")
        out += [f"W{old}{pair}{s}", f"W{_group(old)}{pair}{n}", f"W{_group(old)}k{g}{s}"]
    return out


def _flip_features(hidden: int, a: int, b: int) -> list[str]:
    a, b = min(a, b), max(a, b)
    s = 2 if hidden < 4 else 3 if hidden < 7 else 4
    pair = "P" if a == b and a < HIDDEN else ""
    names = "".join("?" if v == HIDDEN else _group(v) for v in (a, b)) + pair
    out = [names, f"{names}{s}"]
    if pair:
        out += [f"P{a}", f"P{a}{s}"]
    elif a < HIDDEN <= b:
        out += [f"E{a}", f"E{a}{s}", f"S{s}"]
    elif a >= HIDDEN:
        out.append(f"L{hidden}")
    else:
        out += [f"Z{s}", f"S{(a + b) // 3}{s}"]
    return out


def _sum(table: dict[str, int], features: list[str]) -> float:
    return sum(table.get(f, 0) for f in features) / 100  # the tables hold hundredths


@lru_cache(maxsize=None)
def place_bonus(table: str, hidden: int, old: int, a: int, b: int, card: int) -> float:
    """Correction for placing ``card`` on ``old`` with the column neighbours ``a`` and ``b``."""
    return _sum(TABLES[table]["place"], _place_features(hidden, card, old, a, b))


@lru_cache(maxsize=None)
def discard_bonus(table: str, hidden: int, card: int) -> float:
    """Correction for discarding ``card`` and flipping a hidden card."""
    return _sum(TABLES[table]["place"], [f"D{_stage(hidden)}k{card}", f"Dh{hidden}"])


@lru_cache(maxsize=None)
def flip_value(table: str, hidden: int, a: int, b: int) -> float:
    """How good it is to flip a hidden card with the column neighbours ``a`` and ``b``."""
    return _sum(TABLES[table]["flip"], _flip_features(hidden, a, b)) if hidden > 1 else 0.0


def feed_bonus(table: str, card: int, matches: int) -> float:
    """Correction for leaving ``card`` to a player with ``matches`` equal cards in a column."""
    return TABLES[table]["feed"][card + 2][min(2, matches)] / 100
