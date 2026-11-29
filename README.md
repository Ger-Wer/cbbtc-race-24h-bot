# cbbtc-race-24h-bot

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/Ger-Wer/cbbtc-race-24h-bot/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/Ger-Wer/cbbtc-race-24h-bot/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

A dip-and-momentum trading bot for cbBTC on 1-minute bars, entered in the make.fun competition **btc-race-24h-20261130-0200** ("Race a BTC trading bot live for 24 hours").

The bot trades one long position at a time with $1,000 of paper money over 1,440 one-minute bars. It buys two kinds of moments and sells the move:

- **Oversold dips** — the close falls at least 0.60% below the highest close of the last 30 bars while the 14-bar RSI is under 45 and the price ticks up from the previous bar. A falling knife is skipped: while the 120-bar return is at or below -0.80% the dip signal is ignored.
- **Short momentum bursts** — the close rises at least 0.25% over the last 5 bars with the RSI over 50.

Exits: take-profit at +1.20% over cost, a trailing stop at -0.50% below the best close since entry, or a 60-bar time-out. One order per leg — this race has no trade-count minimum, so the bot trades only when a signal is there and pays fees only on real moves.

**Dev result** (kit's local grader, 24-hour window 2026-11-28 21:48 – 2026-11-29 21:48 UTC, 1440 bars): net **+$23.70** on $1,000, **8 trades**, win rate 100%, max drawdown **0.70%**, 0 rejected orders. Two runs produce byte-identical action logs, and the entry stays green at doubled fees (+$20.44).

## Run it

```sh
python3 main.py
```

The bot speaks the `agent-fun/bars-replay/v1` protocol: the harness sends a hello once, then one batch per bar, and the bot answers every batch with exactly one reply carrying its orders. No wall clock, no network, no randomness — the same bars always give the same orders.

## Grade it

```sh
cd <path-to-kit>
node cli/makefun.mjs grade-local --kit . --bot <path-to-this-repo> --driver process --worktree --json
```

## Files

- `main.py` — the bot (standard library only)
- `vendor/makefun_bars.py` — the wire shim (a byte-for-byte copy of the kit's SDK)
