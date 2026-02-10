"""EV solver for Flip 7 with full deck (special + bonus cards).

Uses Monte Carlo simulation to estimate the expected value of flipping,
since the state space with action / bonus / multiplier cards is too large
for exact DP memoisation.
"""

from __future__ import annotations

import random
from copy import deepcopy

from game.cards import Card, CardType, deck_counts
from game.state import PlayerState


# ── Public API ──────────────────────────────────────────────────────────

def decide_action(
    player: PlayerState,
    remaining_deck: list[Card],
    n_sims: int = 5_000,
) -> dict:
    """Recommend flip or hold for the human player.

    Returns
    -------
    dict with keys:
        action           : "flip" | "hold"
        ev_flip          : float
        ev_hold          : float
        bust_probability : float
    """
    if player.is_busted:
        return {
            "action": "hold",
            "ev_flip": 0.0,
            "ev_hold": 0.0,
            "bust_probability": 1.0,
        }

    ev_h = float(player.round_score())
    p_bust = bust_probability(player, remaining_deck)

    if not remaining_deck:
        return {
            "action": "hold",
            "ev_flip": 0.0,
            "ev_hold": ev_h,
            "bust_probability": 0.0,
        }

    ev_f = monte_carlo_ev_flip(player, remaining_deck, n_sims)

    return {
        "action": "flip" if ev_f > ev_h else "hold",
        "ev_flip": round(ev_f, 2),
        "ev_hold": round(ev_h, 2),
        "bust_probability": round(p_bust, 4),
    }


# ── Bust probability (exact) ───────────────────────────────────────────

def bust_probability(player: PlayerState, remaining_deck: list[Card]) -> float:
    """Exact probability that the next card causes a bust."""
    total = len(remaining_deck)
    if total == 0:
        return 0.0
    counts = deck_counts(remaining_deck)
    bust_cards = sum(
        count
        for card, count in counts.items()
        if card.card_type == CardType.NUMBER and card.value in player.number_values
    )
    # A bust only happens if you have no second chances
    # With second chances the "bust" is absorbed, so effective bust prob
    # from the scoring perspective is 0 for that draw
    if player.second_chances > 0:
        return 0.0  # next duplicate won't end the round
    return bust_cards / total


def raw_bust_probability(player: PlayerState, remaining_deck: list[Card]) -> float:
    """Probability of drawing a duplicate number (ignoring second chances)."""
    total = len(remaining_deck)
    if total == 0:
        return 0.0
    counts = deck_counts(remaining_deck)
    bust_cards = sum(
        count
        for card, count in counts.items()
        if card.card_type == CardType.NUMBER and card.value in player.number_values
    )
    return bust_cards / total


# ── Monte Carlo EV ──────────────────────────────────────────────────────

def monte_carlo_ev_flip(
    player: PlayerState,
    remaining_deck: list[Card],
    n_sims: int = 5_000,
) -> float:
    """Estimate the EV of flipping one more card via Monte Carlo.

    Each simulation:
      1. Draw one random card from the remaining deck.
      2. Resolve it (bust / bonus / number / etc.).
      3. Continue playing with a heuristic strategy until hold or bust.
      4. Record the final round score.
    """
    if not remaining_deck:
        return 0.0

    total_score = 0.0
    for _ in range(n_sims):
        score = _simulate_from(player, list(remaining_deck))
        total_score += score
    return total_score / n_sims


def _simulate_from(player: PlayerState, deck: list[Card]) -> float:
    """Simulate one full play-out starting with one mandatory flip."""
    random.shuffle(deck)

    # Copy mutable player fields
    number_vals = set(player.number_values)
    bonus_tot = player.bonus_total
    has_mult = player.has_multiplier
    second_ch = player.second_chances
    n_held = len(player.held_cards)

    def _current_score() -> float:
        base = sum(number_vals) + bonus_tot
        if len(number_vals) >= 7:
            base += 15
        if has_mult:
            base *= 2
        return float(base)

    first_draw = True
    while deck:
        card = deck.pop()

        if card.card_type == CardType.NUMBER:
            if card.value in number_vals:
                if second_ch > 0:
                    second_ch -= 1  # second chance absorbs the bust
                else:
                    return 0.0  # busted
            else:
                number_vals.add(card.value)
                n_held += 1
        elif card.card_type == CardType.BONUS:
            bonus_tot += card.value
            n_held += 1
        elif card.card_type == CardType.MULTIPLIER:
            has_mult = True
            n_held += 1
        elif card.card_type == CardType.SECOND_CHANCE:
            second_ch += 1
            n_held += 1
        elif card.card_type in (CardType.FREEZE, CardType.TAKE3):
            # In a simulation these don't change our own score
            pass

        # Check 7-card bonus trigger
        if len(number_vals) >= 7:
            return _current_score()

        first_draw = False

        # Heuristic: should we keep going?
        if not _should_continue(number_vals, bonus_tot, has_mult, second_ch, deck):
            break

    return _current_score()


def _should_continue(
    number_vals: set[int],
    bonus_tot: int,
    has_mult: bool,
    second_ch: int,
    deck: list[Card],
) -> bool:
    """Heuristic: decide whether to keep flipping in a simulation."""
    if not deck:
        return False

    unique = len(number_vals)
    base = sum(number_vals) + bonus_tot
    if unique >= 7:
        return False  # already have the bonus
    if has_mult:
        base *= 2
    if unique >= 7:
        base += 15 * (2 if has_mult else 1)

    # Bust probability
    total = len(deck)
    bust_count = sum(
        1 for c in deck
        if c.card_type == CardType.NUMBER and c.value in number_vals
    )

    effective_bust = bust_count / total if total > 0 else 1.0
    if second_ch > 0:
        effective_bust = 0.0  # protected

    # Adaptive threshold based on number of unique cards
    # Incentivise reaching 7 for the bonus
    if unique <= 2:
        threshold = 0.60
    elif unique <= 4:
        threshold = 0.45
    elif unique == 5:
        threshold = 0.40
    elif unique == 6:
        threshold = 0.30  # push for the 7-card bonus
    else:
        threshold = 0.20

    return effective_bust < threshold
