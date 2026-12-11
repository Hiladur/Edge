"""ATH store (11 Dec 2026, Grok live-data fix): per-CA running max of market cap + one-time GeckoTerminal OHLCV backfill.

Used by scanner_relay/presend.py at send time to fill "ATH ?" (or a missing ATH segment) on the ⏱ top line.
  1. running max: every top line we see updates ath_store.sqlite with the card's MC, the ATH the card itself prints,
     and the highest mcap in our local phase1 snapshots. No network.
  2. backfill, once per CA: GeckoTerminal daily OHLCV (hourly when the token is < 3 days old) for the token's pair,
     via urllib -> gt_netguard -> cg_pro pacing / CoinGecko budget -> gt_cache. ATH mcap = highest candle high x supply,
     supply = current MC / current price (DexScreener tokens/v1, free). Wick rule as alert_context: a high above
     1.5x the best candle close is capped there. Max 2 GT calls + 1 DexScreener call per CA, ever (retry after 6 h on failure,
     max 3 tries). Budget guard: max ATH_BACKFILL_PER_DAY (default 300) backfills per IST day.
ATH mcap is never below the current MC. Returns None only when nothing is known (caller prints "ATH n/a").
Never raises.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import time
import urllib.request

def _db_path():
    return os.environ.get('ATH_STORE_DB') or os.path.join(os.environ.get('DESK_DATA', './data'), 'ath_store.sqlite')
PHASE1 = os.environ.get('PHASE1_DB', '')
RELAY = os.environ.get('RELAY_DB', '')
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
GT = 'https://api.geckoterminal.com/api/v2'
CHAIN_GT = {'solana': 'solana', 'ethereum': 'eth', 'robinhood': 'robinhood', 'elysium': 'elysium', 'bsc': 'bsc',
            'base': 'base', 'arbitrum': 'arbitrum', 'polygon': 'polygon', 'polygon_pos': 'polygon', 'ink': 'ink',
            'optimism': 'optimism', 'avalanche': 'avax'}
WICK_CAP = 1.5
RETRY_S = 6 * 3600
RATE_RETRY_S = 15 * 60     # after a local rate limit, try again on a later card
MAX_TRIES = 3
_MEM = {}          # per process: key -> (ts, ath, src)
_CALLS = {'gt': 0, 'ds': 0}


def _key(ca):
    ca = str(ca or '')
    return ca.lower() if ca.startswith('0x') else ca


def _db():
    con = sqlite3.connect(_db_path(), timeout=3)
    con.execute('CREATE TABLE IF NOT EXISTS ath (k TEXT PRIMARY KEY, ca TEXT, chain TEXT, run_max REAL, run_ts REAL, '
                'bf_ath REAL, bf_ts REAL, bf_tries INTEGER DEFAULT 0, bf_note TEXT, supply REAL)')
    con.execute('CREATE TABLE IF NOT EXISTS budget (day TEXT PRIMARY KEY, n INTEGER)')
    return con


def _ro(path):
    return sqlite3.connect('file:%s?mode=ro' % path, uri=True, timeout=2)


def _day():
    return dt.datetime.now(IST).strftime('%Y-%m-%d')


# ------------------------------------------------------------------ local sources
def snapshot_stats(ca):
    """(max snapshot mcap, first snapshot ts) from phase1.sqlite, read-only."""
    try:
        con = _ro(os.environ.get('B3_PHASE1_DB') or PHASE1)
        best, first = None, None
        try:
            for cid in dict.fromkeys([ca, ca.lower()]):
                for ts, data in con.execute('SELECT ts, data FROM snapshots WHERE contract=?', (cid,)):
                    first = ts if first is None or ts < first else first
                    try:
                        m = (json.loads(data) or {}).get('mcap')
                        if m and (best is None or float(m) > best):
                            best = float(m)
                    except Exception:
                        continue
        finally:
            con.close()
        return best, first
    except Exception:
        return None, None


def pair_of(ca):
    """(chain, pair) with the pair in its original case (Solana addresses are case-sensitive; reg_tokens stores them
    lower-cased, which made GeckoTerminal answer 404). phase1 first, then reg_tokens. (None, None) if unknown."""
    try:
        con = _ro(os.environ.get('B3_PHASE1_DB') or PHASE1)
        try:
            r = con.execute('SELECT chain, pair FROM tokens WHERE contract=? AND pair IS NOT NULL AND pair<>""', (ca,)).fetchone()
            if not r:
                r = con.execute('SELECT chain, pair FROM snapshots WHERE contract=? AND pair IS NOT NULL AND pair<>"" '
                                'ORDER BY ts DESC LIMIT 1', (ca,)).fetchone()
        finally:
            con.close()
        if r and r[1]:
            return r[0], r[1]
    except Exception:
        pass
    try:
        con = _ro(RELAY)
        try:
            r = con.execute('SELECT chain, pair FROM reg_tokens WHERE ca=?', (ca,)).fetchone()
            if not r and str(ca).startswith('0x'):
                r = con.execute('SELECT chain, pair FROM reg_tokens WHERE lower(ca)=lower(?)', (ca,)).fetchone()
        finally:
            con.close()
        if r and r[1]:
            return r[0], r[1]
    except Exception:
        pass
    return None, None


def observe(ca, chain=None, mc=None, card_ath=None):
    """Update the running max for ca with the MC / ATH seen on a card (+ snapshot max). Returns the stored row dict."""
    if not ca:
        return {}
    k = _key(ca)
    try:
        snap, _first = snapshot_stats(ca)
        vals = [float(x) for x in (mc, card_ath, snap) if x]
        con = _db()
        try:
            r = con.execute('SELECT run_max, bf_ath, bf_ts, bf_tries, chain FROM ath WHERE k=?', (k,)).fetchone()
            cur = float(r[0]) if r and r[0] else 0.0
            new = max([cur] + vals) if (vals or cur) else None
            if r:
                con.execute('UPDATE ath SET run_max=?, run_ts=?, chain=COALESCE(chain, ?) WHERE k=?', (new, time.time(), chain, k))
            else:
                con.execute('INSERT INTO ath (k, ca, chain, run_max, run_ts) VALUES (?,?,?,?,?)', (k, ca, chain, new, time.time()))
            con.commit()
            r = con.execute('SELECT run_max, bf_ath, bf_ts, bf_tries, chain, bf_note FROM ath WHERE k=?', (k,)).fetchone()
        finally:
            con.close()
        return {'run_max': r[0], 'bf_ath': r[1], 'bf_ts': r[2], 'bf_tries': r[3] or 0, 'chain': r[4], 'bf_note': r[5]}
    except Exception:
        return {}


# ------------------------------------------------------------------ one-time OHLCV backfill
def _get_json(url, timeout=4.0):
    req = urllib.request.Request(url, headers={'User-Agent': 'swag-ath/1.0', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def ds_price_mc(chain, ca):
    """(price_usd, mcap) of the highest-liquidity DexScreener pair whose base token is ca."""
    try:
        _CALLS['ds'] += 1
        data = _get_json('https://api.dexscreener.com/tokens/v1/%s/%s' % (str(chain).lower(), ca))
        best, out = -1.0, (None, None)
        for p in data if isinstance(data, list) else []:
            base = str(((p or {}).get('baseToken') or {}).get('address') or '')
            if _key(base) != _key(ca):
                continue
            liq = float(((p.get('liquidity') or {}).get('usd')) or 0)
            if liq > best:
                best = liq
                px = float(p.get('priceUsd') or 0) or None
                mc = p.get('marketCap') or p.get('fdv')
                out = (px, float(mc) if mc else None)
        return out
    except Exception:
        return None, None


def ohlcv_ath_price(chain, pair, age_h=None, token=None):
    net = CHAIN_GT.get(str(chain or '').lower())
    if not net or not pair:
        return None
    unit, agg = ('hour', 1) if (age_h is not None and age_h < 72) else ('day', 1)
    url = '%s/networks/%s/pools/%s/ohlcv/%s?aggregate=%d&limit=1000&currency=usd' % (GT, net, pair, unit, agg)
    if token:
        url += '&token=%s' % token
    _CALLS['gt'] += 1
    data = _get_json(url)
    lst = (((data or {}).get('data') or {}).get('attributes') or {}).get('ohlcv_list') or []
    highs = [float(x[2]) for x in lst if len(x) >= 6 and x[2] is not None]
    closes = [float(x[4]) for x in lst if len(x) >= 6 and x[4] is not None and float(x[4]) > 0]
    if not highs:
        return None
    top = max(highs)
    if closes and top > WICK_CAP * max(closes):
        top = WICK_CAP * max(closes)
    return top


def _budget_ok(con, limit):
    d = _day()
    r = con.execute('SELECT n FROM budget WHERE day=?', (d,)).fetchone()
    return (r[0] if r else 0) < limit


def backfill(ca, chain, age_h=None, mc=None):
    """One-time OHLCV backfill. Returns ATH mcap or None. Records the try."""
    k = _key(ca)
    limit = int(os.environ.get('ATH_BACKFILL_PER_DAY') or 300)
    note, ath = None, None
    try:
        con = _db()
        try:
            if not _budget_ok(con, limit):
                return None
            con.execute('INSERT INTO budget (day, n) VALUES (?, 1) ON CONFLICT(day) DO UPDATE SET n = n + 1', (_day(),))
            con.commit()
        finally:
            con.close()
        ch, pair = pair_of(ca)
        chain = chain or ch
        if not pair or not chain:
            note = 'no pair'
        else:
            px_hi = ohlcv_ath_price(chain, pair, age_h, token=ca)
            px, mc_now = ds_price_mc(chain, ca)
            mc_now = mc_now or mc
            if px_hi and px and mc_now:
                ath = px_hi / px * mc_now
                note = 'ok'
            else:
                note = 'no candles' if not px_hi else 'no price/mc'
    except Exception as e:
        note = type(e).__name__
    try:
        con = _db()
        try:
            # a local rate limit (free-GT slot busy / CG daily cap) is not a failed lookup: do not count it as a try
            inc = 0 if note == 'LocalRateLimited' else 1
            con.execute('UPDATE ath SET bf_ts=?, bf_tries=COALESCE(bf_tries,0)+?, bf_note=?, bf_ath=COALESCE(?, bf_ath) WHERE k=?',
                        (time.time(), inc, note, ath, k))
            con.commit()
        finally:
            con.close()
    except Exception:
        pass
    return ath


def _trusted_high(ca, row, age_h=None):
    """True when a '(-0%)' ATH is trustworthy: the OHLCV backfill succeeded, or our snapshots start within 1.5 h of the
    pair creation (DexScreener pairCreatedAt seen in snapshots)."""
    try:
        if row.get('bf_ath') or row.get('bf_note') == 'ok':
            return True
        _best, first = snapshot_stats(ca)
        if not first:
            return False
        if age_h is not None and first <= time.time() - float(age_h) * 3600 + 1.5 * 3600:
            return True                      # our snapshots start at (or before) the token's creation
        con = _ro(os.environ.get('B3_PHASE1_DB') or PHASE1)
        created = None
        try:
            for cid in dict.fromkeys([ca, ca.lower()]):
                for (data,) in con.execute('SELECT data FROM snapshots WHERE contract=? ORDER BY ts LIMIT 50', (cid,)):
                    try:
                        pc = (json.loads(data) or {}).get('pairCreatedAt') or (json.loads(data) or {}).get('pair_created_at')
                        if pc:
                            created = float(pc) / (1000.0 if float(pc) > 1e11 else 1.0)
                            break
                    except Exception:
                        continue
                if created:
                    break
        finally:
            con.close()
        return bool(created and first - created <= 1.5 * 3600)
    except Exception:
        return False


def ath_for(ca, chain=None, mc=None, card_ath=None, age_h=None, allow_network=True):
    """-> (ath_mcap or None, source). source: 'store' | 'backfill' | None."""
    if not ca:
        return None, None
    k = _key(ca)
    try:
        row = observe(ca, chain, mc, card_ath)
        cands = [x for x in (row.get('run_max'), row.get('bf_ath')) if x]
        src = 'store' if cands else None
        done = bool(row.get('bf_ath')) or (row.get('bf_note') == 'ok')
        tries = row.get('bf_tries') or 0
        wait = RATE_RETRY_S if row.get('bf_note') == 'LocalRateLimited' else RETRY_S
        stale = not row.get('bf_ts') or time.time() - float(row.get('bf_ts') or 0) > wait
        if allow_network and not done and tries < MAX_TRIES and stale and os.environ.get('ATH_BACKFILL_OFF') != '1':
            bf = backfill(ca, chain or row.get('chain'), age_h, mc)
            if bf:
                cands.append(bf)
                src = 'backfill'
        if not cands:
            return None, None
        top = max(float(x) for x in cands)
        if mc and top <= float(mc) * 1.0001 and not _trusted_high(ca, row, age_h):
            # the only ATH we know is the current MC, and nothing proves we saw the token's whole life -> unknown
            return None, None
        if mc:
            top = max(top, float(mc))
        return top, src
    except Exception:
        return None, None
