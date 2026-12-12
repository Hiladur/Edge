# A-alerts-only PnL simulation: report

**Simulated, not real trades.** Rules were written in [RULES.md](RULES.md) before any result. Three data-quality rules were added after the first runs showed impossible results from drained pools (disclosed there). No strategy rule was changed.

- Universe: 102 grade-A cards (25 Nov–12 Dec ledger; first A card 2 Dec), 71 pools, 10 pools with no OHLCV (counted as stop-outs).
- Prices: CoinGecko onchain 15m OHLCV via the paid Analyst key on the server, never printed. $10k start, $1k a trade, +3% slippage, 1% fee each side.

## Headline
**No window reaches +20%. Every pre-declared rule set lost money in every 7-day window.** The out-of-sample result of the per-type optimised rules is **−47.2%**. Even rules optimised on the same 7 days (optimistic) only reach **+13.1%**.

## Baseline rule sets, every window
| Window | (a) half at 2x, rest 48h, stop −35% | (b) all out at 2x, stop −35% | (c) hold 24h |
|---|---|---|---|
| Last 7 days (5 Dec 23:00 → 12 Dec 23:00 IST) | 23 trades · -7,701 (-77.0%) · win 9% · exp -335/trade · maxDD -80.1% · skipped 39 | 39 trades · -7,741 (-77.4%) · win 13% · exp -198/trade · maxDD -80.1% · skipped 23 | 22 trades · -9,388 (-93.9%) · win 5% · exp -427/trade · maxDD -93.9% · skipped 40 |
| 02 Dec → 09 Dec 00:00 IST | 32 trades · -6,609 (-66.1%) · win 9% · exp -207/trade · maxDD -66.1% · skipped 36 | 43 trades · -3,706 (-37.1%) · win 23% · exp -86/trade · maxDD -37.7% · skipped 25 | 21 trades · -9,934 (-99.3%) · win 10% · exp -473/trade · maxDD -99.3% · skipped 47 |
| 03 Dec → 10 Dec 00:00 IST | 32 trades · -6,246 (-62.5%) · win 19% · exp -195/trade · maxDD -63.1% · skipped 42 | 45 trades · -3,817 (-38.2%) · win 22% · exp -85/trade · maxDD -48.2% · skipped 29 | 21 trades · -9,010 (-90.1%) · win 24% · exp -429/trade · maxDD -91.4% · skipped 53 |
| 04 Dec → 11 Dec 00:00 IST | 28 trades · -8,306 (-83.1%) · win 11% · exp -297/trade · maxDD -83.1% · skipped 43 | 32 trades · -7,142 (-71.4%) · win 12% · exp -223/trade · maxDD -73.0% · skipped 39 | 16 trades · -9,182 (-91.8%) · win 6% · exp -574/trade · maxDD -91.8% · skipped 55 |
| 05 Dec → 12 Dec 00:00 IST | 24 trades · -7,283 (-72.8%) · win 4% · exp -303/trade · maxDD -72.8% · skipped 38 | 40 trades · -6,834 (-68.3%) · win 15% · exp -171/trade · maxDD -72.4% · skipped 22 | 19 trades · -9,030 (-90.3%) · win 5% · exp -475/trade · maxDD -90.3% · skipped 43 |
| 06 Dec → 13 Dec 00:00 IST | 23 trades · -7,701 (-77.0%) · win 9% · exp -335/trade · maxDD -80.1% · skipped 39 | 39 trades · -7,741 (-77.4%) · win 13% · exp -198/trade · maxDD -80.1% · skipped 23 | 22 trades · -9,388 (-93.9%) · win 5% · exp -427/trade · maxDD -93.9% · skipped 40 |

Best window: (b) 2–9 Dec, −37.1%. Worst: (c) 2–9 Dec, −99.3%. "skipped" = no cash (positions tie up capital for 24–48h) or token already held.

## Per-type grid (user request)
The grid has 6 targets × 5 stops × 4 time exits, selected on net PnL in-sample (A cards before 5 Dec 11 PM IST), then applied unchanged out-of-sample. Full grid: [grid_results.csv](grid_results.csv).

| A-card type | In-sample n | OOS n | Rule chosen in-sample (target, stop, hours) | Trust |
|---|---|---|---|---|
| ALL (fallback) | 40 | 62 | 2x, −20%, 12h | ok |
| Cielo smart-money buy | 11 | 12 | 1.3x, −20%, 12h | ok-ish |
| Early launch | 6 | 10 | 1.5x, −50%, 12h | **too small** in-sample |
| Established pump | 4 | 5 | 1.3x, −20%, 12h | **too small** |
| Floor holders | 6 | 8 | 1.3x, −20%, 12h | **too small** in-sample |
| Fresh launch | 8 | 19 | 2x, −30%, 12h | borderline |
| Volume breakout | 5 | 8 | 3x, −20%, 24h | **too small** in-sample |

| Run | Trades | Net | Return | Net win % | Expectancy/trade | Max DD |
|---|---|---|---|---|---|---|
| In-sample (2–5 Dec) | 34 | −$225 | −2.3% | 24% | −$7 | −26.5% |
| **Out-of-sample (last 7 days)** | 52 | −$4,723 | **−47.2%** | 27% | −$91 | −68.8% |
| Optimised on the same data (optimistic) | 54 | +$1,306 | +13.1% | 33% | +$24 | −33.1% |

Charts: equity_a.png, equity_b.png, equity_c.png, equity_insample.png, equity_outofsample.png, equity_optimised_same_data.png. Trade lists (ticker, CA, alert time IST, entry MC, exit, PnL): [trades_last7d.md](trades_last7d.md).

## Why A cards lose (what this tells us)
- Most A cards are fresh/early launches on Solana, and many drained within hours (counted at $0 or at the stop). The big multi-x runners in the cases (SEPE, MEOWL, VEPE, TWO, CLAWDE) were graded **B or C**, not A. **The grade is not yet predictive of outcome.** That is a finding for the desk, not something to put in the pitch.
- A stop at −20% to −35% gets hit by the normal −27% to −55% shakeouts seen in the winners (CLAWDE, HERMES, TWO).
- Recommendation: don't publish a PnL claim. If anything, publish "we tested it honestly and the grade needs work", or re-test on the actionable-topic cards (🎯 / ⏳) once their outcomes fill.
