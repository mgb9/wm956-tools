/**
 * WM956 site checker: tiny fetch proxy for the browser version.
 *
 * Browsers are not allowed to read other websites' HTML directly (the "same-origin" rule),
 * so the page on GitHub Pages asks this Worker to fetch the page and hand it back.
 *
 * It only does GET requests, only for http(s) URLs, only for public hosts, only from the
 * module's own site, and it caps the response at 2 MB. No cookies are sent either way.
 *
 * Deploy (one-off, about five minutes, free):
 *   1. Sign up at https://dash.cloudflare.com (free plan).
 *   2. Workers & Pages > Create > Create Worker > name it wm956-proxy > Deploy.
 *   3. Click "Edit code", delete the sample, paste this whole file, click Deploy.
 *   4. Copy the Worker URL (https://wm956-proxy.<your-subdomain>.workers.dev).
 *   5. In index.html, set PROXY to that URL and commit. Done.
 */

const ALLOWED_ORIGINS = [
  "https://mgb9.github.io",      // the module's GitHub Pages site
  "http://localhost:8000",       // for testing index.html locally
];
const MAX_BYTES = 2 * 1024 * 1024;
const TIMEOUT_MS = 12000;
const UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127 Safari/537.36 WM956-site-checker";

function cors(origin) {
  const ok = ALLOWED_ORIGINS.includes(origin) ? origin : ALLOWED_ORIGINS[0];
  return {
    "Access-Control-Allow-Origin": ok,
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Expose-Headers": "X-Final-URL, X-Upstream-Status, X-Proxy-Error",
    "Vary": "Origin",
  };
}

function isPrivateHost(host) {
  if (host === "localhost" || host.endsWith(".local") || host.endsWith(".internal")) return true;
  const m = host.match(/^(\d+)\.(\d+)\.(\d+)\.(\d+)$/);
  if (!m) return host.includes(":"); // refuse raw IPv6 literals
  const [a, b] = [Number(m[1]), Number(m[2])];
  return a === 10 || a === 127 || a === 0 || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168);
}

// The proxy's own errors carry X-Proxy-Error, so the page can tell them apart from the site's HTTP status.
function proxyError(message, status, headers) {
  return new Response(message, { status, headers: { ...headers, "X-Proxy-Error": "1" } });
}

export default {
  async fetch(request) {
    const origin = request.headers.get("Origin") || "";
    const headers = cors(origin);

    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers });
    if (request.method !== "GET") return proxyError("GET only", 405, headers);
    if (!ALLOWED_ORIGINS.includes(origin)) return proxyError("This proxy only serves the WM956 site checker page.", 403, headers);

    const target = new URL(request.url).searchParams.get("url");
    if (!target) return proxyError("Missing ?url=", 400, headers);

    let t;
    try { t = new URL(target); } catch { return proxyError("bad URL", 400, headers); }
    if (!/^https?:$/.test(t.protocol)) return proxyError("only http(s) URLs", 400, headers);
    if (isPrivateHost(t.hostname)) return proxyError("public websites only", 400, headers);

    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
    try {
      const r = await fetch(t.toString(), {
        method: "GET",
        redirect: "follow",
        signal: ctrl.signal,
        headers: { "User-Agent": UA, "Accept": "text/html,*/*;q=0.8", "Accept-Language": "en-GB,en;q=0.9" },
        cf: { cacheTtl: 300, cacheEverything: true },
      });
      const buf = await r.arrayBuffer();
      const body = buf.byteLength > MAX_BYTES ? buf.slice(0, MAX_BYTES) : buf;
      return new Response(body, {
        status: r.status,
        headers: { ...headers, "Content-Type": "text/plain; charset=utf-8", "X-Final-URL": r.url, "X-Upstream-Status": String(r.status) },
      });
    } catch (e) {
      return proxyError(e && e.name === "AbortError" ? "timed out" : "could not connect", 502, headers);
    } finally {
      clearTimeout(timer);
    }
  },
};
