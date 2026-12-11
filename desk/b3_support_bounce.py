"""Item 13 (bundle #3 addendum): support-zone reversal false positives. Flags SUPPORT_BOUNCE_V2_SHADOW (1) / _LIVE (0).

classify(c4h, zone, now, rsi4h=None, vol1h=None, liq=None) -> Verdict(kind, action, grade_cap, reasons)
  kind 'bounce'    price came DOWN into the zone: a pullback of >= 10% from a high made in the last 24h reaches the zone
                   (low inside the zone or within 2% of it), then a close back above the zone = reclaim.
       'breakout'  the move into the zone came from below: the last N (6) 4h candles mostly green AND +40% in 48h
                   -> action "Wait for retest of $zone" (not a support bounce).
       'none'      neither.
  Zone touches count only when inside the lookback AND approached from above (support_touches); touches made while price
  fell into the level from above count as support, those made from below are resistance.
  4h RSI > 70 -> never "Enter now" on a reversal card ("Wait for retest").
  Thin 1h volume (< $10k or < 1% of liquidity) -> no A grade (grade_cap 'B').
review_card(text, verdict) -> text: rewrites the Action / grade of a 🔁 Support-zone reversal card (live) and logs (shadow).
Candles are [t, o, h, l, c, v] in price units (same layout as support_zone/machine.py). The server's support_zone
scanner is not in this pack: wiring classify() into its ENTRY event is listed in BUILD_REPORT (Grok merge).
"""
from __future__ import annotations

import re
from collections import namedtuple

import b3_common as C

O, H, L, CL, V = 1, 2, 3, 4, 5
PULLBACK_MIN = 0.10
ZONE_TOL = 0.02
BREAKOUT_N = 6
BREAKOUT_48H = 0.40
RSI_MAX = 70.0
THIN_VOL_USD = 10_000
THIN_VOL_LIQ = 0.01

Verdict = namedtuple('Verdict', 'kind action grade_cap reasons')


def rsi(closes, n=14):
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for a, b in zip(closes[-n - 1:-1], closes[-n:]):
        d = b - a
        gains += max(d, 0)
        losses += max(-d, 0)
    if losses == 0:
        return 100.0
    rs = (gains / n) / (losses / n)
    return 100 - 100 / (1 + rs)


def _in_zone(low, zone):
    lo, hi = zone
    return lo * (1 - ZONE_TOL) <= low <= hi * (1 + ZONE_TOL)


def support_touches(c4h, zone, lookback=42):
    """(support_touches, resistance_touches): touches inside the lookback, split by the side price came from."""
    sup = res = 0
    cs = c4h[-lookback:]
    lo, hi = zone
    for i in range(1, len(cs)):
        prev, c = cs[i - 1], cs[i]
        if not (_in_zone(c[L], zone) or _in_zone(c[H], zone)):
            continue
        if prev[CL] > hi:
            sup += 1
        elif prev[CL] < lo:
            res += 1
    return sup, res


def is_breakout(c4h, now):
    last = [c for c in c4h if c[0] <= now][-BREAKOUT_N:]
    if len(last) < BREAKOUT_N:
        return False
    green = sum(1 for c in last if c[CL] > c[O])
    past = [c for c in c4h if c[0] <= now - 48 * 3600]
    base = past[-1][CL] if past else last[0][O]
    up48 = (last[-1][CL] / base - 1) if base else 0
    return green >= (BREAKOUT_N + 1) // 2 + 1 and up48 > BREAKOUT_48H


def is_bounce(c4h, zone, now):
    day = [c for c in c4h if now - 24 * 3600 <= c[0] <= now]
    if len(day) < 2:
        return False
    hi_i = max(range(len(day)), key=lambda i: day[i][H])
    high = day[hi_i][H]
    after = day[hi_i + 1:]
    if not after:
        return False
    low_i = min(range(len(after)), key=lambda i: after[i][L])
    low = after[low_i][L]
    if (high - low) / high < PULLBACK_MIN or not _in_zone(low, zone):
        return False
    return any(c[CL] > zone[1] for c in after[low_i:])


def classify(c4h, zone, now, rsi4h=None, vol1h=None, liq=None):
    try:
        reasons = []
        r = rsi4h if rsi4h is not None else rsi([c[CL] for c in c4h if c[0] <= now])
        if is_breakout(c4h, now):
            kind = 'breakout'
            action = 'Wait for retest of %s' % ('%g–%g' % zone)
            reasons.append('move into the zone came from below')
        elif is_bounce(c4h, zone, now):
            kind, action = 'bounce', None
        else:
            kind, action = 'none', 'Wait for retest of %s' % ('%g–%g' % zone)
            reasons.append('no pullback into the zone from above')
        if r is not None and r > RSI_MAX:
            reasons.append('RSI(14) 4h %.0f > 70' % r)
            if action is None:
                action = 'Wait for retest'
        cap = None
        if vol1h is not None and (vol1h < THIN_VOL_USD or (liq and vol1h < THIN_VOL_LIQ * liq)):
            cap = 'B'
            reasons.append('thin 1h volume')
        return Verdict(kind, action, cap, reasons)
    except Exception:
        return Verdict('none', None, None, ['error'])


_ACTION = re.compile(r'^📋 Action:\s*(.*)$', re.M)


def review_card(text, verdict, row=None, zone_label=None):
    """Live: Action -> verdict.action (never 'Enter now' when the verdict says wait), A -> B when grade_cap. Logs."""
    try:
        live, shadow = C.flag('SUPPORT_BOUNCE_V2_LIVE'), C.flag('SUPPORT_BOUNCE_V2_SHADOW')
        if (not live and not shadow) or verdict is None:
            return text
        new = text
        if verdict.action:
            act = verdict.action
            if verdict.kind == 'breakout':
                act = 'Breakout, wait for retest' + (' of %s' % zone_label if zone_label else '')
            new = _ACTION.sub('📋 Action: ' + act, new, count=1)
        if verdict.grade_cap == 'B':
            new = re.sub(r'^(\*\*)?🟢 A ·', lambda m: (m.group(1) or '') + '🟡 B ·', new, count=1, flags=re.M)
        if new != text:
            C.shadow_log('support_bounce_v2', 'SUPPORT_BOUNCE_V2_%s' % ('LIVE' if live else 'SHADOW'),
                         source=C.rget(row, 'source') or 'szone', ca=C.rget(row, 'ca'), ticker=C.card_ticker(text),
                         before=(_ACTION.search(text) or [None, None])[1] if _ACTION.search(text) else None,
                         after=verdict.action, reason=verdict.kind + ('; ' + '; '.join(verdict.reasons) if verdict.reasons else ''))
        return new if live else text
    except Exception:
        return text
