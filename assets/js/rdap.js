/**
 * Whois9 RDAP client.
 *
 * Lookup process (RFC-compliant):
 *   1. normalize the input (strip URL cruft, lowercase, IDN → punycode)
 *   2. longest-suffix match against data/rdap-suffixes.json
 *      (extends RFC 9224 to second-level suffixes; "iana" entries mirror it)
 *   3. resolve the RDAP base URL per RFC 9224: prefer the live IANA
 *      bootstrap service (https://data.iana.org/rdap/dns.json, cached),
 *      falling back to the bundled list when IANA is unreachable
 *   4. query the registry's RDAP endpoint straight from the browser with
 *      Accept: application/rdap+json (RFC 9082); 404 = no such object,
 *      429 = rate limited, error bodies parsed per RFC 9083
 *   5. if the browser can't read cross-origin (CORS), retry via /api/rdap
 *      — a minimal proxy that only talks to endpoints resolved as above
 */

let REGISTRY = null;

import { toAsciiDomain } from "./punycode.js";

export async function loadRegistry() {
  if (REGISTRY) return REGISTRY;
  const res = await fetch("/data/rdap-suffixes.json");
  if (!res.ok) throw new Error("registry list failed to load");
  REGISTRY = await res.json();
  return REGISTRY;
}

/* ---------------- RFC 9224 IANA RDAP bootstrap ---------------- */

const BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json";
// IANA serves its own Cache-Control; we re-fetch at most this often and
// cache client-side in between (the file changes roughly weekly).
const BOOTSTRAP_MAX_AGE_MS = 6 * 60 * 60 * 1000;
let BOOTSTRAP = null;

/**
 * RFC 9224 §3.1/§5: fetch the IANA RDAP bootstrap service, cache it
 * client-side, and treat IANA as authoritative for which registry holds a
 * TLD. Returns null when unreachable — callers then fall back to the
 * bundled list (which is auto-synced from the same source).
 */
export async function loadBootstrap() {
  if (BOOTSTRAP) return BOOTSTRAP;
  try {
    const cached = JSON.parse(localStorage.getItem("w9-rdap-bootstrap") || "null");
    if (cached && cached.b && Date.now() - cached.t < BOOTSTRAP_MAX_AGE_MS) {
      BOOTSTRAP = cached.b;
      return BOOTSTRAP;
    }
  } catch { /* no/corrupt localStorage (e.g. non-browser env) */ }
  try {
    const res = await fetch(BOOTSTRAP_URL, { headers: { Accept: "application/json" } });
    if (res.ok) {
      BOOTSTRAP = await res.json();
      try { localStorage.setItem("w9-rdap-bootstrap", JSON.stringify({ t: Date.now(), b: BOOTSTRAP })); } catch {}
    }
  } catch { /* network/CORS failure: fall back to the bundled list */ }
  return BOOTSTRAP;
}

/** RFC 9224: map a TLD to its RDAP base URLs. HTTPS-first ordering. */
export function bootstrapBaseURLs(bootstrap, tld) {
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

/** Split a raw user input into a clean ASCII domain name. Throws on garbage. */
export function normalizeInput(raw) {
  let name = (raw || "").trim();
  if (!name) throw new Error("Enter a domain name.");

  // strip scheme, userinfo, path, query, fragment, port
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(name)) {
    try {
      name = new URL(name).hostname;
    } catch {
      throw new Error("That doesn't look like a valid domain or URL.");
    }
  } else {
    name = name.split("/")[0].split("?")[0].split("#")[0];
    if (name.includes("@")) name = name.split("@").pop();
    if (name.includes(":")) name = name.split(":")[0];
  }
  name = name.replace(/\.+$/, "").toLowerCase();

  if (!name) throw new Error("Enter a domain name.");
  if (/\s/.test(name)) throw new Error("Domain names contain no spaces.");

  // IDN → punycode (RFC 3492)
  name = toAsciiDomain(name);

  if (!/^[a-z0-9._-]+$/.test(name)) {
    throw new Error("Unsupported characters. Internationalized names are converted automatically.");
  }
  return name;
}

/** Longest-suffix match. Returns { suffix, entry } or null. */
export function findSuffix(name) {
  if (!REGISTRY) return null;
  const labels = name.split(".");
  for (let i = 0; i < labels.length; i++) {
    const candidate = labels.slice(i).join(".");
    const entry = REGISTRY.suffixes[candidate];
    if (entry) return { suffix: candidate, entry };
  }
  return null;
}

/**
 * Pick the registry that should answer this query: walk from the longest
 * matched suffix down to shorter ones and use the first that has a known
 * RDAP endpoint. Many ccTLD registries (e.g. .cn) also answer for their
 * own second-level suffixes (.org.cn) that have no separate list entry yet.
 * Returns { suffix, entry, longest } or null.
 */
export function findQueryTarget(name) {
  if (!REGISTRY) return null;
  const labels = name.split(".");
  let longest = null;
  for (let i = 0; i < labels.length; i++) {
    const candidate = labels.slice(i).join(".");
    const entry = REGISTRY.suffixes[candidate];
    if (!entry) continue;
    if (!longest) longest = { suffix: candidate, entry };
    if (entry.rdap && entry.rdap.length) {
      return { suffix: candidate, entry, longest };
    }
  }
  // No matched suffix has an RDAP endpoint — return the longest match with
  // a consistent shape so callers can always read .longest.
  return longest ? { suffix: longest.suffix, entry: longest.entry, longest } : null;
}

const TIMEOUT_MS = 25000;

async function fetchWithTimeout(url, ms) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  try {
    return await fetch(url, {
      signal: ctrl.signal,
      headers: { Accept: "application/rdap+json, application/json" },
    });
  } finally {
    clearTimeout(timer);
  }
}

function rdapUrl(base, name) {
  return (base.endsWith("/") ? base : base + "/") + "domain/" + encodeURIComponent(name);
}

/**
 * Query a domain through its registry's RDAP service.
 * onProgress(msg) receives human-readable status updates.
 */
export async function queryDomain(name, onProgress = () => {}) {
  const target = findQueryTarget(name);
  if (!target) {
    return {
      ok: false,
      fatal: true,
      kind: "nosuffix",
      name,
      message:
        "The suffix ." + name.split(".").slice(1).join(".") +
        " is not in the Whois9 registry. If you operate it, add it via an ownership-verified pull request (see CONTRIBUTING.md).",
    };
  }
  const { suffix, entry, longest } = target;
  // e.g. "example.org.cn": longest match .org.cn has no RDAP entry yet, but
  // the .cn registry answers for it — record the fallback for the UI.
  const fallback = suffix !== longest.suffix
    ? { from: longest.suffix, to: suffix }
    : null;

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
    return {
      ok: false,
      fatal: true,
      kind: "nordap",
      name,
      suffix: longest.suffix,
      entry,
      message:
        "No RDAP service is known for ." + longest.suffix +
        " — it is not in the IANA bootstrap registry (RFC 9224) and the registry hasn't submitted one via pull request yet.",
    };
  }
  const endpoint = bases[0];

  const started = performance.now();

  // 1) direct browser → registry RDAP (RFC 9082, Accept: application/rdap+json)
  const url = rdapUrl(endpoint, name);
  onProgress(`Calling ${new URL(url).host} directly from your browser…`);
  try {
    const res = await fetchWithTimeout(url, TIMEOUT_MS);
    const ms = Math.round(performance.now() - started);
    return await buildResult(res, {
      name, suffix, entry, fallback, mode: "direct", endpoint: url, ms,
    });
  } catch (directErr) {
    // 2) fallback: same-origin proxy (CORS or network issue on the client side)
    onProgress(`Registry doesn't allow cross-origin reads — retrying via the Whois9 proxy…`);
    try {
      const res = await fetchWithTimeout(`/api/rdap?q=${encodeURIComponent(name)}`, TIMEOUT_MS);
      const ms = Math.round(performance.now() - started);
      return await buildResult(res, {
        name, suffix, entry, fallback, mode: "proxy", endpoint: url, ms,
      });
    } catch (proxyErr) {
      return {
        ok: false, kind: "network", name, suffix, entry, fallback,
        endpoint: url,
        message: "Could not reach the RDAP service (" +
          (proxyErr.name === "AbortError" ? "timed out" : "network error") +
          "). The registry may be offline.",
      };
    }
  }
}

async function buildResult(res, ctx) {
  const text = await res.text();
  let data = null;
  try { data = JSON.parse(text); } catch { /* non-JSON error page */ }

  // Our proxy always answers with JSON (registry payloads and RFC 9083-style
  // errors alike). A non-JSON response therefore comes from the proxy layer
  // itself — a missing function, a CDN error page, an HTML login wall — and
  // is an infrastructure failure that must NEVER be presented as a registry
  // answer (in particular, never as "not found / likely available").
  if (!data && ctx.mode === "proxy") {
    return {
      ok: false, kind: "server", status: res.status, ...ctx,
      message:
        `The Whois9 proxy returned an invalid response (HTTP ${res.status}, not RDAP JSON). ` +
        `This is a proxy-side error, not a registry answer.`,
    };
  }

  if (res.ok && data) {
    return { ok: true, status: res.status, data, ...ctx };
  }
  // RFC 9083 §6: error responses carry { errorCode, title, description[] }.
  const rfcMessage = () =>
    (data?.description?.length && data.description.join(" ")) ||
    data?.title ||
    null;
  if (res.status === 404) {
    return {
      ok: false, kind: "notfound", status: 404, ...ctx,
      message: rfcMessage() ||
        "The registry returned 404: no matching object. The name may be unregistered, or this registry only answers for names it holds.",
    };
  }
  if (res.status === 429) {
    return {
      ok: false, kind: "rate", status: 429, ...ctx,
      message: rfcMessage() ||
        "The registry is rate-limiting requests. Wait a moment and try again.",
    };
  }
  return {
    ok: false, kind: "server", status: res.status, ...ctx,
    message: rfcMessage() ||
      `The registry answered with HTTP ${res.status}.`,
    data,
  };
}

/* --------------------------------------------------------------------------
   RFC 9083 presentation helpers
   -------------------------------------------------------------------------- */

const STATUS_MAP = {
  "active": ["Active", "ok"],
  "client delete prohibited": ["Client delete prohibited", "ok"],
  "client hold": ["Client hold — not resolving", "bad"],
  "client renew prohibited": ["Client renew prohibited", "ok"],
  "client transfer prohibited": ["Client transfer prohibited", "ok"],
  "client update prohibited": ["Client update prohibited", "ok"],
  "server delete prohibited": ["Server delete prohibited", "ok"],
  "server hold": ["Server hold — not resolving", "bad"],
  "server renew prohibited": ["Server renew prohibited", "ok"],
  "server transfer prohibited": ["Server transfer prohibited", "ok"],
  "server update prohibited": ["Server update prohibited", "ok"],
  "pending create": ["Pending create", ""],
  "pending delete": ["Pending delete", "bad"],
  "pending renew": ["Pending renew", ""],
  "pending restore": ["Pending restore", ""],
  "pending transfer": ["Pending transfer", ""],
  "pending update": ["Pending update", ""],
  "redemption period": ["Redemption period", "bad"],
  "renew period": ["Renew period", ""],
  "add period": ["Add period", ""],
  "auto renew period": ["Auto renew period", ""],
  "inactive": ["Inactive", ""],
  "ok": ["OK", "ok"],
};

export function describeStatus(code) {
  const hit = STATUS_MAP[String(code).toLowerCase()];
  return hit ? { label: hit[0], cls: hit[1] } : { label: String(code), cls: "" };
}

export const EVENT_LABELS = {
  "registration": "Registered",
  "expiration": "Expires",
  "registrar expiration": "Expires (registrar)",
  "last changed": "Last changed",
  "last update of RDAP database": "RDAP DB updated",
  "transfer": "Transferred",
  "create": "Created",
};

export const ROLE_LABELS = {
  "registrant": "Registrant",
  "administrative": "Admin contact",
  "technical": "Tech contact",
  "billing": "Billing",
  "registrar": "Registrar",
  "abuse": "Abuse contact",
  "sponsor": "Sponsor",
  "reseller": "Reseller",
};

/** Flatten vCard into a display string (best effort, privacy-safe). */
export function vcardName(entity) {
  const v = entity?.vcardArray?.[1];
  if (!Array.isArray(v)) return null;
  let out = null, email = null;
  for (const field of v) {
    if (field[0] === "fn" && typeof field[3] === "string") out = field[3];
    if (field[0] === "email" && typeof field[3] === "string" && !email) email = field[3];
  }
  return out || email || null;
}

export function entityEmails(entity) {
  const v = entity?.vcardArray?.[1];
  if (!Array.isArray(v)) return [];
  return v.filter(f => f[0] === "email" && typeof f[3] === "string").map(f => f[3]);
}
