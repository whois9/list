/**
 * Whois9 RDAP proxy — Cloudflare Pages Function.
 *
 * Route: GET /api/rdap?q=<ascii-domain>
 *
 * Purpose: some registry RDAP services don't send CORS headers, so a browser
 * cannot read their responses directly. The client first tries a direct
 * browser→registry request; when that fails it falls back to this function.
 *
 * Lookup follows the same RFC process as the client: longest-suffix match
 * against the public list, then RDAP base URL resolution per RFC 9224 —
 * the live IANA bootstrap service is authoritative when reachable, the
 * bundled list is the fallback. The proxy is NOT an open relay: it only
 * ever forwards to an RDAP endpoint resolved through that process.
 */

const JSON_HEADERS = {
  "Content-Type": "application/json; charset=utf-8",
  "Access-Control-Allow-Origin": "*",
  "Cache-Control": "no-store",
};

const BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json";

function json(body, status = 200) {
  return new Response(JSON.stringify(body, null, 2), { status, headers: JSON_HEADERS });
}

function err(status, code, message) {
  return json({ errorCode: status, error: code, message }, status);
}

/**
 * Pick the registry that should answer this query, mirroring the client's
 * findQueryTarget(): walk from the longest matched suffix down to shorter
 * ones and use the first with a known RDAP endpoint (e.g. a .org.cn name is
 * answered by the .cn registry when .org.cn has no separate entry yet).
 */
function findQueryTarget(suffixes, name) {
  const labels = name.split(".");
  let longest = null;
  for (let i = 0; i < labels.length; i++) {
    const candidate = labels.slice(i).join(".");
    const entry = suffixes[candidate];
    if (!entry) continue;
    if (!longest) longest = { suffix: candidate, entry };
    if (entry.rdap && entry.rdap.length) {
      return { suffix: candidate, entry, longest };
    }
  }
  return longest;
}

async function loadRegistry(origin) {
  // Edge-cached fetch of our own public list keeps the proxy in sync with PRs.
  const res = await fetch(`${origin}/data/rdap-suffixes.json`, {
    cf: { cacheEverything: true, cacheTtl: 3600 },
  });
  if (!res.ok) throw new Error("registry list unavailable");
  return res.json();
}

/** RFC 9224: the live IANA bootstrap service, edge-cached by Cloudflare. */
async function loadBootstrap() {
  try {
    const res = await fetch(BOOTSTRAP_URL, {
      cf: { cacheEverything: true, cacheTtl: 3600 },
      headers: { Accept: "application/json" },
    });
    if (res.ok) return await res.json();
  } catch { /* unreachable: fall back to the bundled list */ }
  return null;
}

/** RFC 9224: map a TLD to its RDAP base URLs. HTTPS-first ordering. */
function bootstrapBaseURLs(bootstrap, tld) {
  if (!bootstrap || !Array.isArray(bootstrap.services)) return null;
  for (const [tlds, urls] of bootstrap.services) {
    if (Array.isArray(tlds) && tlds.includes(tld)) {
      return urls
        .filter(u => u.startsWith("https://"))
        .concat(urls.filter(u => !u.startsWith("https://")));
    }
  }
  return null;
}

export async function onRequestGet({ request }) {
  const url = new URL(request.url);
  const q = url.searchParams.get("q") || "";

  if (!q) return err(400, "missing_query", "Add ?q=<domain>.");
  if (q.length > 253) return err(400, "too_long", "Domain names are at most 253 characters.");
  if (!/^[a-z0-9.-]+$/.test(q)) {
    return err(400, "bad_name", "Only lowercase ASCII domain names are accepted. The client converts IDN names to punycode before calling the proxy.");
  }

  let registry;
  try {
    registry = await loadRegistry(url.origin);
  } catch {
    return err(503, "registry_unavailable", "The suffix registry list could not be loaded.");
  }

  const target = findQueryTarget(registry.suffixes, q);
  if (!target) {
    return err(404, "unknown_suffix",
      `The suffix of "${q}" is not in the Whois9 registry. If you operate it, add it via an ownership-verified pull request (see CONTRIBUTING.md).`);
  }
  const { suffix, entry } = target;

  // Best-fit endpoint resolution: ask the IANA bootstrap service for the
  // exact matched suffix (exact string match, per RFC 9224 §3.1). When the
  // bootstrap knows the suffix (it covers TLDs today), its endpoints are
  // authoritative and win; anything the bootstrap doesn't list — including
  // every independent multi-label community suffix (e.g. fs.kg) — falls
  // back to the endpoints submitted for that suffix. The suffix itself is
  // never reduced to a shorter label, so a community suffix can never be
  // silently redirected to its parent TLD's registry.
  const bootURLs = bootstrapBaseURLs(await loadBootstrap(), suffix);
  const bases = bootURLs || (entry.rdap || []);
  if (!bases.length) {
    return err(404, "no_rdap",
      `No RDAP service is known for .${suffix} — it is not in the IANA bootstrap registry (RFC 9224) and no endpoint was submitted yet. PRs welcome.`);
  }
  const base = bases[0];
  const upstream = (base.endsWith("/") ? base : base + "/") + "domain/" + encodeURIComponent(q);

  let upstreamRes;
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 15000);
    upstreamRes = await fetch(upstream, {
      signal: ctrl.signal,
      headers: {
        Accept: "application/rdap+json, application/json",
        "User-Agent": "Whois9/1.0 (+https://github.com/whois9/whois9) RDAP proxy",
      },
    });
    clearTimeout(timer);
  } catch (e) {
    return err(504, "upstream_unreachable",
      `The RDAP service ${new URL(upstream).host} could not be reached (${e.name === "AbortError" ? "timed out" : "network error"}).`);
  }

  const body = await upstreamRes.text();
  const contentType = upstreamRes.headers.get("content-type") || "";

  // An error answer that is not RDAP JSON is an infrastructure error page
  // (e.g. a dead registry host behind a CDN returning "error code: 1016", or
  // a rate-limiting page). Never pass those through raw — clients would
  // render an HTML/text error page as if it were RDAP data. Convert to a
  // clean JSON error, preserving the upstream status code.
  if (upstreamRes.status >= 400 && !contentType.includes("json")) {
    const reason = upstreamRes.status === 429
      ? "The RDAP service is rate-limiting requests right now — please retry in a moment."
      : "The service may be down or misconfigured.";
    return err(upstreamRes.status, "upstream_error",
      `The RDAP service ${new URL(upstream).host} returned an invalid response ` +
      `(HTTP ${upstreamRes.status}, not RDAP JSON). ${reason}`);
  }

  return new Response(body, {
    status: upstreamRes.status,
    headers: {
      "Content-Type": contentType || "application/rdap+json",
      "Access-Control-Allow-Origin": "*",
      "Cache-Control": "no-store",
      "X-Whois9-Suffix": suffix,
      "X-Whois9-Endpoint": upstream,
    },
  });
}

export async function onRequest({ request }) {
  if (request.method === "GET") return onRequestGet({ request });
  return err(405, "method_not_allowed", "Only GET is supported.");
}
