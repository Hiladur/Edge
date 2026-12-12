# A-alerts-only PnL simulation — pre-declared rules
Written 12 Dec 2026, 11:08 PM IST, BEFORE any result was computed. Not to be tuned afterwards.

**Simulated, not real trades.** Outcomes are reconstructed from CoinGecko onchain (GeckoTerminal) 15-minute OHLCV for the pool named on the card.

## Universe
- Every card logged with grade **A** in the desk's outcome ledger (/workspace/dexscreen/ledger_outcomes/outcomes.sqlite), test cards excluded.
- One open position per token: a repeat A card on a token we already hold is skipped (counted as "skipped – already held").
- Starting balance **$10,000**. A trade is skipped if free cash < trade size ("skipped – no cash"). Cash returns at exit time.

## Prices
- Alert price = close of the last 15m candle at or before the card time.
- Entry = alert price × 1.03 (3% slippage). Fee 1% of notional on entry and 1% on every exit.
- Stops and targets are checked on candle lows/highs. If one candle touches both stop and target, the **stop is assumed to fill first** (conservative). Stop fills at exactly −35% of entry (no gap protection credit), target fills at exactly 2× entry.
- No candle data at all for the pool → trade counted as a **stop-out at −35%** (conservative).
- Data ends before the time exit (pool died or the horizon is still in the future) → exit at the last available close; trades whose horizon is still in the future are flagged "marked to market".

## Rule sets
- **(a) Half at 2x:** $1,000 per alert. Stop −35%. Sell half at 2×, the rest at the 48h time exit (stop still active on the remaining half, at the same −35% level).
- **(b) Full at 2x:** $1,000 per alert. Stop −35%. Sell everything at 2×; otherwise exit at 48h close.
- **(c) Hold 24h:** $1,000 per alert. No stop, no target. Exit at the 24h close.

## Windows
- "Last 7 days": alerts from 5 Dec 2026 23:00 IST to 12 Dec 2026 23:00 IST.
- Rolling 7-day windows: one starting at 00:00 IST on each day from the first A alert's day, each with a fresh $10,000, covering alerts in that window; trades are held to their own exit even past the window end.
- Every window's result is reported, best and worst included. If no window reaches +20%, the report says so plainly.
- Clarification (declared before computing): for a grid rule with no stop, a missing price path counts as a −50% loss; with a stop, at that stop. Equity curves and max drawdown use realised cash + open positions at cost, stepped at each exit.

## Data-quality addendum (added 12 Dec ~11:25 PM IST AFTER a first run showed impossible results — disclosed, not a strategy change)
The first run produced +3,813,410% for rule (a) because three Solana pools (GTA 7 VII, LXM, FYRO) printed absurd last trades after their liquidity was drained (a dust trade into an empty pool shows a huge USD price). Two mechanical, conservative data rules now apply to every rule set and every window identically:
1. **Spike filter:** a single 15m candle whose high is more than 10x both the previous and the next candle's close is treated as a bad tick: its high is capped at the larger of its open and close.
2. **Dead pool:** if a pool's last trade is more than 6h before the time exit (and the horizon is in the past), the remaining position is valued at **$0** (drained pool), not at the last print.
The strategy rules (sizes, targets, stops, time exits, slippage, fees, windows, selection metric) are unchanged.
3. **Drain-print filter (added after the second run, same reason):** a candle whose high is more than 20x its own open/close, or that closes more than 20x above its open with no dip, is a drained-pool print and is capped at max(open, close). This removed a remaining +4,233x artifact on GTA 7 VII (Solana), whose pool was drained.
4. **Dust-candle filter (added after the third run):** 15m candles with under $50 of volume are ignored (the GTA 7 VII drain print was a $20 candle at 600,000x the prior price). If that leaves a pool without trades for 6h+ before the exit, rule 2 values the rest at $0.
