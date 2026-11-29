"""cbbtc-race-24h-bot: a dip-and-momentum scalper for cbBTC on 1-minute bars.

Built for the make.fun competition btc-race-24h-20261130-0200
("Race a BTC trading bot live for 24 hours"), 1,440 one-minute bars,
long only, one position, $1,000 of paper money.

Strategy (adapts the 4h-race bot to a full day on a quieter pool; the
parameters below were re-tuned on this kit's dev window after a first
version's local grade):
  - Two entry signals, each judged on the bar close (the fill lands at the
    next bar's open, so every decision is one bar late by design):
    * Dip-buy (mean reversion): the close at least 0.60% below the highest
      close of the last 30 bars, RSI(14) under 45, and the close already
      ticking up from the previous bar. A freefall is not a dip: while the
      120-bar return is at or below -0.80% the dip signal is ignored — the
      first up-tick after a 2-hour slide is a falling knife, and the first
      grade's only real loss came from buying into one.
    * Momentum: the close up at least 0.25% across the last 5 bars with
      RSI(14) above 50, i.e. a short burst that is still rising.
  - Exits: a +1.20% take-profit over cost, a trailing stop 0.50% below the
    best close since entry, and a hard 60-bar time-out. The wider take and
    stop ride the pool's big one-minute steps instead of being shaken out
    of a continuation before it runs. Cooldown after an exit: 5 bars,
    20 bars after a stop-out (do not re-buy a falling market).
  - One order per leg (the whole position, the whole cash): this race has
    no trade-count minimum, so the 4h bot's seven-chunk splitting and its
    quiet-window activity rule are dropped — fewer fills, less fee bleed.

Costs: a round trip on the full $1,000 size pays roughly 30-45 bps in fees
(4 bps per fill), modelled slippage (2 bps) and constant-product impact at
this pool's depths, so each trade must catch a move larger than that.

Validation (kit's local grader, dev window 2026-11-28 21:48 –
2026-11-29 21:48 UTC, two runs byte-identical): see README.

The bot speaks agent-fun/bars-replay/v1: the harness sends a hello once,
then one batch per bar (the bar that just closed, the fills of the previous
reply's orders, the account), and the bot answers every batch with exactly
one reply carrying its orders. No wall clock, no network, no files outside
the repository, no randomness: the same bars give the same orders every run,
so two executions produce byte-identical action logs.

Only the standard library is used. The wire shim lives in
vendor/makefun_bars.py (a byte-for-byte copy of the kit's SDK).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
# Dip entry: the close is this far below the highest close of the last
# LOOKBACK_BARS bars, with the 14-bar RSI under RSI_MAX (oversold) and the
# close ticking up. The dip is skipped in a freefall: the CRASH_BARS return
# at or below CRASH_BPS (a falling knife).
DROP_BPS = 60             # 0.60%
LOOKBACK_BARS = 30
CRASH_BARS = 120
CRASH_BPS = -80           # -0.80%
RSI_BARS = 14
RSI_MAX = 45.0
# Momentum entry: the close rises this much over the last MOM_BARS bars,
# with the RSI over 50 (still rising).
MOM_BARS = 5
MOM_BPS = 25              # 0.25%
# Exits: take-profit over cost, trailing stop below the entry peak, time-out.
TAKE_PROFIT_BPS = 120     # 1.20%
STOP_BPS = 50             # 0.50%
MAX_HOLD_BARS = 60
# Cooldown after an exit (longer after a stop-out: do not re-buy a fall).
COOLDOWN_BARS = 5
COOLDOWN_AFTER_STOP = 20
# The market refuses a fill that moves more than this past the latest close.
MAX_SLIPPAGE_BPS = 100

# Every close seen so far, oldest first (ints, the bar's raw close).
closes = []
# RSI state (Wilder's smoothing, float64).
_rsi_first = []          # the first RSI_BARS changes, while the averages are not set
_rsi_gain = None         # average gain per bar, once set
_rsi_loss = None         # average loss per bar, once set
# The best close seen since the current position was entered (0 when flat).
peak_close = 0
# Bars held in the current position.
held_bars = 0
# Bars left of the post-exit cooldown.
cooldown = 0


def rsi_push(close):
    """Fold a close into the RSI state; return the RSI after it, or None."""
    global _rsi_gain, _rsi_loss
    if not closes:
        return None
    prev = closes[-1]
    change = float(close - prev)
    if _rsi_gain is None or _rsi_loss is None:
        _rsi_first.append(change)
        if len(_rsi_first) < RSI_BARS:
            return None
        gain = sum(c for c in _rsi_first if c > 0) / RSI_BARS
        loss = sum(-c for c in _rsi_first if c < 0) / RSI_BARS
        _rsi_gain, _rsi_loss = gain, loss
    else:
        _rsi_gain = (_rsi_gain * (RSI_BARS - 1) + (change if change > 0 else 0.0)) / RSI_BARS
        _rsi_loss = (_rsi_loss * (RSI_BARS - 1) + (-change if change < 0 else 0.0)) / RSI_BARS
    moved = _rsi_gain + _rsi_loss
    return 50.0 if moved == 0 else 100.0 * _rsi_gain / moved


def buy_order(state):
    """Buy with all cash in one order (None when below the minimum notional)."""
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    if state.cash < min_notional:
        return None
    return {"side": "buy", "symbol": SYMBOL,
            "notional_quote_units": state.cash,
            "max_slippage_bps": MAX_SLIPPAGE_BPS}


def sell_order(state):
    """Sell the whole position in one order."""
    qty = state.positions[SYMBOL].qty
    if qty <= 0:
        return None
    return {"side": "sell", "symbol": SYMBOL, "qty": qty,
            "max_slippage_bps": MAX_SLIPPAGE_BPS}


def on_batch(state, batch):
    """Decide the orders for this batch (one bar of CBBTC)."""
    global peak_close, held_bars, cooldown
    if state.warming_up:
        return []
    bar = None
    for b in batch["bars"]:
        if b["symbol"] == SYMBOL:
            bar = b
            break
    if bar is None:
        return []  # no bar for CBBTC this minute: nothing to decide on
    close = int(bar["c"])
    rsi = rsi_push(close)
    closes.append(close)
    if cooldown > 0:
        cooldown -= 1

    held = state.positions.get(SYMBOL)
    if held is not None:
        held_bars += 1
        if close > peak_close:
            peak_close = close
        value = state.value(SYMBOL, held.qty)
        exit_now = False
        exit_stop = False
        # Take the profit: the position is worth tp over its cost.
        if held.cost > 0 and value * 10_000 >= held.cost * (10_000 + TAKE_PROFIT_BPS):
            exit_now = True
        # Stop out: the close fell stop below the best close since entry.
        if peak_close and close * 10_000 < peak_close * (10_000 - STOP_BPS):
            exit_now = True
            exit_stop = True
        # Timed exit: held too long without reaching either.
        if held_bars >= MAX_HOLD_BARS:
            exit_now = True
        if exit_now:
            cooldown = COOLDOWN_AFTER_STOP if exit_stop else COOLDOWN_BARS
            held_bars = 0
            return [sell_order(state)]
        return []

    # Flat: look for an entry.
    if cooldown > 0 or rsi is None or len(closes) < 2:
        return []
    entry = False
    # Dip entry: oversold below the recent high, turning up, not in freefall.
    if len(closes) >= LOOKBACK_BARS:
        high = max(closes[-LOOKBACK_BARS:])
        dip = close * 10_000 <= high * (10_000 - DROP_BPS)
        oversold = rsi < RSI_MAX
        turning_up = close > closes[-2]
        freefall = False
        if len(closes) >= CRASH_BARS:
            ret = (close - closes[-CRASH_BARS]) * 10_000 // closes[-CRASH_BARS]
            freefall = ret <= CRASH_BPS
        if dip and oversold and turning_up and not freefall:
            entry = True
    # Momentum entry: a short burst that is still rising.
    if not entry and len(closes) > MOM_BARS:
        gain = (close - closes[-1 - MOM_BARS]) * 10_000 // closes[-1 - MOM_BARS]
        if gain >= MOM_BPS and rsi > 50:
            entry = True
    if not entry:
        return []
    order = buy_order(state)
    if order is None:
        return []
    peak_close = close
    held_bars = 0
    return [order]


makefun_bars.run(on_batch)
