"""Player and round state for multiplayer Flip 7."""

from __future__ import annotations

from dataclasses import dataclass, field

from game.cards import Card, CardType


# ── Player state ────────────────────────────────────────────────────────

@dataclass
class PlayerState:
    """One player's state within a round and across the whole game."""

    name: str
    player_id: int
    is_human: bool = False
    risk_tolerance: float = 0.5  # 0.0 conservative → 1.0 aggressive

    # ── Round-level (reset each round) ──
    held_cards: list[Card] = field(default_factory=list)
    number_values: set[int] = field(default_factory=set)
    bonus_total: int = 0
    has_multiplier: bool = False
    second_chances: int = 0
    is_busted: bool = False
    is_frozen: bool = False
    is_holding: bool = False

    # ── Game-level ──
    total_score: int = 0

    # ── Helpers ──

    def is_active(self) -> bool:
        """True if the player can still act this round."""
        return not (self.is_busted or self.is_frozen or self.is_holding)

    def round_score(self) -> int:
        """Compute this player's score for the current round."""
        if self.is_busted:
            return 0
        base = sum(self.number_values) + self.bonus_total
        if len(self.number_values) >= 7:
            base += 15
        if self.has_multiplier:
            base *= 2
        return base

    def reset_for_round(self) -> None:
        """Clear round-level fields for a new round."""
        self.held_cards = []
        self.number_values = set()
        self.bonus_total = 0
        self.has_multiplier = False
        self.second_chances = 0
        self.is_busted = False
        self.is_frozen = False
        self.is_holding = False

    def status_label(self) -> str:
        if self.is_busted:
            return "Busted"
        if self.is_frozen:
            return "Frozen"
        if self.is_holding:
            return "Holding"
        return "Active"
