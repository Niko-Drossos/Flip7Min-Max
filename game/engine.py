"""Multiplayer Flip 7 game engine.

Manages the shared deck, player turns, card resolution (including action
cards), round lifecycle, and game-over detection.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from game.cards import Card, CardType, build_deck, deck_counts
from game.state import PlayerState


# ── Data returned after a flip ──────────────────────────────────────────

@dataclass
class FlipResult:
    """Outcome of a single flip action."""
    card: Card | None = None
    needs_target: bool = False      # True when human drew Freeze / Take 3
    round_over: bool = False


# ── Main engine ─────────────────────────────────────────────────────────

class GameEngine:
    """Full game state manager for multiplayer Flip 7."""

    def __init__(
        self,
        player_configs: list[dict],
        target_score: int = 200,
        persistent_deck: bool = False,
    ):
        self.target_score = target_score
        self.persistent_deck = persistent_deck
        self.players: list[PlayerState] = []
        for i, cfg in enumerate(player_configs):
            self.players.append(PlayerState(
                name=cfg["name"],
                player_id=i,
                is_human=cfg.get("is_human", False),
                risk_tolerance=cfg.get("risk_tolerance", 0.5),
            ))
        self.deck: list[Card] = []
        self.current_player_idx: int = 0
        self.round_number: int = 0
        self.round_active: bool = False
        self.game_over: bool = False
        self.winner: str | None = None
        self.events: list[str] = []
        self.pending_action: dict | None = None  # {"card": Card} awaiting target

    # ── Round lifecycle ─────────────────────────────────────────────────

    def start_round(self) -> None:
        """Prepare all players for a new round.

        In *persistent deck* mode the existing deck carries over between
        rounds — a fresh deck is only built & shuffled when the pile is
        empty (or on the very first round).  In normal mode a full
        reshuffled deck is created every round.
        """
        self.round_number += 1

        if self.persistent_deck:
            # First round or empty pile → new shuffled deck
            if not self.deck:
                self.deck = build_deck()
                random.shuffle(self.deck)
                self.events.append("🔀 Deck reshuffled (pile was empty)")
        else:
            self.deck = build_deck()
            random.shuffle(self.deck)

        for p in self.players:
            p.reset_for_round()
        self.current_player_idx = 0
        self.round_active = True
        self.events = []
        self.pending_action = None
        self.events.append(f"── Round {self.round_number} ──")
        if self.persistent_deck:
            self.events.append(f"📦 {len(self.deck)} cards remaining in persistent deck")
        self._advance_to_next_active()

    def end_round(self) -> None:
        """Score the round and check for a game winner."""
        self.round_active = False
        self.events.append("── Round Over ──")
        for p in self.players:
            rs = p.round_score()
            p.total_score += rs
            self.events.append(f"  {p.name}: +{rs} (total {p.total_score})")
        # Check game over
        leaders = sorted(self.players, key=lambda p: p.total_score, reverse=True)
        if leaders[0].total_score >= self.target_score:
            self.game_over = True
            self.winner = leaders[0].name
            self.events.append(f"🏆 {self.winner} wins!")

    # ── Queries ─────────────────────────────────────────────────────────

    def current_player(self) -> PlayerState:
        return self.players[self.current_player_idx]

    def remaining_deck_counts(self) -> dict[Card, int]:
        return deck_counts(self.deck)

    def active_targets(self, actor_idx: int) -> list[PlayerState]:
        """Active opponents that can be targeted by Freeze / Take 3."""
        return [
            p for p in self.players
            if p.is_active() and p.player_id != actor_idx
        ]

    # ── Player actions ──────────────────────────────────────────────────

    def do_hold(self) -> None:
        player = self.current_player()
        player.is_holding = True
        self.events.append(f"{player.name} holds ({player.round_score()} pts)")
        self._advance_turn()

    def do_flip(self, action_target_idx: int | None = None) -> FlipResult:
        """Draw one card for the current player.

        If the drawn card is Freeze / Take 3 and the player is human,
        the engine sets ``pending_action`` and returns ``needs_target=True``
        so the UI can ask the player to pick a target.

        Parameters
        ----------
        action_target_idx:
            Pre-selected target for Freeze / Take 3 (AI always passes this).
        """
        player = self.current_player()
        result = FlipResult()

        if not self.deck:
            if self.persistent_deck:
                # Reshuffle a fresh pile mid-round
                self.deck = build_deck()
                random.shuffle(self.deck)
                self.events.append("🔀 Deck ran out — reshuffled a fresh pile!")
            else:
                player.is_holding = True
                self.events.append(f"Deck empty — {player.name} forced to hold")
                self._advance_turn()
                result.round_over = not self.round_active
                return result

        card = self.deck.pop()
        result.card = card

        # ── Resolve by card type ────────────────────────────────────────
        if card.card_type == CardType.NUMBER:
            self._resolve_number(player, card)

        elif card.card_type == CardType.BONUS:
            player.held_cards.append(card)
            player.bonus_total += card.value
            self.events.append(f"{player.name} drew +{card.value} bonus")

        elif card.card_type == CardType.MULTIPLIER:
            player.held_cards.append(card)
            player.has_multiplier = True
            self.events.append(f"{player.name} drew ×2 multiplier!")

        elif card.card_type == CardType.SECOND_CHANCE:
            player.held_cards.append(card)
            player.second_chances += 1
            self.events.append(f"{player.name} drew Second Chance")

        elif card.card_type in (CardType.FREEZE, CardType.TAKE3):
            if player.is_human and action_target_idx is None:
                targets = self.active_targets(player.player_id)
                if targets:
                    self.pending_action = {"card": card}
                    self.events.append(
                        f"{player.name} drew {card.display_name()} — choose a target!"
                    )
                    result.needs_target = True
                    return result
                else:
                    self.events.append(
                        f"{player.name} drew {card.display_name()} but no valid target"
                    )
            else:
                self._resolve_action(player, card, action_target_idx)

        # ── Check 7-card bonus ──────────────────────────────────────────
        if len(player.number_values) >= 7:
            self.events.append(
                f"🎉 {player.name} reached 7 unique numbers! Round over!"
            )
            self.end_round()
            result.round_over = True
            return result

        if not result.needs_target:
            self._advance_turn()
            result.round_over = not self.round_active

        return result

    def resolve_pending(self, target_idx: int) -> FlipResult:
        """Resolve a pending Freeze / Take 3 that a human drew."""
        result = FlipResult()
        if not self.pending_action:
            return result

        player = self.current_player()
        card = self.pending_action["card"]
        self.pending_action = None

        self._resolve_action(player, card, target_idx)

        if len(player.number_values) >= 7:
            self.events.append(
                f"🎉 {player.name} reached 7 unique numbers! Round over!"
            )
            self.end_round()
            result.round_over = True
            return result

        self._advance_turn()
        result.round_over = not self.round_active
        return result

    # ── AI turn runner ──────────────────────────────────────────────────

    def run_ai_turns(self) -> list[str]:
        """Auto-play AI turns until it's a human's turn or the round ends.

        Returns the events generated during AI play.
        """
        start = len(self.events)
        while self.round_active:
            player = self.current_player()
            if player.is_human:
                break
            if not player.is_active():
                self._advance_turn()
                continue
            action = _ai_decide(player, self)
            if action == "flip":
                self.do_flip()  # AI always auto-targets
            else:
                self.do_hold()
        return self.events[start:]

    # ── Internal resolution helpers ─────────────────────────────────────

    def _resolve_number(self, player: PlayerState, card: Card) -> None:
        if card.value in player.number_values:
            # Duplicate → try second chance
            if player.second_chances > 0:
                player.second_chances -= 1
                # Remove one Second Chance card from held_cards
                for i, c in enumerate(player.held_cards):
                    if c.card_type == CardType.SECOND_CHANCE:
                        player.held_cards.pop(i)
                        break
                self.events.append(
                    f"{player.name} drew duplicate {card.value} — Second Chance used!"
                )
            else:
                player.held_cards.append(card)
                player.is_busted = True
                self.events.append(
                    f"💥 {player.name} busted on duplicate {card.value}!"
                )
        else:
            player.held_cards.append(card)
            player.number_values.add(card.value)
            self.events.append(f"{player.name} drew {card.value}")

    def _resolve_action(
        self,
        player: PlayerState,
        card: Card,
        target_idx: int | None,
    ) -> None:
        target = self._pick_target(player, target_idx)
        if card.card_type == CardType.FREEZE:
            self._do_freeze(player, target)
        elif card.card_type == CardType.TAKE3:
            self._do_take3(player, target)

    def _do_freeze(self, actor: PlayerState, target: PlayerState | None) -> None:
        if target is None:
            self.events.append(f"{actor.name} drew Freeze but no valid target")
            return
        target.is_frozen = True
        self.events.append(
            f"❄️ {actor.name} froze {target.name} (locked at {target.round_score()} pts)"
        )

    def _do_take3(self, actor: PlayerState, target: PlayerState | None) -> None:
        if target is None:
            self.events.append(f"{actor.name} drew Take 3 but no valid target")
            return
        self.events.append(
            f"🃏 {actor.name} forces {target.name} to draw 3 cards!"
        )
        for _ in range(3):
            if not self.deck or target.is_busted:
                break
            fc = self.deck.pop()
            self._resolve_forced_draw(target, fc)
            if len(target.number_values) >= 7:
                self.events.append(
                    f"🎉 {target.name} reached 7 via Take 3! Round over!"
                )
                self.end_round()
                return

    def _resolve_forced_draw(self, player: PlayerState, card: Card) -> None:
        """Resolve a single forced draw (from Take 3)."""
        if card.card_type == CardType.NUMBER:
            self._resolve_number(player, card)
        elif card.card_type == CardType.BONUS:
            player.held_cards.append(card)
            player.bonus_total += card.value
            self.events.append(f"  → {player.name} drew +{card.value} bonus")
        elif card.card_type == CardType.MULTIPLIER:
            player.held_cards.append(card)
            player.has_multiplier = True
            self.events.append(f"  → {player.name} drew ×2!")
        elif card.card_type == CardType.SECOND_CHANCE:
            player.held_cards.append(card)
            player.second_chances += 1
            self.events.append(f"  → {player.name} drew Second Chance")
        elif card.card_type == CardType.FREEZE:
            # Auto-resolve cascaded freeze
            cascade_target = self._auto_target(player)
            if cascade_target:
                cascade_target.is_frozen = True
                self.events.append(
                    f"  ❄️ {player.name} freezes {cascade_target.name}"
                )
            else:
                self.events.append(f"  ❄️ {player.name} drew Freeze (no target)")
        elif card.card_type == CardType.TAKE3:
            # Auto-resolve cascaded take 3 (depth-limited)
            cascade_target = self._auto_target(player)
            if cascade_target and self.deck:
                self.events.append(
                    f"  🃏 Cascade: {player.name} forces {cascade_target.name} to draw 3"
                )
                for _ in range(3):
                    if not self.deck or cascade_target.is_busted:
                        break
                    cfc = self.deck.pop()
                    # Only resolve number / bonus / x2 / SC for cascade (no deeper recursion)
                    if cfc.card_type == CardType.NUMBER:
                        self._resolve_number(cascade_target, cfc)
                    elif cfc.card_type == CardType.BONUS:
                        cascade_target.held_cards.append(cfc)
                        cascade_target.bonus_total += cfc.value
                    elif cfc.card_type == CardType.MULTIPLIER:
                        cascade_target.held_cards.append(cfc)
                        cascade_target.has_multiplier = True
                    elif cfc.card_type == CardType.SECOND_CHANCE:
                        cascade_target.held_cards.append(cfc)
                        cascade_target.second_chances += 1
                    # Further action cards at this depth are discarded
            else:
                self.events.append(
                    f"  🃏 {player.name} drew Take 3 (no target / empty deck)"
                )

    def _pick_target(
        self, actor: PlayerState, target_idx: int | None
    ) -> PlayerState | None:
        if target_idx is not None:
            t = self.players[target_idx]
            if t.is_active() and t.player_id != actor.player_id:
                return t
        return self._auto_target(actor)

    def _auto_target(self, actor: PlayerState) -> PlayerState | None:
        """Pick the active opponent with the highest round score."""
        candidates = self.active_targets(actor.player_id)
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.round_score())

    # ── Turn / round management ─────────────────────────────────────────

    def _advance_turn(self) -> None:
        if self._is_round_over():
            self.end_round()
            return
        self.current_player_idx = (self.current_player_idx + 1) % len(self.players)
        self._advance_to_next_active()

    def _advance_to_next_active(self) -> None:
        checked = 0
        while checked < len(self.players):
            if self.players[self.current_player_idx].is_active():
                return
            self.current_player_idx = (
                (self.current_player_idx + 1) % len(self.players)
            )
            checked += 1
        self.end_round()

    def _is_round_over(self) -> bool:
        return not any(p.is_active() for p in self.players) or not self.deck


# ── AI decision logic ───────────────────────────────────────────────────

def _ai_decide(player: PlayerState, engine: GameEngine) -> str:
    """Return 'flip' or 'hold' for an AI player.

    Risk tolerance tunes a weight on the hold value:
      0.0 → conservative (hold_weight 1.5)
      0.5 → balanced     (hold_weight 1.0)
      1.0 → aggressive   (hold_weight 0.5)
    """
    if not player.number_values:
        return "flip"  # always flip on empty hand

    remaining = engine.remaining_deck_counts()
    total_cards = sum(remaining.values())
    if total_cards == 0:
        return "hold"

    # Bust probability
    bust_cards = 0
    for card, count in remaining.items():
        if card.card_type == CardType.NUMBER and card.value in player.number_values:
            bust_cards += count
    p_bust = bust_cards / total_cards

    # Rough expected gain from a safe draw
    safe_gain = 0.0
    safe_count = 0
    for card, count in remaining.items():
        if card.card_type == CardType.NUMBER and card.value not in player.number_values:
            safe_gain += card.value * count
            safe_count += count
        elif card.card_type == CardType.BONUS:
            safe_gain += card.value * count
            safe_count += count
        elif card.card_type == CardType.MULTIPLIER and not player.has_multiplier:
            safe_gain += player.round_score() * count  # doubling effect
            safe_count += count
        elif card.card_type in (
            CardType.SECOND_CHANCE, CardType.FREEZE, CardType.TAKE3
        ):
            safe_count += count

    avg_gain = safe_gain / safe_count if safe_count > 0 else 0.0
    ev_hold = player.round_score()
    ev_flip_approx = (1 - p_bust) * (ev_hold + avg_gain)

    # Bonus incentive: if close to 7 unique numbers, weight flipping higher
    bonus_nudge = 0.0
    unique = len(player.number_values)
    if unique == 6:
        bonus_nudge = 15.0  # big incentive
    elif unique == 5:
        bonus_nudge = 7.0

    ev_flip_approx += (1 - p_bust) * bonus_nudge

    hold_weight = 1.5 - player.risk_tolerance
    if ev_flip_approx > ev_hold * hold_weight:
        return "flip"
    return "hold"
