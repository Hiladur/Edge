"""One scan pass (new glue for the Long Tail submission, 12 Dec 2026; card rules and checks are production modules).

discover (CoinGecko onchain trending + new Solana pools) -> placeholder gates (config.json) -> enrich (4h OHLCV, trades
-> ATH, support zone, buy pressure) -> production checks (LP verdict, fake volume, liquidity ratio, Vol 1h, support
bounce vs breakout) -> route to an action-first topic -> card. Tokens with no action are dropped (no information-only cards).
"""
import datetime as dt
import json
import os
import time

import ath_store
import b3_support_bounce as SB
import b4_fake_vol as FV
import b4_liq_ratio as LR
import b4_lp_verdict as LV
import b4_vol1h as V1
import card
import followup
import gt
import routes
import telegram

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config():
    for name in ("config.json", "config.example.json"):
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f), name
    raise SystemExit("config.example.json missing")


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_pool(p):
    a = p.get("attributes") or {}
    base = (((p.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id") or ""
    ca = base.split("_", 1)[1] if "_" in base else None
    vol, tx = a.get("volume_usd") or {}, a.get("transactions") or {}
    created = a.get("pool_created_at")
    age_h = None
    if created:
        try:
            age_h = (time.time() - dt.datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()) / 3600
        except ValueError:
            pass
    h1, h24 = tx.get("h1") or {}, tx.get("h24") or {}
    return {"pool": a.get("address") or p.get("id", "").split("_", 1)[-1], "ca": ca,
            "name": (a.get("name") or "").split(" / ")[0], "tick": (a.get("name") or "?").split(" / ")[0][:15],
            "price": _f(a.get("base_token_price_usd")), "mcap": _f(a.get("market_cap_usd")) or _f(a.get("fdv_usd")),
            "liq": _f(a.get("reserve_in_usd")), "vol1h": _f(vol.get("h1")), "vol6h": _f(vol.get("h6")),
            "vol24": _f(vol.get("h24")), "m5": _f(vol.get("m5")), "age_h": age_h,
            "buys1h": h1.get("buys") or 0, "sells1h": h1.get("sells") or 0,
            "buys24": h24.get("buys") or 0, "sells24": h24.get("sells") or 0,
            "makers": None, "dex": (((p.get("relationships") or {}).get("dex") or {}).get("data") or {}).get("id"),
            "locked_pct": _f(a.get("locked_liquidity_percentage"))}


def discover(cfg):
    seen, out = set(), []
    for path in ("networks/solana/trending_pools?page=1", "networks/solana/new_pools?page=1"):
        js = gt.get(path) or {}
        for p in js.get("data") or []:
            t = parse_pool(p)
            if t["ca"] and t["ca"] not in seen:
                seen.add(t["ca"])
                t["from"] = "new" if "new_pools" in path else "trending"
                out.append(t)
    return out


def gates(t, g):
    """Placeholder gates. Real production values are private; see config.example.json."""
    if not t["mcap"] or t["mcap"] < g["min_mcap_usd"]:
        return "mcap below floor"
    if not t["liq"] or t["liq"] < g["min_liq_usd"]:
        return "liquidity below floor"
    if (t["vol24"] or 0) < g["min_vol24_usd"]:
        return "24h volume below floor"
    return None


def candles_4h(t):
    js = gt.get("networks/solana/pools/%s/ohlcv/hour?aggregate=4&limit=120&currency=usd" % t["pool"]) or {}
    rows = (((js.get("data") or {}).get("attributes") or {}).get("ohlcv_list")) or []
    return sorted([[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])] for r in rows])


def support_zone(c4h, g, price=None):
    """Nearest 4h swing low (pivot: lower than the 2 candles each side) below the current price, widened to a zone.
    Falls back to the lowest low of the window. Placeholder geometry from config."""
    if len(c4h) < 8:
        return None, None
    cs = c4h[-g["zone_lookback_4h"]:]
    piv = [cs[i][3] for i in range(2, len(cs) - 2)
           if cs[i][3] <= min(cs[j][3] for j in range(i - 2, i + 3))]
    below = [x for x in piv if price and x < price]
    lo = max(below) if below else min(c[3] for c in cs)
    return (round(lo, 12), round(lo * (1 + g["zone_width_pct"] / 100), 12)), "4h swing low"


def evaluate(t, cfg):
    g = cfg["gates"]
    c4h = candles_4h(t)
    supply = (t["mcap"] / t["price"]) if t.get("price") else None
    hi = max([c[2] for c in c4h], default=None)
    card_ath = (hi * supply) if (hi and supply) else None
    ath_store.observe(t["ca"], "solana", mc=t["mcap"], card_ath=card_ath)
    t["ath_mcap"], _src = ath_store.ath_for(t["ca"], "solana", mc=t["mcap"], card_ath=card_ath, age_h=t["age_h"], allow_network=False)
    v1, t["vol1h_label"] = V1.resolve(t["vol1h"], t["vol6h"], t["vol24"], t["m5"], t["age_h"])
    buy_share = t["buys1h"] / max(1, t["buys1h"] + t["sells1h"])
    t["setup"] = "buy" if buy_share >= g["buy_led_share"] else ("sell" if buy_share < 1 - g["buy_led_share"] else "mid")

    risks, hard = [], False
    lp = LV.lp_verdict([{"dex": t["dex"], "liq_usd": t["liq"], "locked_pct": t["locked_pct"]}], chain="solana")
    if lp.get("line"):
        risks.append(lp["line"] if lp["line"].startswith("⚠️") else "🔒 " + lp["line"])
    wash = FV.wash_info({"vol24": t["vol24"], "liquidity": t["liq"], "buys24": t["buys24"], "sells24": t["sells24"]})
    if wash:
        risks.append(FV.warn_line(wash)); hard = True
    _, lr = LR.line(t["liq"], t["mcap"], age_h=t["age_h"], pump=str(t["ca"]).endswith("pump"))
    if lr:
        risks.append(lr)
    if c4h and all(c[4] >= c[1] for c in c4h[-12:]):
        risks.append("⚠️ All-green chart, no red 4h candle: check for bundle / fake volume")

    lines = ["%s Buyers %d%% of 1h trades (%d buys / %d sells)" % ("📈" if t["setup"] == "buy" else "📉",
             round(buy_share * 100), t["buys1h"], t["sells1h"])]
    zone, zsrc = support_zone(c4h, g, t["price"])
    now = c4h[-1][0] if c4h else int(time.time())
    if zone and t["price"]:
        v = SB.classify(c4h, zone, now, vol1h=v1, liq=t["liq"])
        z_mc = (C_fmt(zone[0] * supply), C_fmt(zone[1] * supply)) if supply else None
        dist = (t["price"] / zone[1] - 1) * 100
        lines.append("🛡 Support %s–%s (%s, %.0f%% away)" % (z_mc[0], z_mc[1], zsrc, dist) if z_mc else "🛡 Support n/a")
        if v.kind == "bounce" and not hard and t["setup"] == "buy" and dist <= g["max_support_dist_pct"]:
            topic, action = "top_plays", "Enter near %s support (%s); stop below %s" % (z_mc[1], zsrc, z_mc[0])
        elif v.kind == "breakout":
            topic, action = "ab_alerts", "Breakout: wait for retest of %s–%s (%s)" % (z_mc[0], z_mc[1], zsrc)
        else:
            topic, action = "ab_alerts", "Wait for a pullback into %s–%s (%s)" % (z_mc[0], z_mc[1], zsrc)
        if v.reasons:
            lines.append("🧭 " + "; ".join(v.reasons))
    else:
        topic, action = "ab_alerts", "Wait: not enough 4h history for a support level"
    if t["setup"] == "sell":
        return None, "sell-led: no action"
    if t["age_h"] is not None and t["age_h"] < g["launch_age_h"] and topic != "top_plays":
        topic = "new_launches"
    tags = [{"top_plays": "BuyNow", "ab_alerts": "Waiting", "new_launches": "launch"}[topic], "SOL"]
    return {"topic": topic, "action": action, "lines": lines, "risks": risks, "tags": tags}, None


def C_fmt(v):
    import b4_common
    return b4_common.fmt_usd(v)


def run_once(limit=None, verbose=True):
    cfg, cfg_name = load_config()
    data = os.environ.get("DESK_DATA", os.path.join(ROOT, "data"))
    os.makedirs(data, exist_ok=True)
    reg = followup.Registry(os.path.join(data, "followups.json"))
    toks = discover(cfg)
    limit = limit or cfg["max_cards_per_run"]
    sent, dropped = 0, {}
    for t in toks:
        why = gates(t, cfg["gates"])
        if why:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        step = reg.due(t["ca"], t["mcap"])
        if step:
            r = reg.d[t["ca"]]
            telegram.send("followups", "%s\n\n🚀 **$%s** %dx since first alert (+%d%%)\n💰 MC %s (first %s)\nCA: `%s`\nData by CoinGecko"
                          % (routes.V3_TITLES["followups"], t["tick"], step, (step - 1) * 100, C_fmt(t["mcap"]),
                             C_fmt(r["first_mcap"]), t["ca"]), t["ca"])
            continue
        res, why = evaluate(t, cfg)
        if not res:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        text = card.render(t, routes.V3_TITLES[res["topic"]], res["action"], res["lines"], res["risks"], res["tags"])
        telegram.send(res["topic"], text, t["ca"])
        reg.first_seen(t["ca"], t["mcap"], t["tick"], time.time())
        sent += 1
        if sent >= limit:
            break
    reg.save()
    summary = {"discovered": len(toks), "cards": sent, "dropped": dropped, "config": cfg_name, "http": dict(gt.STATS)}
    if verbose:
        print("─" * 72)
        print("scan summary:", json.dumps(summary, ensure_ascii=False))
    return summary
