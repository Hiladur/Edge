"""Bundle #4A item 5 (CRITERIA -> shadow): a dev's single-sided LP is a resting sell wall.

Solana only (EVM Uni v3/v4 ranges need position reads: skipped in this pack). No new paid calls except the optional owner
lookup below, which only runs for tokens that already get a card.
  candidate: a Meteora DLMM / DAMM pool whose base-token side is >= 90% of its liquidity
             (DexScreener liquidity.base x priceUsd vs liquidity.usd) and the wall >= $5k
  owner:     pool creator = the dev or a dev-funded wallet  -> '🧱 Dev sell wall: $18k of tokens single-sided above price (Meteora DLMM)'
             owner unknown                                -> '🧱 Single-sided sell wall: $18k (owner unknown)'
  owner lookup (Helius): at most 1 getSignaturesForAddress + 1 getTransaction per pool, cached 24 h (estimate <= 300
  credits/day). The caller passes `helius(method, params)`; tests pass a stub. Flags SELL_WALL_SHADOW 1 / SELL_WALL_LIVE 0.
"""
from __future__ import annotations

import json
import os
import re
import time

import b4_common as C

ONE_SIDED_SHARE = 0.90        # guess, shadow-test
MIN_WALL_USD = 5_000          # guess, shadow-test
OWNER_CACHE_TTL = 24 * 3600
METEORA = re.compile(r'meteora|dlmm|damm', re.I)


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def candidates(pairs, chain='solana'):
    """DexScreener pairs -> [{'pool', 'dex', 'wall_usd', 'base_share'}] for one-sided Meteora pools."""
    out = []
    if str(chain).lower() != 'solana':
        return out
    for p in pairs or []:
        try:
            dex = ' '.join(str(x) for x in (p.get('dexId'), *(p.get('labels') or [])))
            if not METEORA.search(dex):
                continue
            liq = p.get('liquidity') or {}
            usd, base = _f(liq.get('usd')), _f(liq.get('base'))
            price = _f(p.get('priceUsd'))
            if not usd or base is None or price is None:
                continue
            base_usd = base * price
            share = base_usd / usd if usd > 0 else 0
            if share >= ONE_SIDED_SHARE and base_usd >= MIN_WALL_USD:
                kind = 'Meteora DLMM' if re.search(r'dlmm', dex, re.I) else 'Meteora DAMM' if re.search(r'damm', dex, re.I) else 'Meteora'
                out.append({'pool': p.get('pairAddress'), 'dex': kind, 'wall_usd': base_usd, 'base_share': round(share, 3)})
        except Exception:
            continue
    return out


def _cache_path():
    return os.path.join(C.shadow_dir(), 'sell_wall_owner_cache.json')


def _load_cache():
    try:
        with open(_cache_path(), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(d):
    try:
        os.makedirs(C.shadow_dir(), exist_ok=True)
        tmp = _cache_path() + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f)
        os.replace(tmp, _cache_path())
    except Exception:
        pass


def pool_owner(pool, helius, now=None):
    """Fee payer of the pool's oldest visible signature (creator). <= 2 Helius calls per pool per 24 h. None if unknown."""
    now = now or time.time()
    cache = _load_cache()
    hit = cache.get(pool)
    if hit and now - hit.get('ts', 0) < OWNER_CACHE_TTL:
        return hit.get('owner')
    owner = None
    try:
        sigs = helius('getSignaturesForAddress', [pool, {'limit': 1000}]) or []
        if sigs:
            sig = sigs[-1].get('signature') if isinstance(sigs[-1], dict) else None
            if sig:
                tx = helius('getTransaction', [sig, {'maxSupportedTransactionVersion': 0, 'encoding': 'json'}]) or {}
                keys = ((tx.get('transaction') or {}).get('message') or {}).get('accountKeys') or []
                if keys:
                    k0 = keys[0]
                    owner = k0.get('pubkey') if isinstance(k0, dict) else k0
    except Exception:
        owner = None
    cache[pool] = {'ts': now, 'owner': owner}
    for k in [k for k, v in cache.items() if now - v.get('ts', 0) > OWNER_CACHE_TTL]:
        cache.pop(k, None)
    _save_cache(cache)
    return owner


def wall_line(c, owner=None, dev_wallets=()):
    devs = {str(x) for x in dev_wallets or () if x}
    if owner and owner in devs:
        return '🧱 Dev sell wall: %s of tokens single-sided above price (%s)' % (C.fmt_usd(c['wall_usd']), c['dex'])
    return '🧱 Single-sided sell wall: %s (owner unknown)' % C.fmt_usd(c['wall_usd'])


def review(pairs, chain, dev_wallets=(), helius=None, ticker=None, ca=None, source=None, now=None):
    """-> list of lines (live) / [] (shadow or nothing). Always logs in shadow. Never raises."""
    try:
        live, shadow = C.mode('SELL_WALL')
        if not (live or shadow):
            return []
        lines = []
        for c in candidates(pairs, chain):
            owner = pool_owner(c['pool'], helius, now) if (helius and c.get('pool')) else None
            ln = wall_line(c, owner, dev_wallets)
            C.shadow_log('sell_wall', 'SELL_WALL_%s' % ('LIVE' if live else 'SHADOW'), source=source, chain=chain, ca=ca,
                         ticker=ticker, before=None, after=ln, reason='one-sided %d%% base, %s' % (
                             round(c['base_share'] * 100), 'dev match' if ln.startswith('🧱 Dev') else 'owner unknown'),
                         pool=c['pool'], owner=owner, wall_usd=round(c['wall_usd']))
            lines.append(ln)
        return lines if live else []
    except Exception:
        return []
