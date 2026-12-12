# How Helius powers the desk

Plan: Helius Developer, 10M credits a month, guarded at 8M (`/workspace/dexscreen/helius_guard.py`, `GUARD_LIMIT = 8_000_000`). Keys stay in the server env. None appear here.

**Usage, December to date** (`dexscreen/shadow/helius_guard.json`, read 12 Dec 2026 ~11 PM IST): **202,436 credits** (2.5% of the guard). By module: wallet_intel 150,593 · devcommit 20,916 · cohort 17,978 · wallet-intel p0 9,585 · wallet_watch 3,364. That is about 17k credits a day on average. The p0 credit ledger logged 6,605 credits on 12 Dec and 2,980 on 11 Dec.

| Helius endpoint | What we use it for | Card line / flag it produces | Real card example |
|---|---|---|---|
| `getSignaturesForAddress` + `getTransaction` (wallet_watch/ww.py, wallet_intel_live.py) | A tracked wallet's recent swaps: size, buy/sell, still holding? | 👛 Smart money net · "2/2 hold" · per-wallet fills | "👛 Smart money net +$3.4k (bought $3.4k · sold $0 · 1 wallet · 1/1 hold)" (12 Dec) |
| `getTokenLargestAccounts` + `getTokenSupply` (safety_xcheck.py, screen.py, wallet_intel_live.py) | Top-holder share ex-LP, top10 %, holder diffs between checks | 🧯 Dump risk · "Top holder selling … exited top list" | PMC: "Top holder selling: 9DPv…GUG4 2.6% → exited top list" (6 Dec, then −100%) |
| `getTokenAccounts` / `getAccountInfo` (card_lines.py, safety_xcheck.py, hold.py) | Deployer balance over time, mint/freeze authority, owner programs | ⚠️ Dev selling · 🔓 mint/LP checks | PMC: "Dev selling: deployer 45.5% → 0.0% of supply" |
| Enhanced `/v1/parsed-events/scan` (wallet_intel/fetch.py, devs.py) | The first ~50 buyers per launch, in parsed form, without decoding raw instructions | 🕵️ Bundled / snipers still holding · launch-block grab (shadow) | "🕵️ 🟡 Watch: 2 snipers bought early, all still holding · dev 10% · LP unlocked" (12 Dec) |
| `/v1/wallet/batch-identity` (holders.py, devs.py) | Who the top 100 holders are (CEX, LP, program, known entity): one call per 100 | Behaviour labels (dev > LP/program/CEX > bundler > sniper > human), so a CEX wallet isn't read as a whale | wallet_labels_t (82 rows) and holder_snapshots (5,427 rows); used in reports, shadow on cards |
| DAS `getAsset` / `getAssetsByOwner` (wallet_intel_live.py) | Token metadata and a wallet's holdings for wallet profiles | Wallet profile ("Flipper / Conviction" tags with Cielo) | "jotagezin · $1.5k · Flipper" on the CLAWDE card |
| Funding-trace calls (connected.py, devs.py: transfers by address, 2 funder levels) | Deployer → funder → funder graph; shared-funder clusters | Dev history + hidden-funder flags (shadow); 1,110 past launches of 154 deployers indexed, 947 ended LP-pulled | dev_launches / funding_edges (257 edges) in wallet_intel.sqlite |

## Why Helius
Plain Solana RPC gives raw transactions. Turning them into "who bought in the first block, are they still holding, who funded the deployer, and is that top holder an exchange" means decoding every DEX program's instructions and walking signatures page by page. That costs thousands of calls per token and breaks on every new AMM. Helius' parsed-events scan, batch-identity and DAS turn it into a handful of calls. That's why the desk can run holder, sniper and dev checks on every Solana card for about 17k credits a day, well under budget. The PMC card is the example: the "dev 45.5% → 0%" and "three top holders exited" lines came from Helius holder snapshots, and the pool drained 1.2h later.

*Method → file mapping is from a grep of the server code on 12 Dec. Card lines built from several sources (Cielo, CoinGecko, Helius) are attributed to the Helius part only.*
