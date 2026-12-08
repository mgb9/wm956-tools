// WM956 site checker: the browser version's checking code. It is the same logic as site_checker.py,
// written in JavaScript: keep the two in step, and run  python3 tests/run.py  after changing either.
// index.html loads this file and adds the buttons and the results table.

// Each platform is recognised only by HTML tags or page code that the platform itself adds.
// Just mentioning a platform's name (in a review, tutorial or link) must never be enough.
const FINGERPRINTS = [
  ["Shopify", [/<(script|link)[^>]+cdn\.shopify\.com/i, /Shopify\.theme\s*=/i, /class=["'][^"']*\bshopify-section\b/i]],
  ["WooCommerce", [/<body[^>]*\bclass=["'][^"']*\bwoocommerce-no-js\b/i, /<meta(?=[^>]+name=["']generator["'])[^>]+content=["']WooCommerce \d/i,
                   /<script[^>]+id=["'](woocommerce|wc-add-to-cart)-js/i, /<(script|link)[^>]+\/wp-content\/plugins\/woocommerce\//i]],
  ["Adobe Commerce (Magento)", [/<script[^>]+type=["']text\/x-magento-init/i, /<(script|link)[^>]+\/static\/(version\d+\/)?frontend\//i]],
  ["BigCommerce", [/<(script|link)[^>]+cdn\d+\.bigcommerce\.com/i, /\bBCData\s*=/i]],
  ["Salesforce Commerce Cloud", [/<(script|link)[^>]+demandware\.static/i, /\/on\/demandware\.store\/Sites-[\w-]+-Site\//i]],
  ["Wix", [/<meta(?=[^>]+name=["']generator["'])[^>]+content=["']Wix\.com/i, /<(script|link)[^>]+static\.parastorage\.com/i]],
  ["Squarespace", [/<!-- This is Squarespace\. -->/i, /Static\.SQUARESPACE_CONTEXT/i, /assets\.squarespace\.com/i]],
  ["PrestaShop", [/\bvar prestashop\s*=/i, /<meta(?=[^>]+name=["']generator["'])[^>]+content=["']PrestaShop["']/i, /<(script|link)[^>]+\/modules\/ps_/i]],
  ["Shopware", [/<(script|link)[^>]+\/bundles\/storefront\//i, /<(script|link)[^>]+\/theme\/[0-9a-f]{32}\//i]],
  ["EKM", [/<!-- EKM Theme:/i, /<(script|link)[^>]+(\/ekmps\/shops\/|cdn\.ekmsecure\.com)/i]],
  ["Visualsoft", [/<meta[^>]+name=["']vs_status_checker/i]],
  // Checked after WooCommerce, so this means a WordPress site with no WooCommerce shop on this page
  ["WordPress (no WooCommerce)", [/<meta(?=[^>]+name=["']generator["'])[^>]+content=["']WordPress \d/i, /<(script|link)[^>]+\/wp-(content|includes)\//i]],
  ["Headless (Next.js)", [/<script[^>]+\/_next\/static\//i, /<script[^>]+id=["']__NEXT_DATA__/i]],
];

const AI_BOTS = {
  // Collect pages to train AI models. Blocking these does not take a shop out of AI search.
  training: ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended", "meta-externalagent", "CCBot", "Bytespider"],
  // Index pages so AI assistants can find and cite them (ChatGPT search, Claude, Perplexity).
  search: ["OAI-SearchBot", "Claude-SearchBot", "PerplexityBot"],
  // Fetch a page when a person asks an assistant to, e.g. to compare products or check a price.
  agents: ["ChatGPT-User", "Claude-User", "Perplexity-User"],
};

// Product details that AI shopping agents (and Google's shopping results) use to compare and recommend
// products. Each entry: the label to report, then the schema.org properties that count.
const DETAILS = [
  ["image", ["image"]],
  ["brand", ["brand"]],
  ["GTIN/MPN", ["gtin", "gtin8", "gtin12", "gtin13", "gtin14", "mpn"]],  // barcode or manufacturer part number
  ["reviews", ["aggregateRating", "review"]],
  ["shipping", ["shippingDetails"]],
  ["returns", ["hasMerchantReturnPolicy"]],
];

// Payment options the page shows: a logo, button or widget for the method (found in its alt text, label,
// class or image file name), or the provider's own payment code. The name in ordinary text or a link is not enough.
const PAYMENTS = [
  ["PayPal", "pay[ _-]?pal"],
  ["Klarna", "klarna"],
  ["Clearpay", "clearpay|afterpay"],             // one company: Clearpay in the UK, Afterpay elsewhere
  ["Apple Pay", "apple[ _-]?pay"],
  ["Google Pay", "google[ _-]?pay"],
  ["Shop Pay", "shop[ _-]?pay\\b|pi-shopify_pay"],  // Shopify's own fast checkout; pi-shopify_pay is its icon
  ["Amazon Pay", "amazon[ _-]?pay"],
];

// Marketing tools, each recognised by the code it loads. Many shops load these later through Google Tag Manager,
// so they are not in the page itself: "Google Tag Manager" on its own often means "more tools than we can see".
const MARKETING = [
  ["Google Tag Manager", [/googletagmanager\.com\/(gtm\.js|ns\.html)/i, /['"]GTM-[A-Z0-9]{4,}['"]/i]],
  ["Google Analytics", [/googletagmanager\.com\/gtag\/js\?id=G-/i, /gtag\(\s*['"]config['"]\s*,\s*['"]G-/i, /google-analytics\.com\/(analytics|ga)\.js/i]],
  ["Google Ads", [/googletagmanager\.com\/gtag\/js\?id=AW-/i, /['"]AW-\d{6,}['"]/i, /googleadservices\.com\/pagead\/conversion/i]],
  ["Meta Pixel", [/connect\.facebook\.net\/[\w-]+\/fbevents\.js/i, /fbq\(\s*['"]init['"]/i]],
  ["TikTok Pixel", [/analytics\.tiktok\.com\/i18n\/pixel\//i]],
  ["Pinterest Tag", [/s\.pinimg\.com\/ct\/core\.js/i]],
  ["Klaviyo", [/static\.klaviyo\.com\/onsite\/js\//i, /a\.klaviyo\.com\/media\/js\//i]],          // email marketing
  ["Hotjar", [/static\.hotjar\.com\/c\/hotjar-/i]],                                               // records visits
  ["Microsoft Clarity", [/clarity\.ms\/tag\//i]],                                                  // records visits
  ["Trustpilot", [/widget\.trustpilot\.com\/bootstrap\//i, /class=["'][^"']*\btrustpilot-widget\b/i]],  // reviews
  ["Yotpo", [/(cdn-widgetsrepository|staticw2|cdn-loyalty)\.yotpo\.com/i]],                        // reviews
  ["Feefo", [/api\.feefo\.com\/api\/javascript\//i]],                                              // reviews
  ["Reviews.io", [/widget\.reviews\.(io|co\.uk)\//i]],                                              // reviews
];

// The columns of the results: the name used in the CSV file (the same as the Python version), then the table heading.
// To add a column, add it here and fill it in inside check().
const COLUMNS = [
  ["url", "URL"],
  ["platform", "Platform"],
  ["product_schema", "Product data"],
  ["price", "Price"],
  ["availability", "Availability"],
  ["missing_details", "Missing details"],
  ["payments_shown", "Payment options shown"],
  ["marketing_tools", "Marketing tools found"],
  ["llms_txt", "llms.txt"],
  ["ai_training_blocked", "AI training bots blocked"],
  ["ai_search_blocked", "AI search bots blocked"],
  ["ai_agents_blocked", "AI agent bots blocked"],
];

// Words the results use for "nothing here" and "this failed". check() writes them and summary() looks for them.
const NONE = "none";                        // e.g. no details missing, no bots blocked
const NONE_FOUND = "none found";            // no payment options or marketing tools seen on the page
const NO_ROBOTS = "no robots.txt";
const COULD_NOT_FETCH = "could not fetch";  // followed by the reason, e.g. "could not fetch (HTTP 403)"

// Fetch a file from the top of the site the page is on, e.g. https://shop.example/robots.txt
// get(address) fetches a page and returns its text. If the site answers with an HTTP error, it must throw
// an Error whose message is e.g. "HTTP 404" and whose .status is the number. index.html passes its proxy here.
function siteFile(url, name, get) {
  return get(new URL(url).origin + "/" + name);
}

function platform(html) {
  for (const [name, pats] of FINGERPRINTS) if (pats.some(p => p.test(html))) return name;
  return "Unknown (custom or headless?)";
}

function payments(html) {
  const found = PAYMENTS.filter(([, words]) =>
    new RegExp("<[a-z][\\w-]*\\b[^>]*?\\b(alt|aria-label|aria-labelledby|class|src|data-src)=[\"'][^\"'<>]*?(" + words + ")", "i").test(html)
    || new RegExp("<(" + words + ")[\\w-]*-placement\\b", "i").test(html));  // e.g. <klarna-placement>: Klarna's own "pay in 3" message
  return found.map(([name]) => name).join(", ") || NONE_FOUND;
}

function marketing(html) {
  html = html.replaceAll("\\/", "/");  // addresses inside page data are often written https:\/\/...
  return MARKETING.filter(([, pats]) => pats.some(p => p.test(html))).map(([name]) => name).join(", ") || NONE_FOUND;
}

// JSON-LD values can be a single object or a list of them: take the first object, or {}.
function first(x) {
  if (Array.isArray(x)) x = x[0] || {};
  return x && typeof x === "object" ? x : {};
}

// The price, currency, availability and missing details of a JSON-LD Product, or null if there isn't one.
function jsonldProduct(html) {
  const re = /<script[^>]+application\/ld\+json[^>]*>([\s\S]*?)<\/script>/gi;
  let m;
  while ((m = re.exec(html))) {
    let data; try { data = JSON.parse(m[1].trim()); } catch { continue; }
    const items = Array.isArray(data) ? [...data] : [data];
    for (const it of [...items]) if (it && it["@graph"]) items.push(...it["@graph"]);
    for (const it of items) {
      if (!it || typeof it !== "object") continue;
      const t = it["@type"]; const types = Array.isArray(t) ? t : [t];
      if (types.includes("Product") || types.includes("ProductGroup")) {
        // Shopify now emits ProductGroup, with the offers (and often the barcode) on each variant
        const variant = first(it.hasVariant || {});
        const offers = first((it.offers && Object.keys(it.offers).length ? it.offers : null) || variant.offers || {});
        // some shops put the price in a priceSpecification instead of on the offer itself
        const spec = first(offers.priceSpecification || {});
        const present = v => v && typeof v === "object" ? Object.keys(v).length > 0 : Boolean(v);  // an empty list or {} counts as missing
        const has = keys => [it, variant, offers].some(part => keys.some(k => present(part[k])));
        return { price: offers.price || offers.lowPrice || spec.price || "", currency: offers.priceCurrency || spec.priceCurrency || "",
                 availability: String(offers.availability || "").split("/").pop(),
                 missing: DETAILS.filter(([, keys]) => !has(keys)).map(([label]) => label) };
      }
    }
  }
  return null;
}

// The older way to mark up a product: itemtype/itemprop attributes on the page's own HTML tags.
// Returns the same four things as jsonldProduct, or null if there is no Product.
function microdataProduct(html) {
  const m = /itemtype=["']https?:\/\/schema\.org\/Product(Group)?["']/i.exec(html);
  if (!m) return null;
  const rest = html.slice(m.index + m[0].length);
  // e.g. <meta itemprop="price" content="12.99">, <link itemprop="availability" href=".../InStock">,
  // or <span itemprop="price">12.99</span>
  const prop = name => {
    const tag = new RegExp("<[^>]*\\bitemprop=[\"']" + name + "[\"'][^>]*>", "i").exec(rest);
    if (!tag) return "";
    const attr = /\b(content|href)=["']([^"']*)["']/i.exec(tag[0]);
    if (attr) return attr[2].trim();
    return /^\s*([^<]*)/.exec(rest.slice(tag.index + tag[0].length))[1].trim();
  };
  const missing = DETAILS.filter(([, keys]) => !new RegExp("\\bitemprop=[\"'](" + keys.join("|") + ")[\"']", "i").test(rest)).map(([label]) => label);
  return { price: prop("price") || prop("lowPrice"), currency: prop("priceCurrency"), availability: prop("availability").split("/").pop(), missing };
}

// Look for a Product in JSON-LD first, then in microdata. Returns what the finder found plus "kind"
// (which of the two it was), or null if the page has no Product data.
function productSchema(html) {
  for (const [kind, finder] of [["JSON-LD", jsonldProduct], ["microdata", microdataProduct]]) {
    const found = finder(html);
    if (found) return { kind, ...found };
  }
  return null;
}

// robots.txt is a list of groups: one or more User-agent lines, then the Allow/Disallow rules under them.
function parseRobots(text) {
  const groups = []; let agents = [], rules = [];
  for (let line of text.split(/\r?\n/)) {
    line = line.split("#")[0].trim();
    const i = line.indexOf(":"); if (i < 0) continue;
    const field = line.slice(0, i).trim().toLowerCase(), value = line.slice(i + 1).trim();
    if (field === "user-agent") {
      if (rules.length) { groups.push([agents, rules]); agents = []; rules = []; } // User-agent after rules = new group
      agents.push(value.toLowerCase());
    } else if ((field === "allow" || field === "disallow") && agents.length) rules.push([field, value]);
  }
  if (agents.length) groups.push([agents, rules]);
  return groups;
}

// A rule matches paths that start with it. * matches anything; a final $ means "ends here".
function ruleMatches(pattern, path) {
  let re = pattern.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*");
  if (re.endsWith("\\$")) re = re.slice(0, -2) + "$";
  return new RegExp("^" + re).test(path);
}

// A crawler follows the group(s) that name it; only if none do, the * group.
// The longest matching rule wins; if an Allow and a Disallow are equally long, Allow wins.
function botAllowed(groups, bot, path) {
  const b = bot.toLowerCase();
  const named = groups.filter(([agents]) => agents.includes(b));
  const rules = (named.length ? named : groups.filter(([agents]) => agents.includes("*"))).flatMap(([, rs]) => rs);
  let verdict = "allow", longest = -1;
  for (const [kind, pattern] of rules) {
    if (pattern && ruleMatches(pattern, path) && (pattern.length > longest || (pattern.length === longest && kind === "allow"))) {
      verdict = kind; longest = pattern.length;
    }
  }
  return verdict === "allow";
}

// For each kind of AI bot, which ones does robots.txt stop from reading this page?
async function aiBotsBlocked(url, get) {
  const u = new URL(url), path = u.pathname + u.search;
  let robots;
  try { robots = await siteFile(url, "robots.txt", get); }
  catch (e) {
    const note = [404, 410].includes(e.status) ? NO_ROBOTS : COULD_NOT_FETCH + " robots.txt (" + e.message + ")";
    return Object.fromEntries(Object.keys(AI_BOTS).map(kind => [kind, note]));
  }
  const groups = parseRobots(robots);
  return Object.fromEntries(Object.entries(AI_BOTS).map(([kind, bots]) =>
    [kind, bots.filter(b => !botAllowed(groups, b, path)).join(", ") || NONE]));
}

// Does the site publish an llms.txt file: a plain-text guide to the site written for AI tools?
async function llmsTxt(url, get) {
  let text;
  try { text = await siteFile(url, "llms.txt", get); }
  catch (e) { return [404, 410].includes(e.status) ? "no" : "could not check (" + e.message + ")"; }
  // many sites answer every missing address with an ordinary web page instead of an error
  return !text.trim() || text.trimStart().startsWith("<") ? "no" : "yes";
}

async function check(url, get) {
  const row = Object.fromEntries(COLUMNS.map(([column]) => [column, ""]));  // every column starts empty
  row.url = url;
  let html;
  try { html = await get(url); }
  catch (e) {
    row.platform = COULD_NOT_FETCH + " (" + e.message + ")";
    return row;
  }
  row.platform = platform(html);
  const product = productSchema(html);
  if (product) {
    row.product_schema = "yes (" + product.kind + ")";
    row.price = product.price ? (product.price + " " + product.currency).trim() : "";
    row.availability = product.availability;
    row.missing_details = product.missing.join(", ") || NONE;
  } else {
    row.product_schema = "no";
  }
  row.payments_shown = payments(html);
  row.marketing_tools = marketing(html);
  row.llms_txt = await llmsTxt(url, get);
  for (const [kind, blocked] of Object.entries(await aiBotsBlocked(url, get))) row["ai_" + kind + "_blocked"] = blocked;
  return row;
}

// A few plain sentences comparing the sites, to adapt for a report. Same wording as the Python version.
function summary(rows) {
  const count = (n, word) => n + " " + word + (n === 1 ? "" : "s");  // "1 site", "2 sites"
  const today = new Date().toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  const lines = ["Checked " + count(rows.length, "site") + " on " + today + "."];
  const ok = rows.filter(r => !r.platform.startsWith(COULD_NOT_FETCH));
  // e.g. "www.argos.co.uk (HTTP 403)": the site's name and the reason in brackets from "could not fetch (...)"
  const failed = rows.filter(r => !ok.includes(r)).map(r => r.url.split("/")[2] + r.platform.slice(COULD_NOT_FETCH.length));
  if (failed.length) lines.push(failed.length + " could not be fetched: " + failed.join(", ") + "."
    + (failed.some(f => f.includes("HTTP 403")) ? " HTTP 403 usually means the site turns away automated visitors." : ""));
  if (!ok.length) return lines;
  // count things, most common first (ties keep the order they were first seen, as in Python)
  const mostCommon = items => { const c = new Map(); for (const x of items) c.set(x, (c.get(x) || 0) + 1); return [...c].sort((a, b) => b[1] - a[1]); };
  lines.push("Platforms: " + mostCommon(ok.map(r => r.platform)).map(([name, count]) => name + " " + count).join(", ") + ".");
  const withData = ok.filter(r => r.product_schema !== "no");
  lines.push("Product data: found on " + withData.length + " of " + count(ok.length, "page") + ".");
  if (withData.length) {
    const complete = withData.filter(r => r.missing_details === NONE).length;
    const missing = mostCommon(withData.flatMap(r => r.missing_details.split(", ")).filter(d => d !== NONE));
    let line = "All six details AI shopping agents use: " + complete + " of " + withData.length + ".";
    if (missing.length) line += " Missing most often: " + missing.map(([d, c]) => d + " (" + c + ")").join(", ") + ".";
    lines.push(line);
  }
  for (const [column, what, unit] of [["payments_shown", "Payment options shown", "page"], ["marketing_tools", "Marketing tools found", "site"]]) {
    const found = mostCommon(ok.filter(r => r[column] !== NONE_FOUND).flatMap(r => r[column].split(", ")));
    const none = ok.filter(r => r[column] === NONE_FOUND).length;
    lines.push(what + ", out of " + count(ok.length, unit) + ": " + (found.map(([t, c]) => t + " " + c).join(", ") || "none") + "."
      + (found.length && none ? " None found on " + none + "." : ""));
  }
  lines.push("llms.txt: published by " + ok.filter(r => r.llms_txt === "yes").length + " of " + count(ok.length, "site") + ".");
  const checked = ok.filter(r => !r.ai_training_blocked.startsWith(COULD_NOT_FETCH));
  if (checked.length) {
    const blocking = g => checked.filter(r => ![NONE, NO_ROBOTS].includes(r["ai_" + g + "_blocked"])).length;
    lines.push("AI bots, out of " + count(checked.length, "site") + " checked: training bots blocked by " + blocking("training")
      + ", search bots by " + blocking("search") + ", agent bots by " + blocking("agents") + ".");
  }
  if (checked.length < ok.length) lines.push("robots.txt could not be checked for " + (ok.length - checked.length) + ".");
  return lines;
}

// Lets the tests (tests/run.js) load this file with Node.js. Browsers skip this line.
if (typeof module !== "undefined") module.exports = { FINGERPRINTS, AI_BOTS, DETAILS, PAYMENTS, MARKETING, COLUMNS, check, summary };
