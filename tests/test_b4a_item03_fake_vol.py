"""Item 3: fake volume is a ⚠️ warning, not a kill."""
import b4_fake_vol as FV
from helpers import set_flags, shadow

ROW = {'vol24': 373_100, 'liquidity': 60_000, 'buys24': 25, 'sells24': 16, 'mcap': 400_000, 'top10_pct': 85,
       'symbol': 'WASH', 'chain': 'solana', 'contract': 'Wash111'}


def test_line_text():
    info = FV.wash_info(ROW)
    assert info['kind'] == 'per_txn'
    assert FV.warn_line(info) == '⚠️ Volume looks fake: $9.1k per trade, 41 trades in 24h — size small'










