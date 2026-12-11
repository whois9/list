/**
 * Integration test for Whois9 client modules (run with node >= 18):
 *   node scripts/test-client.mjs
 *
 * 1. punycode.js vs Python's IDNA codec (fixed vectors)
 * 2. rdap.js: normalizeInput / findSuffix / queryDomain against live RDAP
 *
 * A static server must serve the project root on 127.0.0.1:8899.
 */

import assert from "node:assert/strict";
import { encodeLabel, toAsciiDomain } from "../assets/js/punycode.js";
import { normalizeInput, findSuffix, loadRegistry, queryDomain,
  loadBootstrap, bootstrapBaseURLs } from "../assets/js/rdap.js";

const BASE = "http://127.0.0.1:8899";
const realFetch = globalThis.fetch;
globalThis.fetch = (input, init) => {
  if (typeof input === "string" && input.startsWith("/")) input = BASE + input;
  return realFetch(input, init);
};

/* ---------- 1. punycode ---------- */

const vectors = [
  ["中国", "fiqs8s"],
  ["香港", "j6w193g"],
  ["bücher", "bcher-kva"],
  ["ålesund", "lesund-hua"],
  ["日本", "wgv71a"],
  ["abc", "abc"],
  ["минск", "h1aeefu"],
  ["موقع", "4gbrim"],
];

for (const [input, expected] of vectors) {
  const got = encodeLabel(input);
  assert.equal(got, expected, `encodeLabel(${input}) = ${got}, want ${expected}`);
}
console.log("✓ punycode encodeLabel vectors pass");

assert.equal(toAsciiDomain("阿里巴巴.中国"), "xn--tsta8290bfzd.xn--fiqs8s");
assert.equal(toAsciiDomain("Example.COM"), "example.com");
console.log("✓ toAsciiDomain pass");

/* ---------- 2. rdap client ---------- */

await loadRegistry();

// normalization
assert.equal(normalizeInput("HTTPS://www.Example.com/path?q=1"), "www.example.com");
assert.equal(normalizeInput("www.example.com."), "www.example.com");
assert.equal(normalizeInput("阿里巴巴.中国"), "xn--tsta8290bfzd.xn--fiqs8s");
console.log("✓ normalizeInput pass");

// suffix matching
assert.equal(findSuffix("example.com")?.suffix, "com");
// .org.cn is no longer pre-listed (PSL is not synced) — falls back to the
// manually submitted .cn registry
assert.equal(findSuffix("a.b.example.org.cn")?.suffix, "cn");
assert.equal(findSuffix("example.xn--fiqs8s")?.suffix, undefined); // 中国 not yet contributed
assert.equal(findSuffix("nonexistent.invalid-suffix-xyz")?.suffix, undefined);
assert.equal(findSuffix("example.de")?.entry.source, "manual");
console.log("✓ findSuffix pass");

// live query paths.
// This static-server environment has no /api/rdap function: when a direct
// browser-style fetch transiently fails, the client falls back to the proxy
// and gets kind "server" (proxy-side error). Retry up to twice in that case
// — the assertions below are about registry semantics, not network flake.
async function queryLive(name) {
  let r = await queryDomain(name);
  for (let i = 0; r.kind === "server" && i < 2; i++) r = await queryDomain(name);
  return r;
}

const t1 = await queryLive("denic.de");
console.log(`  live: denic.de → ${t1.ok ? "ok" : t1.kind} via ${t1.mode} (${t1.ms} ms)`);
assert.equal(t1.ok, true, "denic.de should return a valid RDAP object");
assert.ok(t1.data.ldhName || t1.data.handle, "RDAP object has identity");

const t2 = await queryLive("this-domain-does-not-exist-0918273645.de");
console.log(`  live: unregistered .de → ${t2.ok ? "ok" : t2.kind}`);
assert.equal(t2.ok, false);
assert.equal(t2.kind, "notfound");

const t3 = await queryDomain("example.no-such-suffix-xyz");
assert.equal(t3.kind, "nosuffix");

// RFC 9224: the live IANA bootstrap service resolves TLDs; the bundled
// list is the offline fallback.
const boot = await loadBootstrap();
assert.ok(boot && Array.isArray(boot.services), "IANA bootstrap reachable");
const devURLs = bootstrapBaseURLs(boot, "dev");
assert.ok(devURLs && devURLs[0].startsWith("https://"), "bootstrap maps .dev to an HTTPS base URL");
assert.equal(bootstrapBaseURLs(boot, "no-such-tld-xyz"), null);

// RFC 9224 scope note: the IANA DNS bootstrap file only contains gTLDs —
// IDN ccTLD 中国 is not in the IANA bootstrap and hasn't been contributed
// via a verified PR yet — the query must end as `nosuffix` with the
// contribute-via-PR guidance.
const t4 = await queryDomain("example.xn--fiqs8s");
console.log(`  live: 中国 suffix → ${t4.kind}`);
assert.equal(t4.kind, "nosuffix");
assert.match(t4.message, /pull request/);

// Best-fit endpoint resolution: the IANA bootstrap is queried for the
// EXACT matched suffix — never a truncated parent label. Regression:
// suffix.split(".").pop() used to turn fs.kg into kg and let the .kg
// ccTLD registry (rdap.cctld.kg, listed in bootstrap) override the
// community suffix's own endpoint.
const fsEntry = findSuffix("example.fs.kg")?.entry;
assert.ok(fsEntry && fsEntry.rdap?.length, "fs.kg is a community entry with RDAP");
assert.equal(bootstrapBaseURLs(boot, "fs.kg"), null,
  "IANA bootstrap does not list the multi-label suffix fs.kg itself");
const t5 = await queryDomain("example.fs.kg");
console.log(`  live: example.fs.kg → ${t5.ok ? "ok" : t5.kind} via ${t5.endpoint}`);
assert.equal(new URL(t5.endpoint).host, new URL(fsEntry.rdap[0]).host,
  "fs.kg query must use the suffix's own RDAP host, not the .kg registry");
// exact-match wins in the other direction too: bootstrap knows `dev`,
// so a .dev query resolves through bootstrap even if an entry exists.
assert.ok(bootstrapBaseURLs(boot, "dev")?.length, "bootstrap lists .dev");

console.log("✓ queryDomain live paths pass");
console.log("\nALL CLIENT TESTS PASSED");
