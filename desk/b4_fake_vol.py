"""Bundle #4A item 3 (CRITERIA -> shadow): fake / wash volume is a visible ⚠️ warning, never a silent kill.

Thresholds are the EXISTING ones (dex_paid.organic_verdict / screen.flag_list); none added:
  wash-like prints: > $8k per trade with < 80 trades (and >= $20k 24h volume)
  few makers:       < 20 unique makers with >= $50k 24h volume
  vol/liq > 50x in 24h
FAKE_VOL_WARN_LIVE = 1:
  * dex_paid verdict: these reds stop counting as STRONG (so they alone cannot give 🔴), they stay normal reds (🟡 mixed),
    and the verdict carries 'warn_line';
  * screen.quality_score: the −10 vol/liq > 50x penalty is removed (that term scores 0 instead of −10);
  * screen.flag_list: 'vol/liq …x (possible wash)' becomes the fake-volume line text.
FAKE_VOL_WARN_SHADOW = 1: logs before / after, output unchanged. Never raises.
"""
from __future__ import annotations

import b4_common as C

WASH_PER_TXN = 8000          # existing (dex_paid)
WASH_MAX_TXNS = 80           # existing (dex_paid)
WASH_MIN_VOL = 20_000        # existing (dex_paid)
FEW_MAKERS = 20              # existing (dex_paid)
FEW_MAKERS_VOL = 50_000      # existing (dex_paid)
VOL_LIQ_WASH = 50            # existing (dex_paid / screen)


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def wash_info(row):
    """-> {'kind', 'per_txn', 'txns', 'makers', 'vol', 'vol_liq'} or None."""
    row = row or {}
    vol = _f(row.get('vol24') or row.get('vol_h24')) or 0.0
    liq = _f(row.get('liquidity')) or 0.0
    txns = int((_f(row.get('buys24')) or 0) + (_f(row.get('sells24')) or 0))
    if txns <= 0:
        txns = int(_f(row.get('txns24')) or 0)
    makers = _f(row.get('makers'))
    per = (vol / txns) if txns else None
    vl = (vol / liq) if liq else None
    info = {'per_txn': per, 'txns': txns, 'makers': makers, 'vol': vol, 'vol_liq': vl, 'kind': None}
    if per is not None and per > WASH_PER_TXN and txns < WASH_MAX_TXNS and vol >= WASH_MIN_VOL:
        info['kind'] = 'per_txn'
    elif makers is not None and makers < FEW_MAKERS and vol >= FEW_MAKERS_VOL:
        info['kind'] = 'makers'
    elif vl is not None and vl > VOL_LIQ_WASH:
        info['kind'] = 'vol_liq'
    return info if info['kind'] else None


def warn_line(info):
    if not info:
        return None
    k = info['kind']
    if k == 'per_txn':
        body = '%s per trade, %d trades in 24h' % (C.fmt_usd(info['per_txn']), info['txns'])
    elif k == 'makers':
        body = 'only %d unique makers for %s volume' % (int(info['makers']), C.fmt_usd(info['vol']))
    else:
        body = '24h volume %dx the liquidity' % round(info['vol_liq'])
    return '⚠️ Volume looks fake: %s — size small' % body


def _is_wash_msg(msg):
    m = str(msg)
    return m.startswith('wash-like prints') or m.startswith('few unique makers') or (m.startswith('vol/liq ') and 'x in 24h' in m)


def apply_verdict(res, row):
    """dex_paid.organic_verdict hook. Returns the (possibly changed) verdict dict."""
    try:
        live, shadow = C.mode('FAKE_VOL_WARN')
        if not (live or shadow):
            return res
        info = wash_info(row)
        washy = [s for s in res.get('strong') or [] if _is_wash_msg(s)]
        if not info and not washy:
            return res
        strong = [s for s in res.get('strong') or [] if not _is_wash_msg(s)]
        reds = res.get('reds') or []
        honeypot = bool((row or {}).get('is_honeypot') or (row or {}).get('rugged'))
        if honeypot or len(strong) >= 2:
            emoji, label = '🔴', 'likely scam or bot'
        elif not reds and res.get('greens'):
            emoji, label = '🟢', 'looks organic'
        else:
            emoji, label = '🟡', 'mixed'
        new = dict(res, strong=strong, emoji=emoji, label=label, verdict='%s %s' % (emoji, label),
                   warn_line=warn_line(info) if info else None)
        if new['verdict'] != res.get('verdict') or info:
            C.shadow_log('fake_vol', 'FAKE_VOL_WARN_%s' % ('LIVE' if live else 'SHADOW'), source='dex_paid',
                         chain=(row or {}).get('chain'), ca=(row or {}).get('contract') or (row or {}).get('address'),
                         ticker=(row or {}).get('symbol') or (row or {}).get('ticker'), before=res.get('verdict'),
                         after=new['verdict'], reason=new.get('warn_line') or 'wash red no longer strong',
                         where='verdict')
        return new if live else res
    except Exception:
        return res


def apply_score(score, row):
    """screen.quality_score hook: live removes the −10 vol/liq > 50x penalty (the term scores 0)."""
    try:
        live, shadow = C.mode('FAKE_VOL_WARN')
        liq = _f((row or {}).get('liquidity')) or 0
        vol = _f((row or {}).get('vol24')) or 0
        if not (live or shadow) or liq <= 0 or vol / liq <= VOL_LIQ_WASH:
            return score
        new = score + 10
        C.shadow_log('fake_vol', 'FAKE_VOL_WARN_%s' % ('LIVE' if live else 'SHADOW'), source='screen',
                     chain=(row or {}).get('chain'), ca=(row or {}).get('contract') or (row or {}).get('address'),
                     ticker=(row or {}).get('symbol'), before=round(score, 2), after=round(new, 2),
                     reason='wash penalty removed (vol/liq %.0fx)' % (vol / liq), where='score')
        return new if live else score
    except Exception:
        return score


def apply_flag(flags, row):
    """screen.flag_list hook: live replaces the 'vol/liq …x (possible wash)' flag with the fake-volume line text."""
    try:
        live, shadow = C.mode('FAKE_VOL_WARN')
        if not (live or shadow):
            return flags
        idx = [i for i, x in enumerate(flags) if str(x).startswith('vol/liq ') and 'possible wash' in str(x)]
        info = wash_info(row)
        if not idx and not info:
            return flags
        txt = (warn_line(info) or '').replace('⚠️ ', '')
        new = [x for i, x in enumerate(flags) if i not in idx]
        if txt and txt not in new:
            new.append(txt)
        if new != flags:
            C.shadow_log('fake_vol', 'FAKE_VOL_WARN_%s' % ('LIVE' if live else 'SHADOW'), source='screen',
                         chain=(row or {}).get('chain'), ca=(row or {}).get('contract') or (row or {}).get('address'),
                         ticker=(row or {}).get('symbol'), before=list(flags), after=new, reason='fake volume shown as warning',
                         where='flags')
        return new if live else flags
    except Exception:
        return flags
