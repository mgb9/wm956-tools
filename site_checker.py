"""
WM956 live demo: a tiny "what is this site built with, and can an AI agent read it?" checker.

Give it a list of URLs. For each one it reports:
  - the eCommerce platform (from fingerprints in the HTML)
  - whether the page carries Product structured data (JSON-LD or microdata) with a price, and which
    details AI shopping agents use are missing from it (image, brand, GTIN/MPN, reviews, shipping, returns)
  - which payment options the page shows (PayPal, Klarna, Apple Pay...) and which marketing tools it loads
    (Google Analytics, Meta Pixel, Klaviyo, Trustpilot...)
  - whether the site publishes an llms.txt file for AI tools
  - which AI crawlers the site's robots.txt blocks from that page: training, search and agent bots

It checks up to 8 sites at once, then prints a short comparison you can adapt for a report.

Standard library only, so it runs anywhere Python runs (Google Colab is easiest in class).
Usage:  python site_checker.py https://www.gymshark.com/products/... https://another-shop.com/product/...
"""
import sys, re, json, csv, socket, ssl, datetime, urllib.request, urllib.parse, urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127 Safari/537.36"

# Each platform is recognised only by HTML tags or page code that the platform itself adds.
# Just mentioning a platform's name (in a review, tutorial or link) must never be enough.
FINGERPRINTS = [
    ("Shopify",        [r'<(script|link)[^>]+cdn\.shopify\.com', r'Shopify\.theme\s*=', r'class=["\'][^"\']*\bshopify-section\b']),
    ("WooCommerce",    [r'<body[^>]*\bclass=["\'][^"\']*\bwoocommerce-no-js\b',
                        r'<meta(?=[^>]+name=["\']generator["\'])[^>]+content=["\']WooCommerce \d',
                        r'<script[^>]+id=["\'](woocommerce|wc-add-to-cart)-js',
                        r'<(script|link)[^>]+/wp-content/plugins/woocommerce/']),
    ("Adobe Commerce (Magento)", [r'<script[^>]+type=["\']text/x-magento-init', r'<(script|link)[^>]+/static/(version\d+/)?frontend/']),
    ("BigCommerce",    [r'<(script|link)[^>]+cdn\d+\.bigcommerce\.com', r'\bBCData\s*=']),
    ("Salesforce Commerce Cloud", [r'<(script|link)[^>]+demandware\.static', r'/on/demandware\.store/Sites-[\w-]+-Site/']),
    ("Wix",            [r'<meta(?=[^>]+name=["\']generator["\'])[^>]+content=["\']Wix\.com', r'<(script|link)[^>]+static\.parastorage\.com']),
    ("Squarespace",    [r"<!-- This is Squarespace\. -->", r"Static\.SQUARESPACE_CONTEXT", r"assets\.squarespace\.com"]),
    ("PrestaShop",     [r'\bvar prestashop\s*=', r'<meta(?=[^>]+name=["\']generator["\'])[^>]+content=["\']PrestaShop["\']', r'<(script|link)[^>]+/modules/ps_']),
    ("Shopware",       [r'<(script|link)[^>]+/bundles/storefront/', r'<(script|link)[^>]+/theme/[0-9a-f]{32}/']),
    ("EKM",            [r"<!-- EKM Theme:", r'<(script|link)[^>]+(/ekmps/shops/|cdn\.ekmsecure\.com)']),
    ("Visualsoft",     [r'<meta[^>]+name=["\']vs_status_checker']),
    # Checked after WooCommerce, so this means a WordPress site with no WooCommerce shop on this page.
    ("WordPress (no WooCommerce)", [r'<meta(?=[^>]+name=["\']generator["\'])[^>]+content=["\']WordPress \d', r'<(script|link)[^>]+/wp-(content|includes)/']),
    ("Headless (Next.js)", [r'<script[^>]+/_next/static/', r'<script[^>]+id=["\']__NEXT_DATA__']),
]

AI_BOTS = {
    # Collect pages to train AI models. Blocking these does not take a shop out of AI search.
    "training": ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "meta-externalagent", "CCBot", "Bytespider"],
    # Index pages so AI assistants can find and cite them (ChatGPT search, Claude, Perplexity).
    "search":   ["OAI-SearchBot", "Claude-SearchBot", "PerplexityBot"],
    # Fetch a page when a person asks an assistant to, e.g. to compare products or check a price.
    "agents":   ["ChatGPT-User", "Claude-User", "Perplexity-User"],
}

# Product details that AI shopping agents (and Google's shopping results) use to compare and recommend
# products. Each entry: the label to report, then the schema.org properties that count.
DETAILS = [
    ("image",    ["image"]),
    ("brand",    ["brand"]),
    ("GTIN/MPN", ["gtin", "gtin8", "gtin12", "gtin13", "gtin14", "mpn"]),   # barcode or manufacturer part number
    ("reviews",  ["aggregateRating", "review"]),
    ("shipping", ["shippingDetails"]),
    ("returns",  ["hasMerchantReturnPolicy"]),
]

# Payment options the page shows: a logo, button or widget for the method (found in its alt text, label,
# class or image file name), or the provider's own payment code. The name in ordinary text or a link is not enough.
PAYMENTS = [
    ("PayPal",     r"pay[ _-]?pal"),
    ("Klarna",     r"klarna"),
    ("Clearpay",   r"clearpay|afterpay"),               # one company: Clearpay in the UK, Afterpay elsewhere
    ("Apple Pay",  r"apple[ _-]?pay"),
    ("Google Pay", r"google[ _-]?pay"),
    ("Shop Pay",   r"shop[ _-]?pay\b|pi-shopify_pay"),  # Shopify's own fast checkout; pi-shopify_pay is its icon
    ("Amazon Pay", r"amazon[ _-]?pay"),
]

# Marketing tools, each recognised by the code it loads. Many shops load these later through Google Tag Manager,
# so they are not in the page itself: "Google Tag Manager" on its own often means "more tools than we can see".
MARKETING = [
    ("Google Tag Manager", [r"googletagmanager\.com/(gtm\.js|ns\.html)", r"['\"]GTM-[A-Z0-9]{4,}['\"]"]),
    ("Google Analytics",   [r"googletagmanager\.com/gtag/js\?id=G-", r"gtag\(\s*['\"]config['\"]\s*,\s*['\"]G-",
                            r"google-analytics\.com/(analytics|ga)\.js"]),
    ("Google Ads",         [r"googletagmanager\.com/gtag/js\?id=AW-", r"['\"]AW-\d{6,}['\"]", r"googleadservices\.com/pagead/conversion"]),
    ("Meta Pixel",         [r"connect\.facebook\.net/[\w-]+/fbevents\.js", r"fbq\(\s*['\"]init['\"]"]),
    ("TikTok Pixel",       [r"analytics\.tiktok\.com/i18n/pixel/"]),
    ("Pinterest Tag",      [r"s\.pinimg\.com/ct/core\.js"]),
    ("Klaviyo",            [r"static\.klaviyo\.com/onsite/js/", r"a\.klaviyo\.com/media/js/"]),            # email marketing
    ("Hotjar",             [r"static\.hotjar\.com/c/hotjar-"]),                                           # records visits
    ("Microsoft Clarity",  [r"clarity\.ms/tag/"]),                                                        # records visits
    ("Trustpilot",         [r"widget\.trustpilot\.com/bootstrap/", r"class=[\"'][^\"']*\btrustpilot-widget\b"]),  # reviews
    ("Yotpo",              [r"(cdn-widgetsrepository|staticw2|cdn-loyalty)\.yotpo\.com"]),                 # reviews
    ("Feefo",              [r"api\.feefo\.com/api/javascript/"]),                                         # reviews
    ("Reviews.io",         [r"widget\.reviews\.(io|co\.uk)/"]),                                           # reviews
]

# The columns of the results, in the order they appear in the table and the CSV file.
COLUMNS = ["url", "platform", "product_schema", "price", "availability", "missing_details", "payments_shown",
           "marketing_tools", "llms_txt", "ai_training_blocked", "ai_search_blocked", "ai_agents_blocked"]

# Words the results use for "nothing here" and "this failed". check() writes them and summary() looks for them.
NONE = "none"                        # e.g. no details missing, no bots blocked
NONE_FOUND = "none found"            # no payment options or marketing tools seen on the page
NO_ROBOTS = "no robots.txt"
COULD_NOT_FETCH = "could not fetch"  # followed by the reason, e.g. "could not fetch (HTTP 403)"


def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="ignore")


def site_file(url, name):
    """Fetch a file from the top of the site the page is on, e.g. https://shop.example/robots.txt"""
    parts = urllib.parse.urlsplit(url)
    return fetch(f"{parts.scheme}://{parts.netloc}/{name}")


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


def payments(html):
    found = []
    for name, words in PAYMENTS:
        in_tag = r'<[a-z][\w-]*\b[^>]*?\b(alt|aria-label|aria-labelledby|class|src|data-src)=["\'][^"\'<>]*?(%s)' % words
        widget = r'<(%s)[\w-]*-placement\b' % words  # e.g. <klarna-placement>: Klarna's own "pay in 3" message
        if re.search(in_tag, html, re.I) or re.search(widget, html, re.I):
            found.append(name)
    return ", ".join(found) or NONE_FOUND


def marketing(html):
    html = html.replace("\\/", "/")  # addresses inside page data are often written https:\/\/...
    return ", ".join(name for name, patterns in MARKETING if any(re.search(p, html, re.I) for p in patterns)) or NONE_FOUND


def first(x):
    """JSON-LD values can be a single object or a list of them: take the first object, or {}."""
    if isinstance(x, list):
        x = x[0] if x else {}
    return x if isinstance(x, dict) else {}


def jsonld_product(html):
    """The price, currency, availability and missing details of a JSON-LD Product, or None if there isn't one."""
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
                # Shopify now emits ProductGroup, with the offers (and often the barcode) on each variant
                variant = item.get("hasVariant") or {}
                variant = first(variant)
                offers = first(item.get("offers") or variant.get("offers") or {})
                # some shops put the price in a priceSpecification instead of on the offer itself
                spec = first(offers.get("priceSpecification") or {})
                has = lambda keys: any(part.get(k) for part in (item, variant, offers) for k in keys)
                return {"price": offers.get("price") or offers.get("lowPrice") or spec.get("price") or "",
                        "currency": offers.get("priceCurrency") or spec.get("priceCurrency") or "",
                        "availability": str(offers.get("availability") or "").split("/")[-1],
                        "missing": [label for label, keys in DETAILS if not has(keys)]}
    return None


def microdata_product(html):
    """The older way to mark up a product: itemtype/itemprop attributes on the page's own HTML tags.
    Returns the same four things as jsonld_product, or None if there is no Product."""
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

    missing = [label for label, keys in DETAILS
               if not re.search(r'\bitemprop=["\'](%s)["\']' % "|".join(keys), rest, re.I)]
    return {"price": prop("price") or prop("lowPrice"), "currency": prop("priceCurrency"),
            "availability": prop("availability").split("/")[-1], "missing": missing}


def product_schema(html):
    """Look for a Product in JSON-LD first, then in microdata. Returns what the finder found plus "kind"
    (which of the two it was), or None if the page has no Product data."""
    for kind, finder in (("JSON-LD", jsonld_product), ("microdata", microdata_product)):
        found = finder(html)
        if found:
            return {"kind": kind, **found}
    return None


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
        robots = site_file(url, "robots.txt")
    except Exception as e:
        missing = isinstance(e, urllib.error.HTTPError) and e.code in (404, 410)
        note = NO_ROBOTS if missing else f"{COULD_NOT_FETCH} robots.txt ({why(e)})"
        return {kind: note for kind in AI_BOTS}
    groups = parse_robots(robots)
    return {kind: ", ".join(b for b in bots if not bot_allowed(groups, b, path)) or NONE
            for kind, bots in AI_BOTS.items()}


def llms_txt(url):
    """Does the site publish an llms.txt file: a plain-text guide to the site written for AI tools?"""
    try:
        text = site_file(url, "llms.txt")
    except urllib.error.HTTPError as e:
        return "no" if e.code in (404, 410) else f"could not check ({why(e)})"
    except Exception as e:
        return f"could not check ({why(e)})"
    # many sites answer every missing address with an ordinary web page instead of an error
    return "no" if not text.strip() or text.lstrip().startswith("<") else "yes"


def check(url):
    row = dict.fromkeys(COLUMNS, "")  # every column starts empty
    row["url"] = url
    try:
        html = fetch(url)
    except Exception as e:
        row["platform"] = f"{COULD_NOT_FETCH} ({why(e)})"
        return row
    row["platform"] = platform(html)
    product = product_schema(html)
    if product:
        price = product["price"]
        if isinstance(price, float) and price.is_integer():
            price = int(price)  # show 12.0 as 12, as the browser version does
        row["product_schema"] = f"yes ({product['kind']})"
        row["price"] = f"{price} {product['currency']}".strip() if price else ""
        row["availability"] = product["availability"]
        row["missing_details"] = ", ".join(product["missing"]) or NONE
    else:
        row["product_schema"] = "no"
    row["payments_shown"] = payments(html)
    row["marketing_tools"] = marketing(html)
    row["llms_txt"] = llms_txt(url)
    for kind, blocked in ai_bots_blocked(url).items():
        row[f"ai_{kind}_blocked"] = blocked
    return row


def check_all(urls, at_once=8):
    """Check several sites at the same time (each one mostly waits for the network). Keeps the order."""
    with ThreadPoolExecutor(max_workers=at_once) as pool:
        return list(pool.map(check, urls))


def summary(rows):
    """A few plain sentences comparing the sites, to adapt for a report. Same wording as the browser version."""
    def count(n, word):  # "1 site", "2 sites"
        return f"{n} {word}{'' if n == 1 else 's'}"
    today = datetime.date.today()
    lines = [f"Checked {count(len(rows), 'site')} on {today.day} {today:%B %Y}."]
    ok = [r for r in rows if not r["platform"].startswith(COULD_NOT_FETCH)]
    # e.g. "www.argos.co.uk (HTTP 403)": the site's name and the reason in brackets from "could not fetch (...)"
    failed = [r["url"].split("/")[2] + r["platform"][len(COULD_NOT_FETCH):] for r in rows if r not in ok]
    if failed:
        line = f"{len(failed)} could not be fetched: " + ", ".join(failed) + "."
        if any("HTTP 403" in f for f in failed):
            line += " HTTP 403 usually means the site turns away automated visitors."
        lines.append(line)
    if not ok:
        return lines
    platforms = Counter(r["platform"] for r in ok)
    lines.append("Platforms: " + ", ".join(f"{name} {count}" for name, count in platforms.most_common()) + ".")
    with_data = [r for r in ok if r["product_schema"] != "no"]
    lines.append(f"Product data: found on {len(with_data)} of {count(len(ok), 'page')}.")
    if with_data:
        complete = sum(1 for r in with_data if r["missing_details"] == NONE)
        missing = Counter(d for r in with_data for d in r["missing_details"].split(", ") if d != NONE)
        line = f"All six details AI shopping agents use: {complete} of {len(with_data)}."
        if missing:
            line += " Missing most often: " + ", ".join(f"{d} ({c})" for d, c in missing.most_common()) + "."
        lines.append(line)
    for column, what, unit in (("payments_shown", "Payment options shown", "page"), ("marketing_tools", "Marketing tools found", "site")):
        found = Counter(t for r in ok if r[column] != NONE_FOUND for t in r[column].split(", "))
        line = f"{what}, out of {count(len(ok), unit)}: " + (", ".join(f"{t} {c}" for t, c in found.most_common()) or "none") + "."
        none = sum(1 for r in ok if r[column] == NONE_FOUND)
        if found and none:
            line += f" None found on {none}."
        lines.append(line)
    llms = sum(1 for r in ok if r["llms_txt"] == "yes")
    lines.append(f"llms.txt: published by {llms} of {count(len(ok), 'site')}.")
    checked = [r for r in ok if not r["ai_training_blocked"].startswith(COULD_NOT_FETCH)]
    if checked:
        blocking = {g: sum(1 for r in checked if r[f"ai_{g}_blocked"] not in (NONE, NO_ROBOTS)) for g in AI_BOTS}
        lines.append(f"AI bots, out of {count(len(checked), 'site')} checked: training bots blocked by {blocking['training']}, "
                     f"search bots by {blocking['search']}, agent bots by {blocking['agents']}.")
    if len(checked) < len(ok):
        lines.append(f"robots.txt could not be checked for {len(ok) - len(checked)}.")
    return lines


if __name__ == "__main__":
    urls = sys.argv[1:] or [u.strip() for u in sys.stdin if u.strip()]
    rows = check_all(urls)
    with open("site_check.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS); w.writeheader(); w.writerows(rows)
    for r in rows:
        print("\n" + r["url"])
        for c in COLUMNS[1:]:
            if r.get(c):
                print(f"  {c:20} {r[c]}")
    print("\nSummary for your report:\n  " + "\n  ".join(summary(rows)))
    print("\nSaved site_check.csv")
