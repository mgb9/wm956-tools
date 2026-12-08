# WM956 site checker

A small free tool for the WM956-15 Enterprise eCommerce Solutions module at WMG, University of Warwick.

Give it product-page URLs and it reports the eCommerce platform, whether the page has Product structured data (and which details AI shopping agents use are missing from it), the payment options and marketing tools the page shows, whether the site has an llms.txt file, and which AI training, search and agent bots robots.txt blocks. It ends with a short summary students can adapt for a report.

- **Student page:** https://mgb9.github.io/wm956-tools/
- **Run in Colab:** https://colab.research.google.com/github/mgb9/wm956-tools/blob/main/site_checker.ipynb
- **Script:** `site_checker.py` (Python 3, standard library only)
- **Browser version:** `checker.js`, loaded by `index.html`. Needs the small proxy in `worker.js` (see below).

## Switching on the browser version (one-off, about five minutes, free)

Browsers cannot read other websites' HTML directly, so the page needs a tiny proxy. `worker.js` is one, for Cloudflare's free plan.

1. Sign up at https://dash.cloudflare.com (free).
2. Workers & Pages > Create > Create Worker. Name it `wm956-proxy`. Deploy.
3. Click **Edit code**, delete the sample code, paste the whole of `worker.js`, click **Deploy**.
4. Copy the Worker URL, which looks like `https://wm956-proxy.<your-subdomain>.workers.dev`.
5. Edit `index.html` in this repo: find `const PROXY = "";` near the bottom and put the Worker URL between the quotes. Commit.

Two minutes later the "Check these sites" button works for everyone. The Worker only answers requests from this GitHub Pages site, only fetches public http(s) pages, and caps each at 2 MB. Cloudflare's free plan allows 100,000 requests a day, which is far more than a cohort will use.

If you ever want to turn the browser version off, set `PROXY` back to `""`. The page then shows a notice and points students to Colab.

## Checking a change (the tests)

The checker exists twice: `site_checker.py`, and the same logic in JavaScript for the browser version (`checker.js`). The tests make sure both still give the right answers, and the same answers as each other. They do not use the internet: each test is a small made-up site in `tests/cases.json`.

```
python3 tests/run.py
```

It prints how many checks passed, and what went wrong for any that failed. The browser half needs [Node.js](https://nodejs.org); without it only the Python half is checked. Run it after any change to the checking code, and add a made-up site to `tests/cases.json` for anything new the tool should recognise. Students do not need the `tests` folder.

## Publishing (one-off, about five minutes)

1. On github.com, create a new **public** repository called `wm956-tools`.
2. Upload these six files to it: `index.html`, `checker.js`, `site_checker.py`, `site_checker.ipynb`, `worker.js`, `README.md`. The `tests` folder is optional: the site works without it.
3. Settings > Pages > Source: **Deploy from a branch**, branch **main**, folder **/ (root)** > Save.
4. After a minute or two the page is live at https://mgb9.github.io/wm956-tools/ and the Colab link works.

If you use a different repository name, replace `wm956-tools` in `index.html`, `site_checker.ipynb` and this file.
