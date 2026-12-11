"""Bundle #4A shared helpers: flags, IST time, shadow log (dedupe, 20 MB/day cap, swag-permission fallback).

Shadow log: one JSON object per decision in <B4_SHADOW_DIR or $DESK_DATA/shadow/bundle>/<item>_<YYYYMMDD>.jsonl
with keys ts, ist, item, flag, source, chain, ca, ticker, before, after, reason (+ optional extra). Stdlib only, never raises.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
for _p in ():          # relay / health / llm / tg_ideas processes import b4_* from the dexscreen dir
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.append(_p)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MINUS = '−'
NFA = 'Not financial advice.'
FILE_CAP_BYTES = 20_000_000          # per shadow file per day (BUILD_PACK)
_SEEN = {}                           # (path) -> set of record hashes seen today (dedupe within this process)
_CAPPED = set()
ERRORS = {'permission': 0, 'capped': 0, 'other': 0}


def flag(name: str) -> bool:
    """b2_flags.flag(name); False when the flag module or the name is unavailable (fail safe = feature off)."""
    try:
        import b2_flags
        return bool(b2_flags.flag(name))
    except Exception:
        return False


def mode(base: str):
    """(live, shadow) for a <base>_LIVE / <base>_SHADOW pair."""
    return flag(base + '_LIVE'), flag(base + '_SHADOW')


def shadow_dir() -> str:
    return os.environ.get('B4_SHADOW_DIR') or os.path.join(os.environ.get('DESK_DATA', './data'), 'shadow', 'bundle4')


def day_ist(ts=None) -> str:
    return dt.datetime.fromtimestamp(float(ts if ts is not None else time.time()), IST).strftime('%Y%m%d')


def ist(ts=None, fmt='%-d %b %-I:%M %p IST') -> str:
    return dt.datetime.fromtimestamp(float(ts if ts is not None else time.time()), IST).strftime(fmt)


def rget(row, key, default=None):
    if row is None:
        return default
    try:
        if isinstance(row, dict):
            return row.get(key, default)
        return row[key] if key in row.keys() else default
    except Exception:
        return default


def dedupe_key(rec: dict):
    """Item 9b key: (outbox id, item, after-hash); the CA stands in when the record has no outbox id. None (= never
    deduped) when the record has neither, so distinct events without an id are all kept."""
    oid = rec.get('outbox_id') or rec.get('ca')
    if not oid:
        return None
    return [str(oid), rec.get('item'), hashlib.sha1(json.dumps(rec.get('after'), sort_keys=True, ensure_ascii=False,
                                                                default=str).encode()).hexdigest()[:16]]


def append_jsonl(path: str, rec: dict, dedupe: bool = True, cap: int = FILE_CAP_BYTES, key=None) -> str | None:
    """Append one JSON line. Returns the path written, or None (duplicate / capped / error). Never raises.
    - dedupe: a record with the same `key` (default: the record body, ts excluded) already written by this process is
      skipped (the per-file seen-set is per day: the file name carries the IST day);
    - cap: a file at/over `cap` bytes gets ONE final {"warn": "cap reached"} line, then nothing more that day;
    - PermissionError (file owned by root while the service runs as swag): falls back to <name>.swag.jsonl."""
    try:
        body = key if key is not None else {k: v for k, v in rec.items() if k not in ('ts', 'ist')}
        h = hashlib.sha1(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]
        seen = _SEEN.setdefault(path, set())
        if dedupe and h in seen:
            return None
        if path in _CAPPED:
            return None
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        target = path
        for attempt in (0, 1):
            try:
                size = os.path.getsize(target) if os.path.exists(target) else 0
                if cap and size >= cap:
                    _CAPPED.add(path)
                    ERRORS['capped'] += 1
                    with open(target, 'a', encoding='utf-8') as f:
                        f.write(json.dumps({'ts': int(time.time()), 'warn': 'cap reached (%d bytes); logging stopped for today'
                                            % cap}) + '\n')
                    return None
                with open(target, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(rec, ensure_ascii=False, default=str) + '\n')
                seen.add(h)
                if len(seen) > 50_000:
                    seen.clear()
                return target
            except PermissionError:
                ERRORS['permission'] += 1
                if attempt == 0:
                    target = re.sub(r'\.jsonl$', '', path) + '.swag.jsonl'
                    continue
                return None
    except Exception:
        ERRORS['other'] += 1
    return None


def shadow_log(item, flag_name, source=None, chain=None, ca=None, ticker=None, before=None, after=None,
               reason=None, ts=None, **extra):
    """Append one decision record for this pack. Never raises. Returns the record (handy in tests)."""
    t = int(ts if ts is not None else time.time())
    rec = {'ts': t, 'ist': ist(t), 'item': item, 'flag': flag_name, 'source': source, 'chain': chain, 'ca': ca,
           'ticker': ticker, 'before': before, 'after': after, 'reason': reason}
    rec.update(extra)
    append_jsonl(os.path.join(shadow_dir(), '%s_%s.jsonl' % (item, day_ist(t))), rec)
    return rec


def read_shadow(item, day=None):
    p = os.path.join(shadow_dir(), '%s_%s.jsonl' % (item, day or day_ist()))
    try:
        with open(p, encoding='utf-8') as f:
            return [json.loads(x) for x in f if x.strip()]
    except OSError:
        return []


# ------------------------------------------------------------------ money / card helpers (same style as b3_common)
_MONEY = re.compile(r'\$\s?([\d][\d,]*(?:\.\d+)?)\s?([kKmMbB])?')


def money_val(s):
    m = _MONEY.search(str(s or ''))
    if not m:
        return None
    try:
        v = float(m.group(1).replace(',', ''))
    except ValueError:
        return None
    return v * {'k': 1e3, 'm': 1e6, 'b': 1e9}.get((m.group(2) or '').lower(), 1.0)


def fmt_usd(v):
    """$1.54M, $85.1k, $979k, $512 (same as b3_common.fmt_usd); None for v <= 0."""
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


def fmt_pct(p, signed=False):
    if p is None:
        return '?'
    body = ('%.1f' % abs(p)).rstrip('0').rstrip('.') if abs(p) < 10 else '%d' % round(abs(p))
    if not signed:
        return body + '%'
    return ('+' if p > 0 else MINUS if p < 0 else '') + body + '%'


DEX_LINK = re.compile(r'\[([^\]]+)\]\((https://dexscreener\.com/([a-z0-9_-]+)/([A-Za-z0-9]+))\)')
_TICK = re.compile(r'(?<![\w$])[$#]([A-Za-z][A-Za-z0-9]{0,14})\b')


def card_ticker(text):
    """Ticker from the first DexScreener link text, else the first $TICKER, else None."""
    for ln in (text or '').split('\n'):
        m = DEX_LINK.search(ln)
        if m:
            t = m.group(1).strip().strip('$*# ').strip()
            if t and t.lower() != 'dexscreener':
                return t.split()[0]
    m = _TICK.search(text or '')
    return m.group(1) if m else None


def blocks(text):
    """Paragraph blocks: [(start, end)] line ranges separated by blank lines."""
    lines = (text or '').split('\n')
    out, start = [], None
    for i, ln in enumerate(lines):
        if ln.strip():
            if start is None:
                start = i
        elif start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(lines)))
    return out


def token_blocks(text):
    """Paragraph blocks where a paragraph with no DexScreener link (a metric table, a footer) is merged into the paragraph
    before it, so one token's headline, table and lines form one block."""
    lines = (text or '').split('\n')
    out = []
    for s, e in blocks(text):
        has = any(DEX_LINK.search(lines[i]) or 'dexscreener.com/' in lines[i] for i in range(s, e))
        if out and not has:
            out[-1] = (out[-1][0], e)
        else:
            out.append((s, e))
    return out


_AGE = re.compile(r'(\d+(?:\.\d+)?)\s*(m|min|h|d|mo|y)\b')


def age_hours(s):
    """'40m' -> 0.67, '6h' -> 6, '2d 4h' -> 52, '3.1d' -> 74.4, '10mo' -> 7300, '~4mo' -> 2920. None if absent."""
    tot, hit = 0.0, False
    for num, unit in _AGE.findall(str(s or '')):
        hit = True
        v = float(num)
        tot += {'m': v / 60, 'min': v / 60, 'h': v, 'd': v * 24, 'mo': v * 730, 'y': v * 8760}[unit]
    return round(tot, 3) if hit else None


def block_age_hours(lines):
    """Age from a ⏱ top line, a '🌱 6h' tag, or an '| Age |' table row."""
    for ln in lines:
        s = ln.lstrip('> ').strip()
        if s.startswith('⏱'):
            return age_hours(s[1:].split('·')[0])
        m = re.search(r'🌱\s*([\d.]+\s*(?:m|min|h|d|mo|y)\b(?:\s*\d+\s*(?:m|h)\b)?)', s)
        if m:
            return age_hours(m.group(1))
        m = re.match(r'^\|\s*Age\s*\|\s*([^|]+)\|', s)
        if m:
            return age_hours(m.group(1))
    return None
