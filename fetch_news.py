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

    # latest.json for anyone who wants the data programmatically
    latest = {
        "updated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at_wib": now_wib.strftime("%Y-%m-%d %H:%M WIB"),
        "prices": prices,
        "fear_greed": fng,
        "headlines": headlines,
    }
    with open(os.path.join(ROOT, "latest.json"), "w") as f:
        json.dump(latest, f, indent=2, ensure_ascii=False)

    # README
    lines = []
    lines.append("# Crypto Market News")
    lines.append("")
    lines.append("Latest crypto market news, prices and sentiment, updated automatically every 6 hours. Headlines link to the original publisher, no full articles are copied here.")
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
