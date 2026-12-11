"""Bundle #3 shared helpers: flags, shadow log, money parsing, card-table parsing. Stdlib only, never raises.

Shadow log: one JSON object per decision in <B3_SHADOW_DIR or $DESK_DATA/shadow/bundle>/<item>_<YYYYMMDD>.jsonl
with keys ts, item, flag, source, chain, ca, ticker, before, after, reason (+ optional extra).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
for _p in ():          # relay / health / mcg processes import b3_* from the dexscreen dir
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.append(_p)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MINUS = '−'


def flag(name: str) -> bool:
    """b2_flags.flag(name); False when the flag module or the name is unavailable (fail safe = feature off)."""
    try:
        import b2_flags
        return bool(b2_flags.flag(name))
    except Exception:
        return False


def shadow_dir() -> str:
    return os.environ.get('B3_SHADOW_DIR') or os.path.join(os.environ.get('DESK_DATA', './data'), 'shadow', 'bundle3')


def day_ist(ts=None) -> str:
    return dt.datetime.fromtimestamp(float(ts if ts is not None else time.time()), IST).strftime('%Y%m%d')


def shadow_log(item, flag_name, source=None, chain=None, ca=None, ticker=None, before=None, after=None,
               reason=None, ts=None, **extra):
    """Append one record. Never raises. Returns the record (handy in tests)."""
    rec = {'ts': int(ts if ts is not None else time.time()), 'item': item, 'flag': flag_name, 'source': source,
           'chain': chain, 'ca': ca, 'ticker': ticker, 'before': before, 'after': after, 'reason': reason}
    rec.update(extra)
    # bundle #4A item 9b (SHADOW_LOG_FIXES): dedupe on (outbox id or CA, item, after-hash) (the send-time transform runs per part / retry, so the
    # same card was logged ~4x), cap each file at 20 MB/day (one WARN line, then stop), and on PermissionError (file owned by
    # root, service runs as swag) write <name>.swag.jsonl instead of failing silently. Any error: the old plain append.
    path = None
    try:
        path = os.path.join(shadow_dir(), '%s_%s.jsonl' % (item, day_ist(rec['ts'])))
        if flag('SHADOW_LOG_FIXES'):
            import b4_common
            k = b4_common.dedupe_key(rec)
            b4_common.append_jsonl(path, rec, dedupe=k is not None, key=k)
            return rec
    except Exception:
        pass
    try:
        d = shadow_dir()
        os.makedirs(d, exist_ok=True)
        with open(path or os.path.join(d, '%s_%s.jsonl' % (item, day_ist(rec['ts']))), 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass
    return rec


def read_shadow(item, day=None):
    p = os.path.join(shadow_dir(), '%s_%s.jsonl' % (item, day or day_ist()))
    try:
        with open(p, encoding='utf-8') as f:
            return [json.loads(x) for x in f if x.strip()]
    except OSError:
        return []


def rget(row, key, default=None):
    if row is None:
        return default
    try:
        if isinstance(row, dict):
            return row.get(key, default)
        return row[key] if key in row.keys() else default
    except Exception:
        return default


# ------------------------------------------------------------------ money
MONEY = r'\$\s?([\d][\d,]*(?:\.\d+)?)\s?([kKmMbB])?'
_MONEY = re.compile(MONEY)


def money_val(s):
    """'$1.54M' -> 1540000.0; first money value in s, None if absent."""
    m = _MONEY.search(str(s or ''))
    if not m:
        return None
    try:
        v = float(m.group(1).replace(',', ''))
    except ValueError:
        return None
    return v * {'k': 1e3, 'm': 1e6, 'b': 1e9}.get((m.group(2) or '').lower(), 1.0)


def money_tok(s):
    """First money token as written, e.g. '$1.54M'."""
    m = _MONEY.search(str(s or ''))
    return ('$' + m.group(1) + (m.group(2) or '')) if m else None


def fmt_usd(v):
    """Short money: $1.54M, $85.1k, $979k, $512 (same style as topics_v3.fmt_usd_short)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    for div, suf in ((1e9, 'B'), (1e6, 'M'), (1e3, 'k')):
        if v >= div:
            x = v / div
            if x < 10:
                s = ('%.2f' % x).rstrip('0').rstrip('.')
            elif x < 100:
                s = ('%.1f' % x).rstrip('0').rstrip('.')
            else:
                s = '%d' % round(x)
            return '$' + s + suf
    return '$%d' % round(v)


def pct_num(s):
    """'−27%' / '-27%' / '+5%' -> -27.0 / 5.0 (first percent in s)."""
    m = re.search(r'([+\-−]?)\s?(\d+(?:\.\d+)?)\s?%', str(s or ''))
    if not m:
        return None
    v = float(m.group(2))
    return -v if m.group(1) in ('-', MINUS) else v


# ------------------------------------------------------------------ card structure
DEX_LINK = re.compile(r'\[([^\]]+)\]\((https://dexscreener\.com/([a-z0-9_-]+)/([A-Za-z0-9]+))\)')
GRADE_LINE = re.compile(r'^([>\s]*)(?:\*\*)?([🟢🟡🟠🔴⚪])?\s*([ABCDF])\s*·\s*(.*)$')
TABLE_ROW = re.compile(r'^\|\s*([^|]+?)\s*\|\s*(.*?)\s*\|\s*$')
NFA = 'Not financial advice.'


def is_grade_line(ln):
    m = GRADE_LINE.match(ln.strip() if not ln.startswith('>') else ln)
    return bool(m and DEX_LINK.search(m.group(4)))


def table_rows(lines):
    """[(index, label, value)] for markdown metric-table rows (header/separator excluded)."""
    out = []
    for i, ln in enumerate(lines):
        m = TABLE_ROW.match(ln.strip())
        if not m:
            continue
        lab, val = m.group(1).strip(), m.group(2).strip()
        if lab.lower() == 'metric' or set(lab) <= set('-: '):
            continue
        out.append((i, lab, val))
    return out


def grade_blocks(lines):
    """[(start, end)] one per graded token line: the block runs until the next graded line (or NFA line)."""
    idx = [i for i, ln in enumerate(lines) if is_grade_line(ln)]
    out = []
    for j, i in enumerate(idx):
        end = idx[j + 1] if j + 1 < len(idx) else len(lines)
        out.append((i, end))
    return out


def token_of_line(ln):
    """(ticker, chain_slug, pair) from the first DexScreener link in a line, else None."""
    m = DEX_LINK.search(ln or '')
    if not m:
        return None
    return m.group(1).strip('$*'), m.group(3).lower(), m.group(4)


def card_ticker(text):
    for ln in (text or '').split('\n'):
        t = token_of_line(ln)
        if t:
            return t[0]
    return None


def card_grade(text):
    for ln in (text or '').split('\n'):
        m = GRADE_LINE.match(ln.strip())
        if m and DEX_LINK.search(m.group(4)):
            return m.group(3)
    return None


def card_mcap(text):
    """Mcap from the first '| Mcap |' row, else from a 'now $x' follow-up phrase."""
    for _, lab, val in table_rows((text or '').split('\n')):
        if lab.lower() == 'mcap':
            return money_val(val)
    m = re.search(r'now (\$[\d.,]+[kKmMbB]?)', text or '')
    if m:
        return money_val(m.group(1))
    m = re.search(r'⏱[^\n]*?MC (\$[\d.,]+[kKmMbB]?)', text or '')
    return money_val(m.group(1)) if m else None


# ------------------------------------------------------------------ Fomo (item 3 map, incl. ink); TOKEN address only
FOMO_CHAIN = {'solana': 'solana', 'bsc': 'bnb', 'bnb': 'bnb', 'ethereum': 'ethereum', 'base': 'base',
              'robinhood': 'robinhood', 'elysium': 'elysium', 'monad': 'monad', 'arc': 'arc', 'ink': 'ink'}


def fomo_url(chain, ca):
    """https://fomo.family/tokens/<chain>/<token address>; None without a token address. No referral code."""
    ch = FOMO_CHAIN.get((chain or '').lower())
    if not ch or not ca:
        return None
    if ch == 'ink' and not flag('FOMO_INK'):
        return None
    return 'https://fomo.family/tokens/%s/%s' % (ch, ca)


def relay_ca_for_pair(pair, db_path=None):
    """Token address for a DexScreener pair from the relay registry (reg_tokens / reg_pairs), read-only. None if unknown."""
    import sqlite3
    path = db_path or os.environ.get('B3_RELAY_DB') or os.path.join(os.environ.get('DESK_DATA', './data'), 'relay.sqlite')
    if not pair or not os.path.exists(path):
        return None
    try:
        con = sqlite3.connect('file:%s?mode=ro' % path, uri=True, timeout=2)
        try:
            for sql in ('SELECT ca FROM reg_tokens WHERE lower(pair)=? LIMIT 1',
                        'SELECT ca FROM reg_pairs WHERE lower(pair)=? LIMIT 1'):
                try:
                    r = con.execute(sql, (pair.lower(),)).fetchone()
                except sqlite3.Error:
                    continue
                if r and r[0]:
                    return r[0]
        finally:
            con.close()
    except Exception:
        return None
    return None
