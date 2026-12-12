# Rug removal: what the data really shows

## True span of the data (verified)
- **It is not a one-year study.** The desk's own alert and outcome data covers **5 Nov → 12 Dec 2026 (~5.5 weeks)**:
  - pump-pullback study: 104 setups, 44 tokens, 20 days (5–25 Nov), `dexscreen/pp_study_20261125.json`;
  - volume-breakout study: 256 setups on 5 chains, `vb_study_20261125.json`;
  - outcome ledger: 6,472 cards, 25 Nov–12 Dec.
- The longest history is **deployer back-history**: 1,110 past launches by 154 deployers, dated **28 Feb 2024 → 12 Dec 2026** (`wallet_intel.sqlite` dev_launches). **947 of them (85%) ended LP-pulled**, and those addresses are on the blocklist. That is ~21 months of *dev history pulled through Helius*, not a year of desk alerts. Wording I'd use: "screened against 21 months of deployer history (1,110 launches, 85% rugged)".

## Findings that became filters
| Finding (source) | Filter now live (or shadow) |
|---|---|
| vb_study: first alerts beat repeats; MC ≤ $1.5M with liquidity ≥ 90% of peak held in train and test | repeat suppression; liquidity-vs-peak gate |
| pp_study: current pump rules 40% win, expectancy −3.9% on 104 setups | dip cards demoted to C log unless the zone holds |
| Liquidity pulled = rug (dev_launches 947/1,110) | **LP veto on Solana**: an unlocked LP clears only with proof of a lock/burn or a lock-by-design launchpad; on EVM it's a ⚠️ plus a penalty, not a veto |
| Drained pools show "n/a" liquidity | near-zero liquidity = drained: the token is dropped, never shown as "n/a" |
| Copycat tickers | 🛑 copycat check (435 cards carry the line; ~50 suppressed as shadow_copycat_of:…) |
| Under-$50k noise | mcap_floor_50k: 131 cards suppressed |
| Actionable filter | 27 suppressed as avoid, 8 as fading |
| Blocklist | 947 LP-pulled deployers + Bybit-exploit-linked addresses (ZachXBT) + a Fair-named private launch contract and tax template, with $AMC kept as the false-positive guard |

## Wallet pack v4 patterns (shadow, 12 Dec)
Evaluated on 19 tokens / 91 pattern checks (token_patterns): same_block_trips 16, pool_held_share 15, launch_block_grab 12, wash_atomic 12, handoff_rotation 12, coordinated_sell 12, fresh_funded_share 8, wash_atomic_sol 4. **Only 2 fired** (handoff_rotation 1, fresh_funded_share 1). This is too early to claim any rates. The patterns are built and logging in shadow, not filtering yet. Funnel-to-dumper, relaunch series, fee trap, aged-wallet farms and slow rugs are spec'd in the wallet-pack docs, but this run found no logged hit counts for them.

## Blocked vs got through
This can't be measured cleanly yet. The token registry stops updating liquidity once a token goes quiet, so "drained later" isn't recorded for most tokens. What I can show:
- **EGC** (Solana) `j9fPhq7v7r8nyEnJPrmhyTEwGLa4tnKYvmKHpxTzaNQ`, 10 Dec 7:45 PM IST, $13.3k. Fired: "LP 100% unlocked, rug risk" (meteora_damm_v2, 0% locked), "CA not found on official links". It was kept out of the main topics (C log only). After: −99.6% (DexScreener snapshots).
- **GORP** (Solana) `4Qgio156GakfzxDgev7vTt6JbGb4Bn1xdrLnvxVixVgV`, 11 Dec 9:05 AM IST, $14.6k. Fired: LP unlocked (pump_fun_amm 0% locked), ticker clash with another $GORP, sellers 3.3x bigger. C log only. After: −99.99%.
- Warnings shown on a card: **PMC** (dev and top holders out → −100% in 1.2h) and **VEIL** (LP unlocked + 8 snipers → −100% in 3.5h). See warning_*.md.
- What got through: the A-only simulation (sim/sim_report.md) shows many A-graded fresh launches still drained, so rug removal is **not solved**. Say so.
