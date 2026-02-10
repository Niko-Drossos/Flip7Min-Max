"""Streamlit front end for multiplayer Flip 7."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from game.cards import Card, CardType, DECK_SIZE
from game.engine import GameEngine
from game.state import PlayerState
from solver.ev_solver import decide_action, bust_probability, raw_bust_probability

# ── Page config ─────────────────────────────────────────────────────────
st.set_page_config(page_title="Flip 7", layout="wide")

# ── Global CSS: animations + card styling ───────────────────────────────
st.markdown("""
<style>
/* ── keyframes ───────────────────────────────────────── */
@keyframes fadeSlideIn {
    from { opacity: 0; transform: translateY(8px); }
    to   { opacity: 1; transform: translateY(0); }
}
@keyframes popIn {
    0%   { opacity: 0; transform: scale(0.7); }
    70%  { transform: scale(1.05); }
    100% { opacity: 1; transform: scale(1); }
}
@keyframes pulseBorder {
    0%, 100% { box-shadow: 0 0 0 0 rgba(231,76,60,0.5); }
    50%      { box-shadow: 0 0 0 6px rgba(231,76,60,0); }
}
@keyframes freezePulse {
    0%, 100% { box-shadow: 0 0 0 0 rgba(52,152,219,0.5); }
    50%      { box-shadow: 0 0 0 8px rgba(52,152,219,0); }
}
@keyframes gentleFade {
    from { opacity: 0; }
    to   { opacity: 1; }
}

/* ── card chip (shared base) ─────────────────────────── */
.card-chip {
    text-align: center;
    padding: 10px 6px;
    border-radius: 10px;
    border: 2px solid;
    font-size: 1.15em;
    font-weight: 700;
    animation: popIn 0.35s ease-out both;
    /* placeholder-friendly: fixed aspect for future card images */
    min-height: 48px;
    display: flex;
    align-items: center;
    justify-content: center;
}
.card-chip .card-img {
    width: 100%;
    border-radius: 6px;
}
.card-number  { border-color: #2980b9; background: #eaf2f8; color: #2c3e50; }
.card-bonus   { border-color: #27ae60; background: #eafaf1; color: #27ae60; }
.card-special { border-color: #f39c12; background: #fef9e7; color: #f39c12; }
.card-bust    { border-color: #e74c3c; background: #fdecea; color: #e74c3c;
                animation: popIn 0.35s ease-out both, pulseBorder 1s ease 0.35s 3; }

/* ── alert banners ───────────────────────────────────── */
.freeze-banner {
    background: linear-gradient(135deg, #1a3a5c, #2980b9);
    color: white;
    padding: 18px 24px;
    border-radius: 12px;
    text-align: center;
    font-size: 1.3em;
    font-weight: 700;
    margin: 12px 0;
    animation: fadeSlideIn 0.5s ease-out both;
}
.freeze-banner .sub { font-size: 0.7em; font-weight: 400; opacity: 0.85; }

.bust-banner {
    background: linear-gradient(135deg, #78281f, #e74c3c);
    color: white;
    padding: 18px 24px;
    border-radius: 12px;
    text-align: center;
    font-size: 1.3em;
    font-weight: 700;
    margin: 12px 0;
    animation: fadeSlideIn 0.5s ease-out both;
}

/* ── player row ──────────────────────────────────────── */
.player-row {
    animation: fadeSlideIn 0.4s ease-out both;
}
.player-frozen {
    opacity: 0.65;
    position: relative;
}
.frozen-badge {
    display: inline-block;
    background: #2980b9;
    color: white;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 0.8em;
    font-weight: 600;
    animation: freezePulse 1.5s ease infinite;
}
.busted-badge {
    display: inline-block;
    background: #e74c3c;
    color: white;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 0.8em;
    font-weight: 600;
}
.holding-badge {
    display: inline-block;
    background: #27ae60;
    color: white;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 0.8em;
    font-weight: 600;
}

/* ── event recap ─────────────────────────────────────── */
.event-recap {
    background: #1e1e2e;
    border-left: 4px solid #f39c12;
    padding: 12px 16px;
    border-radius: 0 8px 8px 0;
    margin: 10px 0;
    animation: fadeSlideIn 0.5s ease-out both;
    font-size: 0.95em;
}
.event-recap .ev-line {
    padding: 2px 0;
}

/* gentle section fade */
.section-fade {
    animation: gentleFade 0.4s ease-out both;
}
</style>
""", unsafe_allow_html=True)

# ── Session-state defaults ──────────────────────────────────────────────
if "phase" not in st.session_state:
    st.session_state.phase = "setup"
if "engine" not in st.session_state:
    st.session_state.engine = None
if "last_ai_events" not in st.session_state:
    st.session_state.last_ai_events = []


# ═══════════════════════════════════════════════════════════════════════
#  CARD RENDERING  (swap this for images later)
# ═══════════════════════════════════════════════════════════════════════

def _card_html(card: Card, is_bust: bool = False, image_path: str | None = None) -> str:
    """Return the HTML for a single card chip.

    When *image_path* is provided the chip shows the image instead of text.
    This is the single function to update once card art is available.
    """
    if is_bust:
        css_class = "card-chip card-bust"
    elif card.card_type == CardType.NUMBER:
        css_class = "card-chip card-number"
    elif card.card_type in (CardType.BONUS, CardType.MULTIPLIER):
        css_class = "card-chip card-bonus"
    else:
        css_class = "card-chip card-special"

    if image_path:
        inner = f'<img class="card-img" src="{image_path}" alt="{card.display_name()}">'
    else:
        inner = card.display_name()

    return f'<div class="{css_class}">{inner}</div>'


# ═══════════════════════════════════════════════════════════════════════
#  SETUP PHASE
# ═══════════════════════════════════════════════════════════════════════

def _render_setup():
    st.title("Flip 7 — Game Setup")

    num_players = st.slider("Number of players", 2, 8, 4)
    target_score = st.number_input("Target score", 50, 500, 200, step=50)

    col_a, col_b = st.columns(2)
    with col_a:
        persistent_deck = st.toggle(
            "♻️ Persistent Deck",
            value=False,
            help="When enabled the deck carries over between rounds instead of "
                 "reshuffling each round. A fresh deck is only shuffled when the "
                 "pile runs out. This changes strategy significantly as you can "
                 "track which cards have already been played.",
        )

    st.markdown("---")
    configs: list[dict] = []

    for i in range(num_players):
        cols = st.columns([2, 1, 2])
        with cols[0]:
            default_name = "You" if i == 0 else f"Bot {i}"
            name = st.text_input(f"Player {i+1} name", default_name, key=f"name_{i}")
        with cols[1]:
            is_human = st.checkbox("Human", value=(i == 0), key=f"human_{i}")
        with cols[2]:
            if is_human:
                risk = 0.5
                st.write("(human)")
            else:
                labels = {0.0: "Very Safe", 0.25: "Cautious", 0.5: "Balanced",
                          0.75: "Risky", 1.0: "Reckless"}
                risk = st.select_slider(
                    "Risk",
                    options=[0.0, 0.25, 0.5, 0.75, 1.0],
                    value=0.5,
                    format_func=lambda v: labels[v],
                    key=f"risk_{i}",
                )
        configs.append({"name": name, "is_human": is_human, "risk_tolerance": risk})

    st.markdown("---")
    if st.button("Start Game", use_container_width=True):
        engine = GameEngine(
            configs,
            target_score=int(target_score),
            persistent_deck=persistent_deck,
        )
        engine.start_round()
        engine.run_ai_turns()
        st.session_state.engine = engine
        st.session_state.phase = "playing"
        st.session_state.last_ai_events = []
        st.rerun()


# ═══════════════════════════════════════════════════════════════════════
#  PLAYING PHASE
# ═══════════════════════════════════════════════════════════════════════

def _render_playing():
    engine: GameEngine = st.session_state.engine

    st.title(f"Flip 7 — Round {engine.round_number}")
    deck_label = "  ♻️ Persistent Deck" if engine.persistent_deck else ""
    st.caption(f"First to {engine.target_score} points wins{deck_label}")

    # ── Sidebar: remaining deck ─────────────────────────────────────────
    with st.sidebar:
        _render_sidebar(engine)

    # ── Freeze / bust alerts for the human ──────────────────────────────
    human_players = [p for p in engine.players if p.is_human]
    for hp in human_players:
        if hp.is_frozen:
            freezer = _find_freezer(engine, hp.name)
            st.markdown(
                f'<div class="freeze-banner">'
                f'❄️ {hp.name}, you were FROZEN{" by " + freezer if freezer else ""}!<br>'
                f'<span class="sub">Your score of {hp.round_score()} points is locked in for this round.</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        if hp.is_busted:
            st.markdown(
                f'<div class="bust-banner">'
                f'💥 {hp.name} BUSTED! Score is 0 this round.'
                f'</div>',
                unsafe_allow_html=True,
            )

    # ── AI event recap ──────────────────────────────────────────────────
    ai_events = st.session_state.last_ai_events
    if ai_events:
        _render_event_recap(ai_events)
        st.session_state.last_ai_events = []

    # ── Scoreboard ──────────────────────────────────────────────────────
    _render_scoreboard(engine)

    st.markdown("---")

    # ── All player hands ────────────────────────────────────────────────
    for p in engine.players:
        _render_player_hand(p, is_current=(p.player_id == engine.current_player_idx and engine.round_active))

    st.markdown("---")

    # ── Human turn controls ─────────────────────────────────────────────
    player = engine.current_player()
    if player.is_human and engine.round_active and player.is_active():
        if engine.pending_action:
            _render_target_selection(engine, player)
        else:
            _render_turn_controls(engine, player)
    elif not engine.round_active:
        st.session_state.phase = "round_over"
        st.rerun()

    # ── Event log ───────────────────────────────────────────────────────
    with st.expander("Full Game Log", expanded=False):
        for ev in engine.events:
            st.text(ev)


def _render_sidebar(engine: GameEngine):
    st.header("Remaining Deck")
    remaining = engine.remaining_deck_counts()

    # ── Number cards (numerically sorted) ───────────────────────────────
    st.subheader("Number Cards")
    values = list(range(13))
    counts = [remaining.get(Card(CardType.NUMBER, v), 0) for v in values]
    df = pd.DataFrame({"Value": values, "Cards": counts})
    st.bar_chart(df, x="Value", y="Cards", height=220)

    # ── Special cards ───────────────────────────────────────────────────
    st.subheader("Special Cards")
    specials = {
        "❄️ Freeze": remaining.get(Card(CardType.FREEZE), 0),
        "🃏 Take 3": remaining.get(Card(CardType.TAKE3), 0),
        "🔄 2nd Chance": remaining.get(Card(CardType.SECOND_CHANCE), 0),
    }
    for label, cnt in specials.items():
        st.write(f"{label}: **{cnt}**")

    # ── Bonus cards ─────────────────────────────────────────────────────
    st.subheader("Bonus Cards")
    for bv in (2, 4, 6, 8, 10):
        cnt = remaining.get(Card(CardType.BONUS, bv), 0)
        st.write(f"+{bv}: **{cnt}**")
    cnt = remaining.get(Card(CardType.MULTIPLIER), 0)
    st.write(f"×2: **{cnt}**")

    if engine.persistent_deck:
        st.caption(f"♻️ {len(engine.deck)} / {DECK_SIZE} (persistent)")
    else:
        st.caption(f"{len(engine.deck)} / {DECK_SIZE} cards remaining")


def _render_scoreboard(engine: GameEngine):
    st.markdown('<div class="section-fade">', unsafe_allow_html=True)
    cols = st.columns(len(engine.players))
    for i, p in enumerate(engine.players):
        with cols[i]:
            marker = " 👈" if (p.player_id == engine.current_player_idx and engine.round_active) else ""
            st.metric(
                label=f"{p.name}{marker}",
                value=f"{p.total_score} pts",
                delta=f"+{p.round_score()} this round" if not p.is_busted else "Busted",
                delta_color="normal" if not p.is_busted else "off",
            )
            # Status badge
            if p.is_frozen:
                st.markdown('<span class="frozen-badge">❄️ FROZEN</span>', unsafe_allow_html=True)
            elif p.is_busted:
                st.markdown('<span class="busted-badge">💥 BUSTED</span>', unsafe_allow_html=True)
            elif p.is_holding:
                st.markdown('<span class="holding-badge">✋ HOLDING</span>', unsafe_allow_html=True)
            elif p.is_active():
                st.caption("Active")
    st.markdown('</div>', unsafe_allow_html=True)


def _render_player_hand(player: PlayerState, is_current: bool):
    # Row wrapper
    frozen_cls = " player-frozen" if player.is_frozen else ""
    st.markdown(f'<div class="player-row{frozen_cls}">', unsafe_allow_html=True)

    label = f"**{player.name}**"
    if is_current:
        label += " — your turn"
    if player.is_frozen:
        label += " ❄️"
    if player.is_busted:
        label += " 💥"

    st.markdown(label)

    if not player.held_cards:
        st.caption("No cards yet")
        st.markdown('</div>', unsafe_allow_html=True)
        return

    cols = st.columns(min(len(player.held_cards), 14))
    for i, card in enumerate(player.held_cards):
        with cols[i % 14]:
            is_bust = player.is_busted and i == len(player.held_cards) - 1
            st.markdown(_card_html(card, is_bust=is_bust), unsafe_allow_html=True)

    # Second chance indicator
    if player.second_chances > 0:
        st.caption(f"🔄 Second Chances: {player.second_chances}")

    st.markdown('</div>', unsafe_allow_html=True)


def _render_event_recap(events: list[str]):
    """Show a compact recap of what happened during AI turns."""
    # Filter to interesting events (skip round markers and indent-only lines)
    important = [e for e in events if e.strip() and not e.startswith("──")]
    if not important:
        return
    lines_html = "".join(f'<div class="ev-line">{e}</div>' for e in important[-8:])
    st.markdown(
        f'<div class="event-recap">'
        f'<strong>While you waited…</strong>'
        f'{lines_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_turn_controls(engine: GameEngine, player: PlayerState):
    st.subheader("Your Turn")

    # Decision analysis
    remaining_deck = list(engine.deck)
    decision = decide_action(player, remaining_deck)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Score (hold)", player.round_score())
    c2.metric("EV of Flip", f"{decision['ev_flip']:.1f}")
    c3.metric(
        "Bust Risk",
        f"{raw_bust_probability(player, remaining_deck):.1%}"
        + (" 🛡️" if player.second_chances > 0 else ""),
    )
    c4.metric(
        "Recommendation",
        decision["action"].upper(),
        delta=f"{decision['ev_flip'] - decision['ev_hold']:+.1f} EV",
        delta_color="normal" if decision["action"] == "flip" else "off",
    )

    # Buttons
    btn1, btn2 = st.columns(2)
    with btn1:
        if st.button("🃏 Flip", use_container_width=True):
            result = engine.do_flip()
            if result.needs_target:
                st.rerun()
            else:
                ai_evts = engine.run_ai_turns()
                st.session_state.last_ai_events = ai_evts
                if not engine.round_active:
                    st.session_state.phase = "round_over"
                st.rerun()
    with btn2:
        if st.button("✋ Hold", use_container_width=True):
            engine.do_hold()
            ai_evts = engine.run_ai_turns()
            st.session_state.last_ai_events = ai_evts
            if not engine.round_active:
                st.session_state.phase = "round_over"
            st.rerun()


def _render_target_selection(engine: GameEngine, player: PlayerState):
    card = engine.pending_action["card"]

    # Prominent action-card banner
    if card.card_type == CardType.FREEZE:
        st.markdown(
            f'<div class="freeze-banner">'
            f'❄️ You drew a FREEZE card!<br>'
            f'<span class="sub">Choose an opponent to freeze for the rest of this round.</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="bust-banner" style="background:linear-gradient(135deg,#7d3c98,#a569bd)">'
            f'🃏 You drew TAKE 3!<br>'
            f'<span class="sub">Choose an opponent — they must draw 3 cards immediately.</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

    targets = engine.active_targets(player.player_id)
    if not targets:
        st.warning("No valid targets available.")
        if st.button("Continue"):
            engine.pending_action = None
            engine._advance_turn()
            ai_evts = engine.run_ai_turns()
            st.session_state.last_ai_events = ai_evts
            if not engine.round_active:
                st.session_state.phase = "round_over"
            st.rerun()
        return

    target_names = [f"{t.name}  ({t.round_score()} pts)" for t in targets]
    chosen_display = st.radio("Target", target_names, horizontal=True)
    chosen_idx = targets[target_names.index(chosen_display)].player_id

    if st.button("Confirm Target", use_container_width=True, type="primary"):
        engine.resolve_pending(chosen_idx)
        ai_evts = engine.run_ai_turns()
        st.session_state.last_ai_events = ai_evts
        if not engine.round_active:
            st.session_state.phase = "round_over"
        st.rerun()


# ═══════════════════════════════════════════════════════════════════════
#  ROUND OVER / GAME OVER
# ═══════════════════════════════════════════════════════════════════════

def _render_round_over():
    engine: GameEngine = st.session_state.engine
    st.title(f"Round {engine.round_number} — Results")

    _render_scoreboard(engine)
    st.markdown("---")

    for p in engine.players:
        _render_player_hand(p, is_current=False)

    st.markdown("---")

    with st.expander("Game Log", expanded=True):
        for ev in engine.events:
            st.text(ev)

    if engine.game_over:
        st.session_state.phase = "game_over"
        st.rerun()
    else:
        if st.button("Next Round", use_container_width=True):
            engine.start_round()
            ai_evts = engine.run_ai_turns()
            st.session_state.last_ai_events = ai_evts
            st.session_state.phase = "playing"
            st.rerun()


def _render_game_over():
    engine: GameEngine = st.session_state.engine
    st.title("Game Over!")
    st.subheader(f"🏆 {engine.winner} wins!")

    _render_scoreboard(engine)
    st.markdown("---")

    with st.expander("Final Game Log"):
        for ev in engine.events:
            st.text(ev)

    if st.button("New Game", use_container_width=True):
        st.session_state.phase = "setup"
        st.session_state.engine = None
        st.rerun()


# ═══════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════

def _find_freezer(engine: GameEngine, victim_name: str) -> str | None:
    """Scan recent events to find who froze *victim_name*."""
    for ev in reversed(engine.events):
        if "froze" in ev and victim_name in ev:
            # Event format: "❄️ Attacker froze Victim (locked at X pts)"
            parts = ev.split(" froze ")
            if len(parts) == 2:
                return parts[0].replace("❄️", "").strip()
    return None


# ═══════════════════════════════════════════════════════════════════════
#  Router
# ═══════════════════════════════════════════════════════════════════════

phase = st.session_state.phase
if phase == "setup":
    _render_setup()
elif phase == "playing":
    _render_playing()
elif phase == "round_over":
    _render_round_over()
elif phase == "game_over":
    _render_game_over()
