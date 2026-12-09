#!/usr/bin/env python3
"""Fetch latest crypto market news + prices and rebuild README, digest and JSON.

Sources are free and need no API key:
- RSS: CoinDesk, Cointelegraph, Decrypt, The Block, Bitcoin Magazine
- Prices: CoinGecko public API (no key)
- Fear & Greed: alternative.me public API (no key)

Only headlines + short descriptions + links are stored. Full articles
stay on the original publisher's site.
"""
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
WIB = timezone(timedelta(hours=7))

FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "The Block": "https://www.theblock.co/rss.xml",
    "Bitcoin Magazine": "https://bitcoinmagazine.com/feed",
}

COINS = [
    ("bitcoin", "Bitcoin", "BTC"),
    ("ethereum", "Ethereum", "ETH"),
    ("solana", "Solana", "SOL"),
    ("binancecoin", "BNB", "BNB"),
    ("ripple", "XRP", "XRP"),
    ("dogecoin", "Dogecoin", "DOGE"),
    ("cardano", "Cardano", "ADA"),
]

UA = {"User-Agent": "crypto-market-news/1.0 (+https://github.com/Ferdiannsy33-pixel/crypto-market-news)"}


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def clean(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_feed(name, url):
    try:
        raw = http_get(url)
    except Exception as e:
        print(f"[skip] {name}: {e}")
        return []
    try:
        root = ET.fromstring(raw)
    except Exception as e:
        print(f"[skip] {name}: bad xml {e}")
        return []
    items = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = clean(it.findtext("link"))
        desc = clean(it.findtext("description"))[:180]
        pub = clean(it.findtext("pubDate"))
        if title and link:
            items.append({"source": name, "title": title, "link": link,
                          "desc": desc, "published": pub})
        if len(items) >= 5:
            break
    print(f"[ok] {name}: {len(items)} headlines")
    return items


def get_prices():
    ids = ",".join(c[0] for c in COINS)
    url = ("https://api.coingecko.com/api/v3/simple/price?ids=" + ids +
           "&vs_currencies=usd&include_24hr_change=true")
    try:
        data = json.loads(http_get(url))
    except Exception as e:
        print(f"[skip] prices: {e}")
        return []
    out = []
    for cid, name, sym in COINS:
        d = data.get(cid)
        if d and d.get("usd") is not None:
            out.append({"name": name, "symbol": sym, "usd": d["usd"],
                        "change_24h": d.get("usd_24h_change")})
    return out


def get_fear_greed():
    try:
        data = json.loads(http_get("https://api.alternative.me/fng/?limit=1"))
        v = data["data"][0]
        return {"value": int(v["value"]), "label": v["value_classification"]}
    except Exception as e:
        print(f"[skip] fear/greed: {e}")
        return None


def get_markets():
    """Top 100 coins by market cap: total cap, BTC dominance, top movers."""
    url = ("https://api.coingecko.com/api/v3/coins/markets"
           "?vs_currency=usd&order=market_cap_desc&per_page=100&page=1"
           "&price_change_percentage=24h")
    try:
        data = json.loads(http_get(url))
    except Exception as e:
        print(f"[skip] markets: {e}")
        return None
    if not data:
        return None
    total = sum(c.get("market_cap") or 0 for c in data)
    btc = next((c for c in data if c.get("id") == "bitcoin"), None)
    dom = (btc["market_cap"] / total * 100) if btc and total else None
    ranked = sorted(data, key=lambda c: c.get("price_change_percentage_24h") or 0)
    losers = [{"name": c["name"], "symbol": c["symbol"].upper(),
               "usd": c.get("current_price"),
               "change_24h": c.get("price_change_percentage_24h")}
              for c in ranked[:5]]
    gainers = [{"name": c["name"], "symbol": c["symbol"].upper(),
                "usd": c.get("current_price"),
                "change_24h": c.get("price_change_percentage_24h")}
               for c in ranked[-5:][::-1]]
    return {"total_market_cap_usd": total, "btc_dominance_pct": dom,
            "gainers": gainers, "losers": losers}


def get_trending():
    try:
        data = json.loads(http_get("https://api.coingecko.com/api/v3/search/trending"))
        out = []
        for c in data.get("coins", [])[:7]:
            item = c.get("item", {})
            out.append({"name": item.get("name"), "symbol": item.get("symbol"),
                        "market_cap_rank": item.get("market_cap_rank")})
        return out
    except Exception as e:
        print(f"[skip] trending: {e}")
        return []


def fmt_price(n):
    if n is None:
        return "-"
    return f"${n:,.2f}" if n >= 1 else f"${n:,.4f}"


def fmt_change(c):
    if c is None:
        return "-"
    arrow = "▲" if c >= 0 else "▼"
    return f"{arrow} {c:+.2f}%"


def esc(s):
    return s.replace("|", "/").replace("\n", " ")


def main():
    now_utc = datetime.now(timezone.utc)
    now_wib = now_utc.astimezone(WIB)
    stamp = now_wib.strftime("%d %b %Y, %H:%M WIB")
    today = now_wib.strftime("%Y-%m-%d")

    headlines = []
    seen = set()
    for name, url in FEEDS.items():
        for h in parse_feed(name, url):
            if h["link"] in seen:
                continue
            seen.add(h["link"])
            headlines.append(h)

    prices = get_prices()
    fng = get_fear_greed()
    markets = get_markets()
    trending = get_trending()

    # latest.json for anyone who wants the data programmatically
    latest = {
        "updated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at_wib": now_wib.strftime("%Y-%m-%d %H:%M WIB"),
        "prices": prices,
        "fear_greed": fng,
        "market": markets,
        "trending": trending,
        "headlines": headlines,
    }
    with open(os.path.join(ROOT, "latest.json"), "w") as f:
        json.dump(latest, f, indent=2, ensure_ascii=False)

    # README
    lines = []
    lines.append("# Crypto Market News")
    lines.append("")
    lines.append("Latest crypto market news, prices and sentiment, updated automatically every 30 minutes. Headlines link to the original publisher, no full articles are copied here.")
    lines.append("")
    lines.append("Live web version: https://ferdiannsy33-pixel.github.io/crypto-market-news/")
    lines.append("")
    lines.append(f"> Last updated: **{stamp}**")
    lines.append("")
    lines.append("## Market snapshot")
    lines.append("")
    if prices:
        lines.append("| Coin | Price (USD) | 24h |")
        lines.append("|---|---|---|")
        for p in prices:
            lines.append(f"| {p['name']} ({p['symbol']}) | {fmt_price(p['usd'])} | {fmt_change(p['change_24h'])} |")
    else:
        lines.append("_Price feed unavailable on this run._")
    lines.append("")
    if fng:
        lines.append(f"**Fear & Greed Index: {fng['value']} ({fng['label']})**")
        lines.append("")
    if markets:
        total = markets["total_market_cap_usd"]
        dom = markets["btc_dominance_pct"]
        lines.append(f"**Total market cap:** ${total:,.0f}" +
                     (f" · **BTC dominance:** {dom:.1f}%" if dom else ""))
        lines.append("")
        lines.append("## Top movers (24h, top 100 coins)")
        lines.append("")
        lines.append("| Top gainers | Price | 24h | Top losers | Price | 24h |")
        lines.append("|---|---|---|---|---|---|")
        for g, l in zip(markets["gainers"], markets["losers"]):
            lines.append(f"| {esc(g['name'])} ({g['symbol']}) | {fmt_price(g['usd'])} | {fmt_change(g['change_24h'])} | {esc(l['name'])} ({l['symbol']}) | {fmt_price(l['usd'])} | {fmt_change(l['change_24h'])} |")
        lines.append("")
    if trending:
        lines.append("## Trending now")
        lines.append("")
        for t in trending:
            rank = f" (rank #{t['market_cap_rank']})" if t.get("market_cap_rank") else ""
            lines.append(f"- {esc(t['name'] or '')} ({esc(t['symbol'] or '')}){rank}")
        lines.append("")
    lines.append("## Latest headlines")
    lines.append("")
    if headlines:
        for h in headlines:
            lines.append(f"- [{esc(h['title'])}]({h['link']}) — _{h['source']}_")
            if h["desc"]:
                lines.append(f"  > {esc(h['desc'])}")
    else:
        lines.append("_News feeds unavailable on this run._")
    lines.append("")
    lines.append("## Archive")
    lines.append("")
    lines.append(f"- [Today's full digest](digests/{today}.md)")
    lines.append("- Older digests live in [`digests/`](digests/)")
    lines.append("")
    lines.append("## Use the data")
    lines.append("")
    lines.append("`latest.json` always holds the newest snapshot in machine readable form: prices, Fear & Greed and headlines with source links. Fetch it raw:")
    lines.append("")
    lines.append("```")
    lines.append("https://raw.githubusercontent.com/Ferdiannsy33-pixel/crypto-market-news/main/latest.json")
    lines.append("```")
    lines.append("")
    lines.append("## Sources")
    lines.append("")
    for name in FEEDS:
        lines.append(f"- {name}")
    lines.append("- CoinGecko (prices), alternative.me (Fear & Greed)")
    lines.append("")
    lines.append("## Disclaimer")
    lines.append("")
    lines.append("Not financial advice. Prices and headlines are fetched from public sources and can be delayed or wrong, always check the original source before acting on anything.")
    lines.append("")
    with open(os.path.join(ROOT, "README.md"), "w") as f:
        f.write("\n".join(lines))

    # daily digest
    os.makedirs(os.path.join(ROOT, "digests"), exist_ok=True)
    d = []
    d.append(f"# Crypto Market Digest — {now_wib.strftime('%d %B %Y')}")
    d.append("")
    d.append(f"Updated {stamp}.")
    d.append("")
    d.append("## Prices")
    d.append("")
    if prices:
        d.append("| Coin | Price (USD) | 24h |")
        d.append("|---|---|---|")
        for p in prices:
            d.append(f"| {p['name']} ({p['symbol']}) | {fmt_price(p['usd'])} | {fmt_change(p['change_24h'])} |")
    if fng:
        d.append("")
        d.append(f"**Fear & Greed Index: {fng['value']} ({fng['label']})**")
    if markets:
        total = markets["total_market_cap_usd"]
        dom = markets["btc_dominance_pct"]
        d.append("")
        d.append(f"**Total market cap:** ${total:,.0f}" +
                 (f" · **BTC dominance:** {dom:.1f}%" if dom else ""))
        d.append("")
        d.append("## Top movers (24h, top 100 coins)")
        d.append("")
        d.append("| Top gainers | Price | 24h | Top losers | Price | 24h |")
        d.append("|---|---|---|---|---|---|")
        for g, l in zip(markets["gainers"], markets["losers"]):
            d.append(f"| {esc(g['name'])} ({g['symbol']}) | {fmt_price(g['usd'])} | {fmt_change(g['change_24h'])} | {esc(l['name'])} ({l['symbol']}) | {fmt_price(l['usd'])} | {fmt_change(l['change_24h'])} |")
        d.append("")
    if trending:
        d.append("## Trending now")
        d.append("")
        for t in trending:
            rank = f" (rank #{t['market_cap_rank']})" if t.get("market_cap_rank") else ""
            d.append(f"- {esc(t['name'] or '')} ({esc(t['symbol'] or '')}){rank}")
        d.append("")
    d.append("## Headlines by source")
    d.append("")
    for name in FEEDS:
        mine = [h for h in headlines if h["source"] == name]
        if not mine:
            continue
        d.append(f"### {name}")
        d.append("")
        for h in mine:
            d.append(f"- [{esc(h['title'])}]({h['link']})")
            if h["desc"]:
                d.append(f"  > {esc(h['desc'])}")
        d.append("")
    with open(os.path.join(ROOT, "digests", f"{today}.md"), "w") as f:
        f.write("\n".join(d))

    print(f"done: {len(headlines)} headlines, {len(prices)} prices, fng={fng}")


if __name__ == "__main__":
    main()
