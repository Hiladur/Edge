"""Bundle #4A item 2: a stop within 1% of the entry is invalid (owner rule, hard).

validate(entry, stop, ctx) -> (stop, reason, invalidate_text)
  * distance >= MIN_STOP_PCT (1%): unchanged.
  * distance < 1% and the stop came from a support level:
      STOP_BUFFER_LIVE = 1 -> stop = support x (1 - STOP_BUFFER) when that distance <= the support_distance cap,
                              invalidate line names the level ('Invalidate below support $x (1h)'; timeframe only if known)
      otherwise            -> the existing −12% fallback (entry x (1 - ctx['fallback'])).
    STOP_BUFFER_SHADOW logs what the buffer placement would give.
  * STOP_MIN_1PCT = 0 (kill file STOP_MIN_1PCT_OFF) -> nothing changes.
bundle #3 RULE_WIDE_STOP (too-wide stops, shadow) keeps living in b3_rules; this module only handles too-tight stops.
"""
from __future__ import annotations

import re

import b4_common as C

MIN_STOP_PCT = 0.01      # owner rule (hard): a stop < 1% under the entry is invalid
STOP_BUFFER = 0.03       # guess, shadow-test: stop placed 3% under the support level


def _money(x):
    """Same style as tradeplan.rules.money."""
    return f'${x/1e6:.2f}M' if x >= 1e6 else f'${x/1000:.1f}k' if x >= 1000 else f'${x:.2f}'


def _pct(p):
    ap = abs(p)
    body = f'{ap:.1f}%' if ap < 10 else f'{ap:.0f}%'
    return ('−' if p < 0 else '+' if p > 0 else '') + body


_TF = re.compile(r'\b(1m|5m|15m|30m|1h|4h|6h|12h|1d|daily|weekly)\b', re.I)


def tf_from(src):
    """Timeframe named in a support source label ('4h swing low' -> '4h'); None when it names none (never invented)."""
    m = _TF.search(str(src or ''))
    return m.group(1).lower() if m else None


def validate(entry, stop, ctx=None):
    """See module doc. ctx: support, cap (support_distance), fallback (stop pct), tf, source, letter, ticker, ca.
    Never raises; on any error returns (stop, None, None)."""
    ctx = ctx or {}
    try:
        if not C.flag('STOP_MIN_1PCT'):
            return stop, None, None
        if entry is None or stop is None or entry <= 0 or stop <= 0 or stop >= entry:
            return stop, None, None
        dist = 1 - stop / entry
        if dist >= MIN_STOP_PCT:
            return stop, None, None
        cap = float(ctx.get('cap') or 0.15)
        fb = float(ctx.get('fallback') or 0.12)
        sup = ctx.get('support') or stop
        fallback = entry * (1 - fb)
        fb_inv = 'Invalidate −%d%% (%s)' % (round(fb * 100), _money(fallback))
        buf = sup * (1 - STOP_BUFFER)
        buf_ok = buf > 0 and (1 - buf / entry) <= cap
        tf = ctx.get('tf')
        buf_inv = 'Invalidate below support %s%s' % (_money(sup), (' (%s)' % tf) if tf else '')
        live, shadow = C.mode('STOP_BUFFER')
        use_buf = live and buf_ok
        new_stop, new_inv = (buf, buf_inv) if use_buf else (fallback, fb_inv)
        reason = 'stop %s < 1%% -> %s' % (_pct(-dist * 100), 'support − 3%' if use_buf else '−12% fallback')
        if shadow or live:
            C.shadow_log('stop_buffer', 'STOP_BUFFER_%s' % ('LIVE' if live else 'SHADOW'), source=ctx.get('source'),
                         ca=ctx.get('ca'), ticker=ctx.get('ticker'),
                         before='Stop %s (%s)' % (_money(stop), _pct(-dist * 100)),
                         after='Stop %s (%s)' % (_money(buf), _pct(-(1 - buf / entry) * 100)) if buf_ok else 'Stop %s (−%d%%)' % (
                             _money(fallback), round(fb * 100)),
                         reason=reason if live else 'would place stop 3% under support' if buf_ok else 'buffer beyond cap',
                         used='buffer' if use_buf else 'fallback', entry=entry, support=sup, buffer=STOP_BUFFER)
        return new_stop, reason, new_inv
    except Exception:
        return stop, None, None
