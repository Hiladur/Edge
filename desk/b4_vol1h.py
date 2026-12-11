"""Bundle #4A item 1c (FIX, flag VOL1H_ZERO_FIX default 1): never print "Vol 1h $0.00" for a pool that traded.

DexScreener returns volume.h1 = 0 for some Uni v4 / hook pools while h6 / h24 are non-zero. Rule:
  h1 == 0 and (h6 > 0 or h24 > 0) and pair age >= 1 h (or unknown)  ->  1h volume is UNKNOWN, not zero:
     m5 > 0            -> '~$x est.' (m5 x 12)
     cached GT candles -> their last-hour volume (no new call; caller passes it)
     else              -> 'n/a'
  a true zero (h1 = 0 and h24 = 0) prints '$0', never '$0.00'.
resolve() is the pure rule; fix_text() applies it to card / digest text at send time (every card type). Never raises.
"""
from __future__ import annotations

import re

import b4_common as C


def resolve(h1, h6=None, h24=None, m5=None, age_h=None, gt_last_hour=None):
    """-> (value_or_None, label). label is the text to print after 'Vol 1h '."""
    def f(v):
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None
    h1, h6, h24, m5, gt = f(h1), f(h6), f(h24), f(m5), f(gt_last_hour)
    if h1 is None:
        return None, 'n/a'
    if h1 > 0:
        return h1, C.fmt_usd(h1) or '$0'
    traded = (h6 or 0) > 0 or (h24 or 0) > 0
    if not traded:
        return 0.0, '$0'
    if age_h is not None and age_h < 1:
        return 0.0, '$0'
    if m5 is not None and m5 > 0:
        return m5 * 12, '~%s est.' % C.fmt_usd(m5 * 12)
    if gt is not None and gt > 0:
        return gt, C.fmt_usd(gt) + ' (GT)'
    return None, 'n/a'


_V1_TOP = re.compile(r'Vol 1h \$0(?:\.0+)?(?=\s|$|·)')
_V1_ROW = re.compile(r'\$0(?:\.0+)? 1h(?:\s*\([^)]*\bvs\b[^)]*\))?')
_V24_TOP = re.compile(r'24h \$?([\d.,]+[kKmMbB]?)')
_V24_ROW = re.compile(r'\$([\d.,]+[kKmMbB]?) 24h')
_ZERO_DOT = re.compile(r'\$0\.0+(?=\s|$|·)')


def _v24(ln):
    m = _V24_ROW.search(ln) or _V24_TOP.search(ln)
    return C.money_val('$' + m.group(1)) if m else None


def fix_text(text, row=None):
    """Send-time: per block, a 'Vol 1h $0.00' / '$0.00 1h (… vs … avg)' next to non-zero 24h volume -> 'Vol 1h n/a' /
    'n/a 1h'; a true zero prints '$0'. Unchanged text when the flag is off. Never raises."""
    try:
        if not C.flag('VOL1H_ZERO_FIX') or ('$0' not in (text or '')):
            return text
        lines = text.split('\n')
        changed = False
        for s, e in C.token_blocks(text):
            age = C.block_age_hours(lines[s:e])
            for i in range(s, e):
                ln = lines[i]
                if '1h' not in ln or '$0' not in ln:
                    continue
                v24 = _v24(ln)
                traded = v24 is not None and v24 > 0
                unknown = traded and not (age is not None and age < 1)
                new = ln
                if _V1_TOP.search(new):
                    new = _V1_TOP.sub('Vol 1h n/a' if unknown else 'Vol 1h $0', new)
                if _V1_ROW.search(new):
                    new = _V1_ROW.sub('n/a 1h' if unknown else '$0 1h', new)
                if new != ln:
                    lines[i] = new
                    changed = True
        if not changed:
            return text
        out = '\n'.join(lines)
        C.shadow_log('vol1h', 'VOL1H_ZERO_FIX', source=C.rget(row, 'source'), ca=C.rget(row, 'ca'),
                     ticker=C.card_ticker(text), before=None, after=None, reason='1h volume 0 printed as n/a / $0',
                     outbox_id=C.rget(row, 'id'))
        return out
    except Exception:
        return text
