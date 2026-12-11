"""Item 5: dev single-sided sell wall."""
import b4_sell_wall as SW
from helpers import set_flags, shadow

PAIR = {'dexId': 'meteora', 'labels': ['DLMM'], 'pairAddress': 'PoolDLMM1', 'priceUsd': '0.002',
        'liquidity': {'usd': 18_400, 'base': 9_000_000, 'quote': 2}}
BAL = {'dexId': 'meteora', 'labels': ['DLMM'], 'pairAddress': 'PoolBal', 'priceUsd': '0.002',
       'liquidity': {'usd': 18_000, 'base': 4_500_000, 'quote': 60}}


class Helius:
    def __init__(self, owner):
        self.calls, self.owner = [], owner

    def __call__(self, method, params):
        self.calls.append(method)
        if method == 'getSignaturesForAddress':
            return [{'signature': 'sigNew'}, {'signature': 'sigOld'}]
        return {'transaction': {'message': {'accountKeys': [self.owner, 'x']}}}


def test_candidate_and_balanced():
    c = SW.candidates([PAIR, BAL])
    assert len(c) == 1 and c[0]['dex'] == 'Meteora DLMM' and round(c[0]['wall_usd']) == 18_000
    assert SW.candidates([PAIR], 'base') == []                  # EVM skipped in this pack


def test_dev_match_and_unknown_and_cache():
    h = Helius('DevWallet')
    assert SW.review([PAIR], 'solana', ['DevWallet'], h, ticker='WALL') == []        # shadow: no card lines
    assert shadow('sell_wall')[0]['after'] == '🧱 Dev sell wall: $18k of tokens single-sided above price (Meteora DLMM)'
    set_flags(SELL_WALL_LIVE=1)
    assert SW.review([PAIR], 'solana', ['DevWallet'], h) == [
        '🧱 Dev sell wall: $18k of tokens single-sided above price (Meteora DLMM)']
    assert SW.review([PAIR], 'solana', ['Other'], h) == ['🧱 Single-sided sell wall: $18k (owner unknown)']
    assert h.calls == ['getSignaturesForAddress', 'getTransaction']            # cached 24 h: 2 calls for 3 reviews
    assert SW.review([BAL], 'solana', ['DevWallet'], h) == []


def test_owner_unknown_without_helius():
    set_flags(SELL_WALL_LIVE=1)
    assert SW.review([PAIR], 'solana') == ['🧱 Single-sided sell wall: $18k (owner unknown)']
