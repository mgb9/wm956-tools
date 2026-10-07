"""
WM956 live demo: a tiny "what is this site built with, and can an AI agent read it?" checker.

Give it a list of URLs. For each one it reports:
  - the eCommerce platform (from fingerprints in the HTML)
  - whether the page carries Product structured data (JSON-LD) with a price
  - whether the site's robots.txt blocks common AI crawlers

Standard library only, so it runs anywhere Python runs (Google Colab is easiest in class).
Usage:  python site_checker.py https://www.gymshark.com/products/... https://another-shop.com/product/...
"""
import sys, re, json, csv, urllib.request, urllib.parse

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127 Safari/537.36"

FINGERPRINTS = [
    ("Shopify",        [r"cdn\.shopify\.com", r"Shopify\.theme", r"shopify-section"]),
    ("WooCommerce",    [r"wp-content/plugins/woocommerce", r"woocommerce-", r"wc-add-to-cart"]),
    ("Adobe Commerce (Magento)", [r"/static/version\d+/", r"Magento_", r"mage/requirejs"]),
    ("BigCommerce",    [r"cdn11\.bigcommerce\.com", r"bigcommerce\.com/s-"]),
    ("Salesforce Commerce Cloud", [r"demandware\.static", r"dwanalytics", r"/on/demandware\.store/"]),
    ("Wix",            [r"static\.wixstatic\.com", r"wix-code"]),
    ("Squarespace",    [r"squarespace\.com", r"static1\.squarespace"]),
    ("PrestaShop",     [r"prestashop", r"/modules/ps_"]),
    ("commercetools / headless (Next.js)", [r"_next/static", r"__NEXT_DATA__"]),
]

AI_BOTS = ["GPTBot", "ClaudeBot", "Google-Extended", "PerplexityBot", "CCBot"]


def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def platform(html):
    for name, patterns in FINGERPRINTS:
        if any(re.search(p, html, re.I) for p in patterns):
            return name
    return "Unknown (custom or headless?)"


def product_schema(html):
    """Return (has_product, price, currency, availability) from JSON-LD, if present."""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        # also look inside @graph
        for item in list(items):
            if isinstance(item, dict) and "@graph" in item:
                items.extend(item["@graph"])
        for item in items:
            if not isinstance(item, dict):
                continue
            t = item.get("@type", "")
            types = t if isinstance(t, list) else [t]
            if "Product" in types or "ProductGroup" in types:
                # Shopify now emits ProductGroup with the offers on each variant
                offers = item.get("offers") or {}
                if not offers and item.get("hasVariant"):
                    first = item["hasVariant"][0] if isinstance(item["hasVariant"], list) else item["hasVariant"]
                    offers = first.get("offers", {}) if isinstance(first, dict) else {}
                if isinstance(offers, list):
                    offers = offers[0] if offers else {}
                return (True, offers.get("price") or offers.get("lowPrice"), offers.get("priceCurrency"),
                        str(offers.get("availability", "")).split("/")[-1])
    return (False, None, None, None)


def ai_bots_blocked(url):
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url))
    try:
        robots = fetch(root + "/robots.txt")
    except Exception:
        return "no robots.txt"
    blocked = []
    agent = None
    for line in robots.splitlines():
        line = line.split("#")[0].strip()
        if line.lower().startswith("user-agent:"):
            agent = line.split(":", 1)[1].strip()
        elif line.lower().startswith("disallow:") and agent in AI_BOTS:
            if line.split(":", 1)[1].strip() == "/":
                blocked.append(agent)
    return ", ".join(sorted(set(blocked))) or "none blocked"


def check(url):
    row = {"url": url}
    try:
        html = fetch(url)
    except Exception as e:
        row.update(platform="could not fetch (" + e.__class__.__name__ + ")")
        return row
    row["platform"] = platform(html)
    has, price, cur, avail = product_schema(html)
    row["product_schema"] = "yes" if has else "no"
    row["price"] = f"{price} {cur or ''}".strip() if price else ""
    row["availability"] = avail or ""
    row["ai_bots_blocked"] = ai_bots_blocked(url)
    return row


if __name__ == "__main__":
    urls = sys.argv[1:] or [u.strip() for u in sys.stdin if u.strip()]
    rows = [check(u) for u in urls]
    cols = ["url", "platform", "product_schema", "price", "availability", "ai_bots_blocked"]
    with open("site_check.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    for r in rows:
        print("\n" + r["url"])
        for c in cols[1:]:
            if r.get(c):
                print(f"  {c:17} {r[c]}")
    print("\nSaved site_check.csv")
