"""
Checks that site_checker.py and the browser version still give the right answers, and the same
answers as each other. Nothing here touches the internet: each test is a made-up site in cases.json.

Run from the repository folder:   python3 tests/run.py
The browser half needs Node.js (https://nodejs.org). Without it, only the Python half is checked.

cases.json has three parts:
  sites      a made-up site (its page, robots.txt and llms.txt) and the result row it should give.
             A number instead of text means "answer with this HTTP error", e.g. "robots": 404.
             Only the columns listed under "expect" are compared with the expected answer;
             every column is compared between the two versions.
  summaries  result rows and the summary sentences they should produce (without the date line).
  (the lists of platforms, bots, details, payment options and tools are compared automatically)
"""
import json, pathlib, shutil, subprocess, sys, urllib.error, urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import site_checker as sc


def python_results(cases):
    def check(site):
        parts = urllib.parse.urlsplit(site["url"])
        origin = f"{parts.scheme}://{parts.netloc}"
        files = {site["url"]: site.get("page", ""), origin + "/robots.txt": site.get("robots", 404),
                 origin + "/llms.txt": site.get("llms", 404)}

        def fetch(url, timeout=15):
            body = files[url]
            if isinstance(body, int):
                raise urllib.error.HTTPError(url, body, "", {}, None)
            return body
        sc.fetch = fetch  # stand in for the internet
        return sc.check(site["url"])
    return {
        "lists": {"platforms": [name for name, _ in sc.FINGERPRINTS], "ai_bots": sc.AI_BOTS,
                  "details": [[label, keys] for label, keys in sc.DETAILS],
                  "payments": [[name, words] for name, words in sc.PAYMENTS],
                  "marketing": [name for name, _ in sc.MARKETING], "columns": sc.COLUMNS},
        "sites": [check(site) for site in cases["sites"]],
        "summaries": [sc.summary(case["rows"]) for case in cases["summaries"]],
    }


def browser_results(cases_path):
    if not shutil.which("node"):
        return None
    done = subprocess.run(["node", str(HERE / "run.js"), str(cases_path)], capture_output=True, text=True)
    if done.returncode:
        sys.exit("The browser version failed to run:\n" + done.stderr)
    return json.loads(done.stdout)


def compare(cases, py, js):
    """Return a list of problems (empty if everything passed) and how many things were checked."""
    problems, checked = [], 0

    def same(what, got, want):
        nonlocal checked
        checked += 1
        if got != want:
            problems.append(f"{what}\n      got:      {got!r}\n      expected: {want!r}")

    versions = [("Python", py)] + ([("Browser", js)] if js else [])
    for i, site in enumerate(cases["sites"]):
        for name, results in versions:
            for column, want in site["expect"].items():
                same(f'{name}, site "{site["name"]}", {column}', results["sites"][i].get(column, ""), want)
        if js:
            for column in sc.COLUMNS:
                same(f'Python and browser differ, site "{site["name"]}", {column} (got = browser, expected = Python)',
                     js["sites"][i].get(column, ""), py["sites"][i].get(column, ""))
    for i, case in enumerate(cases["summaries"]):
        for name, results in versions:
            same(f'{name}, summary "{case["name"]}"', results["summaries"][i][1:], case["expect"])
        if js:
            same(f'Python and browser differ, summary "{case["name"]}", date line', js["summaries"][i][0], py["summaries"][i][0])
    if js:
        for name, want in py["lists"].items():
            same(f"Python and browser differ, list of {name} (got = browser, expected = Python)", js["lists"][name], want)
    return problems, checked


if __name__ == "__main__":
    cases_path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "cases.json"
    cases = json.loads(cases_path.read_text())
    py, js = python_results(cases), browser_results(cases_path)
    problems, checked = compare(cases, py, js)
    for p in problems:
        print("FAIL  " + p)
    if js is None:
        print("Node.js is not installed, so the browser version was NOT checked.")
    print(f"{checked - len(problems)} of {checked} checks passed"
          f" ({len(cases['sites'])} sites, {len(cases['summaries'])} summaries).")
    sys.exit(1 if problems else 0)
