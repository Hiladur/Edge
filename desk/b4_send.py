"""Bundle #4A send-time orchestration, called from scanner_relay/sender.deliver_row right after b3_send.transform.

Send time only: the stored outbox text is never changed. Every step is guarded; on any error the text goes out as it came in.
  1. item 1b  b4_lp_verdict.one_line   one ⚠️ LP line per block            (LP_VERDICT_ONE_LINE, FIX, default 1)
  2. item 1c  b4_vol1h.fix_text        no 'Vol 1h $0.00' next to real volume (VOL1H_ZERO_FIX, FIX, default 1)
  3. item 4   b4_liq_ratio.review_text LP/MC both ways                     (LIQ_RATIO_*, shadow)
  4. item 10  b4_tib.review_text       one voice / verdict / smart money %   (TIB_*, shadow)
"""
from __future__ import annotations

import b4_common as C


def transform(text, row=None):
    if not isinstance(text, str) or not text:
        return text
    t = text
    try:
        if C.flag('LP_VERDICT_ONE_LINE'):
            import b4_lp_verdict
            new = b4_lp_verdict.one_line(t)
            if new != t:
                C.shadow_log('lp_verdict', 'LP_VERDICT_ONE_LINE', source=C.rget(row, 'source'), ca=C.rget(row, 'ca'),
                             ticker=C.card_ticker(t), before=t[:1500], after=new[:1500], reason='duplicate LP lines merged',
                             outbox_id=C.rget(row, 'id'))
                t = new
    except Exception:
        pass
    for mod, fn in (('b4_vol1h', 'fix_text'), ('b4_liq_ratio', 'review_text'), ('b4_tib', 'review_text')):
        try:
            m = __import__(mod)
            new = getattr(m, fn)(t, row)
            if isinstance(new, str) and new:
                t = new
        except Exception:
            pass
    return t
