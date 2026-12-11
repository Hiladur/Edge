"""End-to-end offline test: one scan pass over recorded CoinGecko onchain responses (fixtures/gt), DRY_RUN output."""
import json, os, re

import followup


def test_replay_scan_prints_block_cards(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DESK_REPLAY", "1")
    monkeypatch.setenv("DESK_DATA", str(tmp_path))
    monkeypatch.setenv("DRY_RUN", "1")
    import scan
    summary = scan.run_once()
    out = capsys.readouterr().out
    assert summary["cards"] >= 1 and summary["http"]["replay"] >= 2
    assert "Data by CoinGecko" in out
    for block in out.split("[DRY_RUN → ")[1:]:
        assert re.search(r"⏱ .* · SOL · MC \$.* · (ATH \$|ATH n/a).* · Liq \$.*of mcap\) · Vol 1h .* · 24h ", block)
        assert "📋 Action: " in block and "CA: `" in block
        assert block.split("]")[0] in ("top_plays", "ab_alerts", "new_launches", "followups")
    assert os.path.exists(tmp_path / "followups.json")


def test_doubling_followups():
    assert followup.multiple_step(199, 100) == 1
    assert followup.multiple_step(200, 100) == 2
    assert followup.multiple_step(310, 100) == 3
    assert followup.multiple_step(None, 100) == 0


def test_registry_fires_once_per_step(tmp_path):
    r = followup.Registry(str(tmp_path / "f.json"))
    r.first_seen("CA1", 100_000, "X", 0)
    assert r.due("CA1", 150_000) is None
    assert r.due("CA1", 205_000) == 2
    assert r.due("CA1", 210_000) is None
    assert r.due("CA1", 420_000) == 4
