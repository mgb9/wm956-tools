# WM956 site checker

A small free tool for the WM956-15 Enterprise eCommerce Solutions module at WMG, University of Warwick.

Give it product-page URLs and it reports the eCommerce platform, whether the page has Product structured data with a price, and whether robots.txt blocks AI crawlers...

- **Student page:** https://mgb9.github.io/wm956-tools/
- **Run in Colab:** https://colab.research.google.com/github/mgb9/wm956-tools/blob/main/site_checker.ipynb
- **Script:** `site_checker.py` (Python 3, standard library only)

## Publishing (one-off, about five minutes)

1. On github.com, create a new **public** repository called `wm956-tools`.
2. Upload these four files to it: `index.html`, `site_checker.py`, `site_checker.ipynb`, `README.md`.
3. Settings > Pages > Source: **Deploy from a branch**, branch **main**, folder **/ (root)** > Save.
4. After a minute or two the page is live at https://mgb9.github.io/wm956-tools/ and the Colab link works.

If you use a different repository name, replace `wm956-tools` in `index.html`, `site_checker.ipynb` and this file.
