"""Block-layout alert card (production card rules from 10-11 Dec 2026, re-implemented compactly for this repo).
Top line: "⏱ age · chain · MC · ATH $x (−y%) · Liq $ (% of mcap) · Vol 1h $ · 24h $", then short emoji lines, the
📋 Action line, links, and a searchable tag line. Data by CoinGecko."""
import b4_common as C

SETUP_EMOJI = {"buy": "🟢", "mid": "🟡", "sell": "🔴"}


def age_txt(h):
    if h is None:
        return "?"
    if h < 1:
        return "%dm" % max(1, round(h * 60))
    if h < 48:
        return "%dh" % round(h)
    return "%dd" % round(h / 24)


def top_line(t):
    ath = t.get("ath_mcap")
    if ath and t.get("mcap"):
        ath_txt = "ATH %s (%s)" % (C.fmt_usd(ath), C.fmt_pct((t["mcap"] / ath - 1) * 100, signed=True) if ath > t["mcap"] else "at ATH")
    else:
        ath_txt = "ATH n/a"
    liq_pct = (t["liq"] / t["mcap"] * 100) if t.get("liq") and t.get("mcap") else None
    return "⏱ %s · SOL · MC %s · %s · Liq %s (%s of mcap) · Vol 1h %s · 24h %s" % (
        age_txt(t.get("age_h")), C.fmt_usd(t.get("mcap")), ath_txt, C.fmt_usd(t.get("liq")),
        C.fmt_pct(liq_pct) if liq_pct is not None else "?", t.get("vol1h_label") or "n/a", C.fmt_usd(t.get("vol24")))


def render(t, topic, action, lines, risks, tags):
    head = "%s **$%s** · %s" % (SETUP_EMOJI.get(t.get("setup"), "🟡"), t["tick"], t.get("name") or "")
    out = [topic, "", head, top_line(t)]
    out += lines
    out += risks
    out.append("📋 Action: %s" % action)
    out.append("🔗 [Chart](https://www.geckoterminal.com/solana/pools/%s) · [DexScreener](https://dexscreener.com/solana/%s)"
               " · [X search](https://x.com/search?q=%s)" % (t["pool"], t["pool"], t["ca"]))
    out.append("CA: `%s`" % t["ca"])
    out.append("$%s %s" % (t["tick"], " ".join("#" + x for x in tags)))
    out.append("Data by CoinGecko · " + C.NFA)
    return "\n".join(out)
