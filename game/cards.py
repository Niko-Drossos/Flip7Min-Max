"""Card definitions and official Flip 7 deck composition.

Official deck (94 cards total):
  Number cards (79): value v appears max(v, 1) times for v = 0..12
  Action cards  (9): Freeze ×3, Take 3 ×3, Second Chance ×3
  Bonus cards   (6): +2, +4, +6, +8, +10 (one each), ×2 (one)
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CardType(Enum):
    NUMBER = "number"
    FREEZE = "freeze"
    TAKE3 = "take3"
    SECOND_CHANCE = "second_chance"
    BONUS = "bonus"
    MULTIPLIER = "x2"


@dataclass(frozen=True)
class Card:
    """A single Flip 7 card."""

    card_type: CardType
    value: int = 0  # NUMBER: 0-12, BONUS: 2/4/6/8/10, others: 0

    def display_name(self) -> str:
        match self.card_type:
            case CardType.NUMBER:
                return str(self.value)
            case CardType.FREEZE:
                return "Freeze"
            case CardType.TAKE3:
                return "Take 3"
            case CardType.SECOND_CHANCE:
                return "2nd Chance"
            case CardType.BONUS:
                return f"+{self.value}"
            case CardType.MULTIPLIER:
                return "×2"

    def __repr__(self) -> str:
        return f"Card({self.display_name()})"


# ── Official deck composition ──────────────────────────────────────────

DECK_COMPOSITION: dict[Card, int] = {}

# Number cards: 1 zero, v copies of value v for v = 1..12
for _v in range(13):
    DECK_COMPOSITION[Card(CardType.NUMBER, _v)] = max(_v, 1)

# Action cards: 3 of each
for _ct in (CardType.FREEZE, CardType.TAKE3, CardType.SECOND_CHANCE):
    DECK_COMPOSITION[Card(_ct)] = 3

# Bonus cards: 1 of each value
for _bv in (2, 4, 6, 8, 10):
    DECK_COMPOSITION[Card(CardType.BONUS, _bv)] = 1

# ×2 multiplier: 1 copy
DECK_COMPOSITION[Card(CardType.MULTIPLIER)] = 1

DECK_SIZE: int = sum(DECK_COMPOSITION.values())  # 94


def build_deck() -> list[Card]:
    """Return the full official 94-card deck as a flat list."""
    deck: list[Card] = []
    for card, count in DECK_COMPOSITION.items():
        deck.extend([card] * count)
    return deck


def deck_counts(deck: list[Card]) -> dict[Card, int]:
    """Count occurrences of each card in a deck list."""
    counts: dict[Card, int] = {}
    for card in deck:
        counts[card] = counts.get(card, 0) + 1
    return counts
