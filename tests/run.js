// The browser half of the tests: runs checker.js on the made-up sites in cases.json
// and prints the results for run.py to compare. Run the tests with:  python3 tests/run.py
const fs = require("fs"), path = require("path");
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

const c = require(path.join(__dirname, "..", "checker.js"));

(async () => {
  const sites = [];
  for (const site of cases.sites) {
    const origin = new URL(site.url).origin;
    const files = { [site.url]: site.page === undefined ? "" : site.page,
      [origin + "/robots.txt"]: site.robots === undefined ? 404 : site.robots, [origin + "/llms.txt"]: site.llms === undefined ? 404 : site.llms };
    const get = async url => {  // stands in for the internet
      const body = files[url];
      // a number means "answer with this HTTP error", reported the way the page's proxy reports it
      if (typeof body === "number") throw Object.assign(new Error("HTTP " + body), { status: body });
      return body;
    };
    sites.push(await c.check(site.url, get));
  }
  console.log(JSON.stringify({
    lists: { platforms: c.FINGERPRINTS.map(([name]) => name), ai_bots: c.AI_BOTS, details: c.DETAILS, payments: c.PAYMENTS,
             marketing: c.MARKETING.map(([name]) => name), columns: c.COLUMNS.map(([column]) => column) },
    sites,
    summaries: cases.summaries.map(s => c.summary(s.rows)),
  }));
})();
