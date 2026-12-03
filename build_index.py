#!/usr/bin/env python3
"""
Bouwt het zoekbestand voor De Gele Flamingo.

Gebruik (lokaal, Python 3, geen extra pakketten nodig):
    python3 build_index.py --out zoekindex.json

Haalt via de openbare shopdata producten, collecties en blogartikelen op
(geen token nodig) en schrijft één compact bestand.
"""
import argparse, html, json, re, sys, time, urllib.request, urllib.error

BASE = "https://www.degeleflamingo.com"
UA = "Mozilla/5.0 (DGF zoekindex builder)"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def strip_html(s):
    s = re.sub(r"<script.*?</script>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<style.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def paged(key, path, per_page=250, max_pages=100):
    out = []
    for page in range(1, max_pages + 1):
        data = get(f"{BASE}{path}?limit={per_page}&page={page}")
        items = data.get(key, [])
        if not items:
            break
        out.extend(items)
        if len(items) < per_page:
            break
        time.sleep(0.3)  # vriendelijk voor de shop
    return out


def blog_handles(max_pages=40):
    """Blogartikel-handles uit de blogpagina's halen (de JSON-endpoints bestaan niet voor deze shop)."""
    handles = []
    seen = set()
    for page in range(1, max_pages + 1):
        req = urllib.request.Request(f"{BASE}/blogs/news?page={page}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            page_html = r.read().decode("utf-8", "replace")
        found = re.findall(r'href="/blogs/news/([a-z0-9-]+)"', page_html)
        new = [h for h in found if h not in seen]
        if not new:
            break
        for h in new:
            seen.add(h)
            handles.append(h)
        time.sleep(0.3)
    return handles


def fetch_article(handle):
    req = urllib.request.Request(f"{BASE}/blogs/news/{handle}", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        page_html = r.read().decode("utf-8", "replace")
    m = re.search(r'<meta property="og:title" content="([^"]+)"', page_html) or re.search(r"<title>([^<]+)</title>", page_html)
    title = html.unescape(m.group(1)) if m else handle
    title = re.sub(r"\s*[|–-]\s*De Gele Flamingo.*$", "", title).strip()
    body = (re.search(r"<article.*?</article>", page_html, flags=re.S | re.I) or [page_html])
    body = body.group(0) if hasattr(body, "group") else body[0]
    return {"title": title, "text": strip_html(body)[:1500]}


def fetch_blogs():
    out = []
    for handle in blog_handles():
        try:
            a = fetch_article(handle)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as e:
            print(f"Waarschuwing: blog {handle} overgeslagen ({e})", file=sys.stderr)
            continue
        out.append({"handle": handle, "title": a["title"], "text": a["text"]})
        time.sleep(0.2)
    return out


def has_products(handle):
    """True als de collectie minstens een product bevat (anders geen zoekresultaat)."""
    try:
        d = get(f"{BASE}/collections/{handle}/products.json?limit=1")
        time.sleep(0.2)
        return bool(d.get("products"))
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError):
        return False

def build(out_path):
    index = []

    # Collecties: alle openbare collecties
    colls = paged("collections", "/collections.json")
    for c in colls:
        if not has_products(c["handle"]):
            print(f"Overgeslagen (leeg): {c['handle']}", file=sys.stderr)
            continue
        index.append({
            "type": "collectie",
            "title": c.get("title", ""),
            "url": f"{BASE}/collections/{c['handle']}",
            "text": strip_html(c.get("body_html", "")),
            "keywords": [],
        })

    # Blogs: artikelen uit de blog "news" (via de blogpagina's)
    try:
        arts = fetch_blogs()
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as e:
        print(f"Waarschuwing: blogs niet opgehaald ({e}).", file=sys.stderr)
        arts = []
    for a in arts:
        index.append({
            "type": "blog",
            "title": a["title"],
            "url": f"{BASE}/blogs/news/{a['handle']}",
            "text": a["text"],
            "keywords": [],
        })

    # Producten: alleen beschikbare producten; we bewaren alleen de tekst om op te zoeken,
    # zonder links naar losse producten.
    prods = paged("products", "/products.json")
    for p in prods:
        if not any(v.get("available") for v in p.get("variants", [])):
            continue
        index.append({
            "type": "product",
            "title": p.get("title", ""),
            "vendor": p.get("vendor", ""),
            "product_type": p.get("product_type", ""),
            "tags": p.get("tags", []),
            "text": strip_html(p.get("body_html", ""))[:600],
            "keywords": [],
        })

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"gebouwd": time.strftime("%Y-%m-%d"), "items": index}, f, ensure_ascii=False)
    by_type = {}
    for it in index:
        by_type[it["type"]] = by_type.get(it["type"], 0) + 1
    print(f"Klaar: {len(index)} items -> {out_path}", by_type)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="zoekindex.json")
    args = ap.parse_args()
    build(args.out)
