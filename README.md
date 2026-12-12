# Long Tail Desk

**An action-first Solana memecoin alert desk that only pings when there's something to do.**

Most memecoin alert bots stream information. Long Tail Desk only sends a card when it can name an action: *enter near a named
support*, *wait for a retest*, *wait for a pullback into a zone*, or *take profit, it has doubled*. Every card puts the
numbers a trader needs first (age, chain, MC, ATH distance, liquidity, 1h and 24h volume), names the risk in one line, and
ends with the action and the real support level it is based on. Tokens with nothing to do are dropped and never sent.

Track: **Trading & Financial Markets** (CoinGecko API × Superteam "Long Tail" hackathon, Dec 2026).

> Data by [CoinGecko](https://www.coingecko.com/en/api) (CoinGecko API / GeckoTerminal onchain data). Not financial advice.

## Screenshots

Real cards from the production desk (chat IDs and wallet labels removed), each with the logged market-cap peak after the alert (not trade profit), and a real run of the offline replay.

**🎯 Buy now**: volume rising and bouncing off support, with the 📋 Copy CA button
![Buy now card](docs/screenshots/01_buy_now.png)

**⏳ Waiting for trigger**: the action names the support level to wait for
![Waiting card](docs/screenshots/02_waiting.png)

**🏁 Exits & updates**: doubling follow-ups (+200% / 3x)
![Follow-up cards](docs/screenshots/03_followup.png)

**Dry run**: `python run.py scan --replay` (DRY_RUN console output)
![Dry run](docs/screenshots/04_dry_run.png)

## Quick start (about 2 minutes, no key needed)

```bash
git clone https://github.com/Lukmon87/solana-alert-desk.git && cd solana-alert-desk
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt        # pytest only. The desk itself is pure Python stdlib (3.10+)
cp .env.example .env                   # optional; every value may stay empty for a dry run

python run.py scan --replay            # offline: recorded CoinGecko responses in fixtures/gt, prints cards
python run.py scan                     # live: CoinGecko onchain data, prints cards (DRY_RUN=1 is the default)
python -m pytest -q tests              # 33 offline tests (network is blocked inside tests)
```

* With no `COINGECKO_API_KEY`, the desk uses the free public GeckoTerminal API (CoinGecko's onchain API, ~30 calls/min).
  One scan is about 7 calls.
* With a key (Analyst or higher), every call goes to `pro-api.coingecko.com/api/v3/onchain/...` through the production
  pacing client, `desk/cg_pro.py`. It has a daily credit cap, a 450/min limiter, back-off on 429/5xx and a free-API fallback.
  The key is never logged.
* To post to Telegram, set `DRY_RUN=0`, `TG_ALERT_BOT_TOKEN`, `TG_GROUP_CHAT_ID` and the `TG_TOPIC_*` thread ids, then run
  `python run.py loop`.
* Thresholds: `config.example.json` holds **placeholder** gates (min MC $50k, min liquidity, buy-led share, support distance).
  The production grading thresholds are private and not in this repo. Copy the file to `config.json` to tune it.

## What a card looks like (real output of `python run.py scan --replay`)

```
⏳ Waiting for trigger

🟢 **$QEPE** · QEPE
⏱ 44h · SOL · MC $367k · ATH $1.32M (−72%) · Liq $64.6k (18% of mcap) · Vol 1h $32k · 24h $1.18M
📈 Buyers 56% of 1h trades (288 buys / 225 sells)
🛡 Support $154k–$166k (4h swing low, 121% away)
⚠️ LP lock unverifiable (pump.fun)
⚠️ Thin pool: ~$1k per trade for 3% slippage — size small
📋 Action: Wait for a pullback into $154k–$166k (4h swing low)
🔗 [Chart](https://www.geckoterminal.com/solana/pools/ctAdHpqLb6XFdKMjhKHRnv28uP6pe3f66ABUDv7CKhG) · [DexScreener](https://dexscreener.com/solana/ctAdHpqLb6XFdKMjhKHRnv28uP6pe3f66ABUDv7CKhG) · [X search](https://x.com/search?q=A5uLjxNRJEJeR7gUGYGJJePXkFC6Wijq7neJnh3s5AaL)
CA: `A5uLjxNRJEJeR7gUGYGJJePXkFC6Wijq7neJnh3s5AaL`
$QEPE #Waiting #SOL
Data by CoinGecko · Not financial advice.
```

Card rules enforced in code:
* The support line always names the level and its timeframe.
* A run up *through* a zone is a **breakout → "wait for retest"**, never a "bounce". A bounce needs a real pullback from above.
* An all-green 4h chart triggers a bundle / fake-volume warning.
* Volume that looks fake, a thin pool, or an LP that isn't locked or burned each get one ⚠️ line.
* 🟢 buy-led · 🟡 mixed · 🔴 sell-led. Sell-led tokens get no card.
* Follow-ups fire at each full doubling from the first alert (2x, 3x, 4x …), once per step.

## How CoinGecko API is used

CoinGecko data drives the whole pipeline: discovery, price, market cap, liquidity, volume, buy/sell counts, candles, ATH
and the support level all come from CoinGecko onchain endpoints. They are called as GeckoTerminal paths;
`desk/cg_pro.py` maps each `https://api.geckoterminal.com/api/v2/<path>` to
`https://pro-api.coingecko.com/api/v3/onchain/<path>` (header `x-cg-pro-api-key`) when a key is set.

| Endpoint (onchain) | Used for (this repo) |
|---|---|
| `GET /networks/solana/trending_pools` | discovery |
| `GET /networks/solana/new_pools` | discovery of fresh launches (🚀 New launches) |
| `GET /networks/solana/pools/{pool}/ohlcv/hour?aggregate=4` | 4h candles → support zone, breakout-vs-bounce, RSI, all-green check, ATH backfill |
| pool attributes: `market_cap_usd`/`fdv_usd`, `reserve_in_usd`, `volume_usd.{m5,h1,h6,h24}`, `transactions.{h1,h24}`, `pool_created_at`, `locked_liquidity_percentage` | top line, buy pressure, fake-volume and thin-pool checks, LP verdict |
| `GET /api/v3/key` (Pro) | remaining monthly credits → daily cap (in `cg_pro.py`) |

The production desk (not all in this repo) also calls `tokens/{ca}/info`, `tokens/{ca}/top_holders`,
`tokens/{ca}/top_traders`, `pools/{pool}/trades`, `pools/multi`, `simple/networks/solana/token_price`,
`ohlcv/minute|day` and `pools/{pool}/liquidity_events`.

## How Solana is used

* Every token, pool and number on a card is **Solana onchain data**: Raydium, PumpSwap, Meteora and Orca pools, SPL mint
  addresses, onchain trades and liquidity, read through CoinGecko's Solana onchain API.
* LP verdict: one verdict per token, from the liquidity-weighted locked share across its pools. Pools with no LP token to
  check (Meteora DLMM, Raydium CLMM, Orca Whirlpool) are reported as "unverifiable", never as "0% locked". pump.fun
  migrations burn LP by design, but the burn is not verified onchain here, so they are flagged "unverifiable (pump.fun)".
* Each card carries the SPL mint (CA), with a Telegram 📋 Copy CA button and chart / DexScreener / X search links, so the
  trader can act in their Solana wallet in one tap.

## Architecture

```mermaid
flowchart LR
  CG[CoinGecko onchain API<br/>trending / new pools, 4h OHLCV] -->|cg_pro.py pacing + free fallback| GT[gt.py]
  GT --> D[scan.discover]
  D --> G{placeholder gates<br/>config.json}
  G -->|pass| E[enrich: ATH store, support zone,<br/>buy pressure, Vol 1h]
  E --> S[checks: LP verdict, fake volume,<br/>liq ratio, all-green, breakout vs bounce]
  S --> R{route: action-first topics}
  R -->|bounce at support, buy-led, no hard flag| B[🎯 Buy now]
  R -->|breakout / no pullback| W[⏳ Waiting for trigger]
  R -->|age under 24h| L[🚀 New launches]
  F[follow-up registry<br/>2x, 3x, 4x ...] --> X[🏁 Exits & updates]
  B & W & L & X --> T[telegram.py<br/>DRY_RUN console or Telegram topic + Copy CA]
  S -.no action.-> Drop[dropped: no info-only cards]
```

| File | Origin |
|---|---|
| `desk/cg_pro.py` | production: CoinGecko Pro onchain client (pacing, daily cap, back-off) |
| `desk/ath_store.py` | production: running-high ATH store |
| `desk/b4_lp_verdict.py`, `b4_fake_vol.py`, `b4_liq_ratio.py`, `b4_sell_wall.py`, `b4_vol1h.py`, `b4_stop.py`, `b4_send.py`, `b4_common.py` | production: bundle #4A safety and card lines |
| `desk/b3_support_bounce.py`, `b3_links.py`, `b3_common.py` | production: bundle #3 support-bounce vs breakout, link dedupe |
| `desk/routes.py`, `desk/b2_flags.py` | production: action-first topic routing (v3 titles), feature flags |
| `desk/gt.py`, `scan.py`, `card.py`, `telegram.py`, `followup.py`, `run.py` | written for this repo (12 Dec 2026). A compact runnable pipeline around the production modules; `followup.py` ports the production doubling rule |

Paths, chat ids and keys come only from environment variables. The production server's databases, logs, wallet and KOL
watch lists, thesis logs and grading thresholds are not included.

## Existing project, and what's new since 1 Dec 2026

This desk extends a private alert system the author built before December 2026. The scanner core, the Telegram relay and
the grading existed before the hackathon and are **not** claimed as hackathon work. The work below was built from 1 Dec
2026. Evidence is the dated backup and staging folders on the production server; each deploy saves the previous files first.
Times are IST.

| New since 1 Dec | Date (IST) | Evidence |
|---|---|---|
| Doubling follow-ups (2x / 3x / 4x …, replacing a one-shot +50% follow-up) and the 📋 Copy CA button | 10 Dec 2026, 1:41 PM | `backups/bundle1_20261210` (replaced `relay_lib.py`, added `test_fu2x.py`, `test_copyca.py`) |
| CoinGecko Pro onchain client `cg_pro.py` (Pro with free fallback, daily credit cap) | 10 Dec 2026 (module header) · changed again 10 Dec 6:32 PM and 11 Dec 11:14 PM (pacing) | file header "10 Dec 2026"; `backups/bundle2_20261210`, `backups/bundle4a_20261211/files/gt_guard/cg_pro.py` |
| Action-first Telegram topics (🎯 Buy now / ⏳ Waiting for trigger / 🚀 New launches / 🏁 Exits & updates …) | 10 Dec 2026 | `topics_v3.py` created 10 Dec, 12:06 PM; `routes.py` v3 section dated 10 Dec; `routes.py` changed again in `backups/bundle2_20261210` and `bundle3_20261211` |
| Support bounce vs breakout ("a run up through a zone is a breakout → wait for retest"), link dedupe | 11 Dec 2026, 10:00 AM | `backups/bundle3_20261211`; staged `packs/bundle3/staged/tests/test_b3_item13_support_bounce.py` |
| One LP verdict per token, fake-volume line, liquidity-ratio and thin-pool line, Meteora sell-wall line, Vol 1h fix, stop validation (`b4_*`) | 11 Dec 2026, 11:14 PM | `backups/bundle4a_20261211` (`PRE_MD5` lists only files replaced; the `b4_*` modules are new); staged `/root/b4a/stage/tests/test_b4a_item0*.py` |
| ATH store (running high plus one-time OHLCV backfill; "ATH n/a" instead of a fake −0%) | 11 Dec 2026, 11:38 PM | `backups/caps_ath_20261211` (`ath_store.py` is not in `PRE_MD5`, so it is new) |
| Bundle 4B deploy (not in this repo's code) | 12 Dec 2026, 12:26 AM | `backups/bundle4b_20261211` |
| This runnable, open-source desk (`gt.py`, `scan.py`, `card.py`, `telegram.py`, `followup.py`, `run.py`, tests, fixtures) | 12 Dec 2026 | this repository's commit |

## Tests

`python -m pytest -q tests`: 33 offline tests. The production tests for the LP verdict, stop, fake volume, liquidity ratio,
sell wall, support bounce and cg_pro come from the bundle staging folders. Tests that need production modules not shipped
here were removed. `tests/test_scan_replay.py` runs a full scan over recorded CoinGecko responses.

## License

MIT. Data by CoinGecko; see the [CoinGecko attribution guide](https://brand.coingecko.com/resources/attribution-guide).
Not financial advice.
