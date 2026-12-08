"""
WM956 live demo: a tiny "what is this site built with, and can an AI agent read it?" checker.

Give it a list of URLs. For each one it reports:
  - the eCommerce platform (from fingerprints in the HTML)
  - whether the page carries Product structured data (JSON-LD or microdata) with a price
  - which AI crawlers the site's robots.txt blocks from that page: training, search and agent bots

Standard library only, so it runs anywhere Python runs (Google Colab is easiest in class).
Usage:  python site_checker.py https://www.gymshark.com/products/... https://another-shop.com/product/...
"""
import sys, re, json, csv, socket, ssl, urllib.request, urllib.parse, urllib.error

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
    # Checked after WooCommerce, so this means a WordPress site with no WooCommerce shop on this page.
    ("WordPress (no WooCommerce)", [r'<meta[^>]+content=["\']WordPress \d', r'<(script|link)[^>]+/wp-(content|includes)/']),
    ("Headless (Next.js)", [r"_next/static", r"__NEXT_DATA__"]),
]

AI_BOTS = {
    # Collect pages to train AI models. Blocking these does not take a shop out of AI search.
    "training": ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "meta-externalagent", "CCBot", "Bytespider"],
    # Index pages so AI assistants can find and cite them (ChatGPT search, Claude, Perplexity).
    "search":   ["OAI-SearchBot", "Claude-SearchBot", "PerplexityBot"],
    # Fetch a page when a person asks an assistant to, e.g. to compare products or check a price.
    "agents":   ["ChatGPT-User", "Claude-User", "Perplexity-User"],
}


def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def why(e):
    """A short, readable reason a fetch failed."""
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code}"
    reason = getattr(e, "reason", e)
    if isinstance(reason, TimeoutError) or "timed out" in str(reason):
        return "timed out"
    if isinstance(reason, socket.gaierror):
        return "site not found"
    if isinstance(reason, ssl.SSLError):
        return "security certificate problem"
    return e.__class__.__name__


def platform(html):
    for name, patterns in FINGERPRINTS:
        if any(re.search(p, html, re.I) for p in patterns):
            return name
    return "Unknown (custom or headless?)"


def jsonld_product(html):
    """Return (price, currency, availability) from a JSON-LD Product, or None if there isn't one."""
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
                return (offers.get("price") or offers.get("lowPrice"), offers.get("priceCurrency"),
                        str(offers.get("availability", "")).split("/")[-1])
    return None


def microdata_product(html):
    """The older way to mark up a product: itemtype/itemprop attributes on the page's own HTML tags.
    Return (price, currency, availability), or None if there is no Product."""
    m = re.search(r'itemtype=["\']https?://schema\.org/Product(Group)?["\']', html, re.I)
    if not m:
        return None
    rest = html[m.end():]

    def prop(name):
        # e.g. <meta itemprop="price" content="12.99">, <link itemprop="availability" href=".../InStock">,
        # or <span itemprop="price">12.99</span>
        tag = re.search(r'<[^>]*\bitemprop=["\']%s["\'][^>]*>' % name, rest, re.I)
        if not tag:
            return ""
        attr = re.search(r'\b(content|href)=["\']([^"\']*)["\']', tag.group(0), re.I)
        if attr:
            return attr.group(2).strip()
        return re.match(r'\s*([^<]*)', rest[tag.end():]).group(1).strip()

    return (prop("price") or prop("lowPrice"), prop("priceCurrency"), prop("availability").split("/")[-1])


def product_schema(html):
    """Return (kind, price, currency, availability). kind is "JSON-LD", "microdata" or None."""
    for kind, finder in (("JSON-LD", jsonld_product), ("microdata", microdata_product)):
        found = finder(html)
        if found:
            return (kind, *found)
    return (None, None, None, None)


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
    """For each kind of AI bot, which ones does robots.txt stop from reading this page?"""
    parts = urllib.parse.urlsplit(url)
    path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    try:
        robots = fetch(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except Exception as e:
        missing = isinstance(e, urllib.error.HTTPError) and e.code in (404, 410)
        note = "no robots.txt" if missing else f"could not fetch robots.txt ({why(e)})"
        return {kind: note for kind in AI_BOTS}
    groups = parse_robots(robots)
    return {kind: ", ".join(b for b in bots if not bot_allowed(groups, b, path)) or "none"
            for kind, bots in AI_BOTS.items()}


def check(url):
    row = {"url": url}
    try:
        html = fetch(url)
    except Exception as e:
        row.update(platform=f"could not fetch ({why(e)})")
        return row
    row["platform"] = platform(html)
    kind, price, cur, avail = product_schema(html)
    row["product_schema"] = f"yes ({kind})" if kind else "no"
    row["price"] = f"{price} {cur or ''}".strip() if price else ""
    row["availability"] = avail or ""
    for group, blocked in ai_bots_blocked(url).items():
        row[f"ai_{group}_blocked"] = blocked
    return row


if __name__ == "__main__":
    urls = sys.argv[1:] or [u.strip() for u in sys.stdin if u.strip()]
    rows = [check(u) for u in urls]
    cols = ["url", "platform", "product_schema", "price", "availability",
            "ai_training_blocked", "ai_search_blocked", "ai_agents_blocked"]
    with open("site_check.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    for r in rows:
        print("\n" + r["url"])
        for c in cols[1:]:
            if r.get(c):
                print(f"  {c:20} {r[c]}")
    print("\nSaved site_check.csv")
