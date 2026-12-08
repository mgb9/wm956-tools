// The browser half of the tests: runs the page's own checking code on the made-up sites in cases.json
// and prints the results for run.py to compare. Run the tests with:  python3 tests/run.py
const fs = require("fs"), path = require("path");
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

// The checking code lives in index.html's last <script>, above the line that starts the page's own buttons.
const page = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
const code = page.slice(page.lastIndexOf("<script>") + 8, page.lastIndexOf("</script>")).split("const $ = s =>")[0];
const lib = new Function("fake", code + `
  viaProxy = url => fake.get(url);  // stand in for the internet
  return { FINGERPRINTS, AI_BOTS, DETAILS, PAYMENTS, MARKETING, check, summary };`);

// The page uses shorter names for some columns than the CSV file does.
const KEYS = { product_schema: "schema", availability: "avail", missing_details: "missing", payments_shown: "payments",
  marketing_tools: "marketing", llms_txt: "llms", ai_training_blocked: "training", ai_search_blocked: "search", ai_agents_blocked: "agents" };
const COLUMNS = ["url", "platform", "product_schema", "price", "availability", "missing_details", "payments_shown", "marketing_tools",
  "llms_txt", "ai_training_blocked", "ai_search_blocked", "ai_agents_blocked"];
const toCsvNames = row => Object.fromEntries(COLUMNS.map(c => [c, row[KEYS[c] || c]]));
const toPageNames = row => Object.fromEntries(COLUMNS.map(c => [KEYS[c] || c, row[c] === undefined ? "" : row[c]]));

(async () => {
  const fake = {};
  const c = lib(fake);
  const sites = [];
  for (const site of cases.sites) {
    const origin = new URL(site.url).origin;
    const files = { [site.url]: site.page === undefined ? "" : site.page,
      [origin + "/robots.txt"]: site.robots === undefined ? 404 : site.robots, [origin + "/llms.txt"]: site.llms === undefined ? 404 : site.llms };
    fake.get = async url => {
      const body = files[url];
      // a number means "answer with this HTTP error", reported the way the page's proxy reports it
      if (typeof body === "number") throw Object.assign(new Error("HTTP " + body), { status: body });
      return body;
    };
    sites.push(toCsvNames(await c.check(site.url)));
  }
  console.log(JSON.stringify({
    lists: { platforms: c.FINGERPRINTS.map(([name]) => name), ai_bots: c.AI_BOTS, details: c.DETAILS, payments: c.PAYMENTS,
             marketing: c.MARKETING.map(([name]) => name), columns: COLUMNS },
    sites,
    summaries: cases.summaries.map(s => c.summary(s.rows.map(toPageNames))),
  }));
})();
