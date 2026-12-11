"""Bundle #4A item 4 (CRITERIA -> shadow): the LP/MC flag in both directions, one ⚠️ line or nothing.

Too high (owner's number, still shadow-test): liquidity > 80% of mcap ->
    '⚠️ Liq 120% of MC — lookalike/thin-float sign, check the CA'
    exempt: pools younger than 2 h, and pump.fun bonding-curve / migration pools in their first 24 h.
Too thin (11 Dec liquidity study, section C: dollar depth, not a ratio floor):
    max size for 3% slippage (= 1.55% of liquidity) under $3k, or mcap >= $10M with liq/mcap < 0.5% ->
    '⚠️ Thin pool: ~$2.7k per trade for 3% slippage — size small'
The existing screen.py 'liq/mcap < 5%' flag is NOT removed; a disagreement is logged (the 'screen_flag' field).
bundle #3 RULE_THIN_LIQ ($5k / 2% of mcap) stays as it is; both lines are merged into ONE line here when both fire.
Flags LIQ_RATIO_SHADOW 1 / LIQ_RATIO_LIVE 0. Never raises.
"""
from __future__ import annotations

import re

import b4_common as C

HIGH_RATIO = 0.80             # owner's number; shadow-test
HIGH_EXEMPT_AGE_H = 2.0       # guess, shadow-test: fresh launches start with most supply in the pool
PUMP_EXEMPT_AGE_H = 24.0      # guess, shadow-test: pump.fun bonding-curve / migration pools
SLIP_SHARE = 0.0155           # study: max size for 3% slippage ~ 1.55% of liquidity
THIN_MAX_SIZE = 3_000         # guess, shadow-test (study p25 by band)
BIG_MCAP = 10_000_000         # guess, shadow-test
BIG_MIN_RATIO = 0.005         # guess, shadow-test
SCREEN_RATIO = 0.05           # the existing screen.py flag (unchanged)


def max_size(liq):
    try:
        return float(liq) * SLIP_SHARE
    except (TypeError, ValueError):
        return None


def line(liq, mcap, age_h=None, pump=False):
    """-> (kind, text) with kind 'high' | 'thin' | None."""
    try:
        liq = float(liq) if liq is not None else None
        mcap = float(mcap) if mcap is not None else None
    except (TypeError, ValueError):
        return None, None
    if not liq or not mcap or liq <= 0 or mcap <= 0:
        return None, None
    r = liq / mcap
    if r > HIGH_RATIO:
        if age_h is not None and age_h < HIGH_EXEMPT_AGE_H:
            return None, None
        if pump and (age_h is None or age_h < PUMP_EXEMPT_AGE_H):
            return None, None
        return 'high', '⚠️ Liq %s of MC — lookalike/thin-float sign, check the CA' % C.fmt_pct(r * 100)
    ms = max_size(liq)
    if (ms is not None and ms < THIN_MAX_SIZE) or (mcap >= BIG_MCAP and r < BIG_MIN_RATIO):
        return 'thin', '⚠️ Thin pool: ~%s per trade for 3%% slippage — size small' % C.fmt_usd(ms)
    return None, None


_LIQ = re.compile(r'Liq(?:uidity)?\s*\|?\s*\$([\d.,]+[kKmMbB]?)\s*\((\d+(?:\.\d+)?)%(?: of mcap)?\)')
_MC = re.compile(r'(?:MC|Mcap\s*\|)\s*\$([\d.,]+[kKmMbB]?)')
_PUMP_CA = re.compile(r'/solana/[1-9A-HJ-NP-Za-km-z]{30,44}pump\b')
_THIN_B3 = re.compile(r'^(>\s*)?⚠️ Thin liquidity: ')


def review_text(text, row=None):
    """Send-time: per token block, compute the line; shadow logs, live inserts it under the block's first line (and drops a
    bundle #3 '⚠️ Thin liquidity' line in the same block so there is one line). Never raises."""
    try:
        live, shadow = C.mode('LIQ_RATIO')
        if not (live or shadow):
            return text
        lines = text.split('\n')
        inserts, drops = [], set()
        for s, e in C.token_blocks(text):
            blk = '\n'.join(lines[s:e])
            m, mc = _LIQ.search(blk), _MC.search(blk)
            if not m or not mc:
                continue
            liq = C.money_val('$' + m.group(1))
            mcap = C.money_val('$' + mc.group(1))
            age = C.block_age_hours(lines[s:e])
            pump = bool(_PUMP_CA.search(blk))
            kind, txt = line(liq, mcap, age, pump)
            screen_flag = bool(liq and mcap and liq / mcap < SCREEN_RATIO)
            # owner answer 11 Dec 10:41 PM IST (ADDENDUM): pools < 2 h pass the >80% flag for a 3-day observation; every
            # exempted card is logged with lpmc_young_exempt=true so the review can compare rug rates (Grok fix at deploy).
            high = bool(liq and mcap and liq / mcap > HIGH_RATIO)
            young_ex = high and age is not None and age < HIGH_EXEMPT_AGE_H
            pump_ex = high and not young_ex and kind is None and pump
            if not kind and not screen_flag and not (young_ex or pump_ex):
                continue
            if young_ex or pump_ex:
                reason_ex = 'lpmc_young_exempt (<2h)' if young_ex else 'lpmc_pump_exempt (pump pool <24h)'
            C.shadow_log('liq_ratio', 'LIQ_RATIO_%s' % ('LIVE' if live else 'SHADOW'), source=C.rget(row, 'source'),
                         ca=C.rget(row, 'ca'), ticker=C.card_ticker(blk), before=None, after=txt,
                         reason=kind or (reason_ex if (young_ex or pump_ex) else 'screen <5% flag only'), liq=liq, mcap=mcap, age_h=age, pump_pool=pump,
                         screen_flag=screen_flag, disagree=(screen_flag != (kind == 'thin')), outbox_id=C.rget(row, 'id'),
                         lpmc_high=high, lpmc_young_exempt=bool(young_ex), lpmc_pump_exempt=bool(pump_ex))
            if live and txt:
                inserts.append((s, txt))
                drops.update(i for i in range(s, e) if _THIN_B3.match(lines[i]))
        if not live or not inserts:
            return text
        out = []
        ins = dict(inserts)
        for i, ln in enumerate(lines):
            if i in drops:
                continue
            out.append(ln)
            if i in ins:
                # under the token's headline: the first line of a digest block, else the grade line
                pre = re.match(r'^(>\s*)?', ln).group(0)
                out.append(pre + ins[i])
        return '\n'.join(out)
    except Exception:
        return text
