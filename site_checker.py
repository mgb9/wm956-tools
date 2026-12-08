"""
WM956 live demo: a tiny "what is this site built with, and can an AI agent read it?" checker.

Give it a list of URLs. For each one it reports:
  - the eCommerce platform (from fingerprints in the HTML)
  - whether the page carries Product structured data (JSON-LD) with a price
  - whether the site's robots.txt blocks common AI crawlers

Standard library only, so it runs anywhere Python runs (Google Colab is easiest in class).
Usage:  python site_checker.py https://www.gymshark.com/products/... https://another-shop.com/product/...
"""
import sys, re, json, csv, urllib.request, urllib.parse, urllib.error

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127 Safari/537.36"

FINGERPRINTS = [
    ("Shopify",        [r"cdn\.shopify\.com", r"Shopify\.theme", r"shopify-section"]),
    # Only real HTML tags that WooCommerce itself adds. Plain text like "woocommerce-" also matched
    # tutorials and reviews that link to WooCommerce articles or quote its code.
    ("WooCommerce",    [r'<body[^>]*\bclass=["\'][^"\']*\bwoocommerce-no-js\b',
                        r'<meta[^>]+content=["\']WooCommerce \d',
                        r'<script[^>]+id=["\'](woocommerce|wc-add-to-cart)-js',
                        r'<(script|link)[^>]+/wp-content/plugins/woocommerce/']),
    ("Adobe Commerce (Magento)", [r"/static/version\d+/", r"Magento_", r"mage/requirejs"]),
    ("BigCommerce",    [r"cdn11\.bigcommerce\.com", r"bigcommerce\.com/s-"]),
    ("Salesforce Commerce Cloud", [r"demandware\.static", r"dwanalytics", r"/on/demandware\.store/"]),
    ("Wix",            [r"static\.wixstatic\.com", r"wix-code"]),
    # Only markers Squarespace itself puts on every page: a bare "squarespace.com" also matched
    # any page that merely links to Squarespace, such as reviews and blog posts about it.
    ("Squarespace",    [r"<!-- This is Squarespace\. -->", r"Static\.SQUARESPACE_CONTEXT", r"assets\.squarespace\.com"]),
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


def parse_robots(text):
    """Split robots.txt into groups: one or more User-agent lines, then the Allow/Disallow rules under them."""
    groups, agents, rules = [], [], []
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if ":" not in line:
            continue
        field, value = (s.strip() for s in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if rules:  # a User-agent line after some rules starts a new group
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.lower())
        elif field in ("allow", "disallow") and agents:
            rules.append((field, value))
    if agents:
        groups.append((agents, rules))
    return groups


def rule_matches(pattern, path):
    """A rule matches paths that start with it. * matches anything; a final $ means 'ends here'."""
    regex = re.escape(pattern).replace(r"\*", ".*")
    if regex.endswith(r"\$"):
        regex = regex[:-2] + "$"
    return re.match(regex, path) is not None


def bot_allowed(groups, bot, path):
    """A crawler follows the group(s) that name it. Only if none do, it follows the * group.
    The longest matching rule wins; if an Allow and a Disallow are equally long, Allow wins."""
    rules = [r for agents, rs in groups if bot.lower() in agents for r in rs]
    if not any(bot.lower() in agents for agents, _ in groups):
        rules = [r for agents, rs in groups if "*" in agents for r in rs]
    verdict, longest = "allow", -1
    for kind, pattern in rules:
        if pattern and rule_matches(pattern, path):
            if len(pattern) > longest or (len(pattern) == longest and kind == "allow"):
                verdict, longest = kind, len(pattern)
    return verdict == "allow"


def ai_bots_blocked(url):
    """Which AI crawlers does robots.txt stop from reading this page?"""
    parts = urllib.parse.urlsplit(url)
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    try:
        robots = fetch(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except urllib.error.HTTPError as e:
        return "no robots.txt" if e.code in (404, 410) else f"could not fetch robots.txt (HTTP {e.code})"
    except Exception as e:
        return "could not fetch robots.txt (" + e.__class__.__name__ + ")"
    groups = parse_robots(robots)
    blocked = [bot for bot in AI_BOTS if not bot_allowed(groups, bot, path)]
    return ", ".join(blocked) or "none blocked"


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
