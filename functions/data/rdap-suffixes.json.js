// /data/rdap-suffixes.json — always in sync with the repo's main branch.
//
// The static data/rdap-suffixes.json bundled with a deployment is only as
// fresh as the last `wrangler pages deploy`. This function fetches the
// latest committed copy from GitHub instead, so every PR merge and the
// scheduled IANA bootstrap sync propagate to the live site automatically —
// no redeploy needed. If GitHub is unreachable, it falls back to the
// static copy via context.next().

const GITHUB_RAW =
  "https://raw.githubusercontent.com/whois9/list/main/data/rdap-suffixes.json";
const CACHE_TTL = 120; // seconds of edge caching for the upstream fetch

export async function onRequest(context) {
  try {
    const upstream = await fetch(GITHUB_RAW, {
      headers: { "User-Agent": "whois9-site-sync/1.0" },
      cf: { cacheTtl: CACHE_TTL, cacheEverything: true },
    });
    if (!upstream.ok) throw new Error(`github raw answered ${upstream.status}`);
    const body = await upstream.arrayBuffer();
    return new Response(body, {
      status: 200,
      headers: {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": `public, max-age=${CACHE_TTL}`,
        "Access-Control-Allow-Origin": "*",
        "X-Whois9-Source": "github/main",
        "X-Whois9-Data-Version": upstream.headers.get("etag") || "",
      },
    });
  } catch (e) {
    // Serve the static copy bundled with this deployment.
    return context.next();
  }
}
