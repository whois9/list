# Whois9 — Public Whois/RDAP Lookup for Public Suffixes

**Live service: [whois9.org](https://whois9.org/)** · [About the project](https://whois9.org/about) · [Submit your suffix](https://github.com/whois9/list/issues/new?template=suffix-submission.yml)

Whois9 is a free, open service that answers one question: **who holds this domain?**

Every registrable public suffix is held by a different — and mutually distrusting — party. For that delegation model to work, holders must be publicly discoverable. Whois9 surfaces the holder by querying each registry's **own RDAP service** (RFC 9082/9083) straight from the visitor's browser, covering **all IANA bootstrap TLDs plus community-contributed suffixes** (ccTLDs, second-level public suffixes like `com.cn`, IDN ccTLDs).

The [Public Suffix List](https://publicsuffix.org/) is **not** synced. Every suffix outside the IANA bootstrap is added exclusively through an ownership-verified submission by its operator.

---

## 🏛️ For registry operators — publish your suffix's RDAP endpoint

If you operate a registry, ccTLD, or any publicly registrable suffix (an eTLD) whose RDAP service is **not yet in the [IANA RDAP bootstrap](https://data.iana.org/rdap/dns.json)**, you can publish it here so every Whois9 user — and every tool integrating this dataset — can find it.

### What you need to provide

| Item | Meaning |
|---|---|
| **Suffix** | The public suffix you operate, e.g. `example.cn`, `xn--fiqs8s` |
| **RDAP base URL(s)** | Your RDAP service endpoint(s), e.g. `https://rdap.example-registry.cn/v1/` |
| **Registry website** | Your official website (proof of a real registry operation) |
| **Contact e-mail** | Operator contact, so integrators can reach you if the endpoint breaks |

Your RDAP service must be **RFC 9082/9083 compliant** (HTTPS, `/help`, `application/rdap+json`, §6 error bodies) and **CORS-enabled** — browsers query it directly. CI verifies all of this automatically and posts the results with RFC citations.

### Step by step (recommended path)

1. **Fill in the submission form** → [github.com/whois9/list/issues/new?template=suffix-submission.yml](https://github.com/whois9/list/issues/new?template=suffix-submission.yml)
2. A bot immediately **opens the pull request for you** — the JSON entry and submission metadata are already in place — and comments on your issue with the **PR number**.
3. **Prove you control the suffix's DNS zone** by publishing the TXT record the bot shows you:

   ```dns
   _whois9-challenge.<suffix>   TXT   "whois9-verify=<PR number>"
   ```

4. **Comment `/check` on your issue.** CI re-runs every check (metadata, TXT challenge, RDAP compliance, CORS) and reports back on the issue.
5. A maintainer reviews and merges. You can remove the TXT record afterwards.

Prefer doing it by hand? The full manual path (JSON entry + `data/submissions/<suffix>.json` + TXT) is documented in [CONTRIBUTING.md](CONTRIBUTING.md).

### If your suffix is already in the IANA bootstrap

Nothing to do — the entry is adopted automatically from the official IANA database and refreshed by a daily scheduled sync. No PR or verification is needed.

---

## 🔌 For integrators — use the dataset in your own tool

Any whois/lookup tool can integrate this registry to cover **every public suffix**, including the ones the IANA bootstrap doesn't publish. No API key, no rate-limit account — just one JSON file.

### The data

- **Latest published dataset (CORS-enabled, always current):**
  `https://whois9.org/data/rdap-suffixes.json`
  Served live from this repo's `main` branch through an edge-cached Pages Function (`functions/data/rdap-suffixes.json.js`) — every PR merge and scheduled IANA sync propagates to the site automatically, typically within a few minutes, with no redeploy.
- **Raw file in this repo:** [`data/rdap-suffixes.json`](data/rdap-suffixes.json) (`raw.githubusercontent.com/whois9/list/main/data/rdap-suffixes.json`)

Format (single JSON object):

```json
{
  "suffixes": {
    "com":        { "rdap": ["https://rdap.verisign.com/com/v1/"], "type": "gTLD",  "source": "iana"   },
    "com.cn":     { "rdap": ["https://cnnic.example/v1/"],         "type": "ccSLD", "source": "manual" },
    "xn--fiqs8s": { "rdap": ["https://cnnic.example/v1/"],         "type": "ccTLD", "source": "manual",
                   "unicode": "中国" }
  },
  "community": {
    "com.cn":     { "rdap": ["https://cnnic.example/v1/"], "type": "ccSLD", "source": "manual" },
    "xn--fiqs8s": { "rdap": ["https://cnnic.example/v1/"], "type": "ccTLD", "source": "manual",
                   "unicode": "中国" }
  }
}
```

| Field | Meaning |
|---|---|
| `rdap` | Array of RDAP base URLs — **use the first one**; each ends with `/` |
| `type` | `gTLD` (single label), `ccTLD` (2-char label), `ccSLD` (multi-label suffix) |
| `source` | `iana` = adopted verbatim from the official IANA bootstrap (RFC 9224), refreshed daily · `manual` = submitted by the registry operator through an ownership-verified PR |
| `unicode` | Unicode display form for IDN suffixes (key is always punycode) |

**Two ways to consume it:**

- **Everything in one table** — use `suffixes`, the complete merged registry.
- **Community additions only** — use the top-level `community` section: the operator-contributed entries alone, byte-identical to their `suffixes` copies. Merge it into your own dataset and take the rest directly from the [official IANA bootstrap](https://data.iana.org/rdap/dns.json) — you get the same coverage as Whois9 without re-mirroring IANA through us. CI guarantees `community` always mirrors the manual subset of `suffixes`.

### Lookup algorithm (same as the Whois9 client)

1. **Normalize** the input: strip whitespace, lowercase.
2. **IDN → punycode** (RFC 3492), e.g. `阿里巴巴.中国` → `xn--fiqs8s...xn--fiqs8s` labels.
3. **Longest-suffix match**: try the longest suffix first, then successively shorter parent suffixes (`x.org.cn` → `org.cn` → `cn`). This handles delegated second-level suffixes.
4. `GET {rdap[0]}domain/{domain}` with header `Accept: application/rdap+json` — the response is standard [RFC 9083](https://www.rfc-editor.org/rfc/rfc9083) JSON (`status`, `events`, `nameservers`, `entities`, …).
5. `404` means "not registered" — expect an RFC 9083 §6 JSON error body (`errorCode`), though some registries deviate; handle non-JSON 404 bodies gracefully.
6. Cache the dataset locally and refresh it periodically (the IANA part changes at most a few times a year; the file carries an `updated` timestamp).

Reference client implementation: [`assets/js/rdap.js`](assets/js/rdap.js) in this repo.

### CORS-blocked registries

Some registry RDAP servers (e.g. DENIC) don't send `Access-Control-Allow-Origin`, so browsers can't read their responses directly. Whois9 runs a minimal proxy for exactly this case:

```
GET https://whois9.org/api/rdap?q=<domain>
```

- Returns the registry's RFC 9083 response **verbatim**, with `Access-Control-Allow-Origin` added.
- Response headers `X-Whois9-Suffix` and `X-Whois9-Endpoint` tell you which entry matched.
- **Not an open relay**: it only forwards to RDAP endpoints present in the public list, so you can safely point your own client at it as a fallback.

### Attribution

The dataset is MIT/CC0 — use it freely. A link back to [whois9.org](https://whois9.org/) is appreciated.

---

## How the registry list is built

- `"source": "iana"` — auto-synced from the [IANA RDAP bootstrap](https://data.iana.org/rdap/dns.json) (RFC 9224) by `scripts/sync-iana.py` (a scheduled job opens an automated PR when IANA changes). Adopted from the official database — no PR verification needed, hand-edits are rejected by CI.
- `"source": "manual"` — contributed via pull request by the suffix's registry operator, **never overwritten** by the sync. Every change requires the DNS TXT ownership challenge before CI allows the merge.

## How it works

1. A visitor types a domain. The client converts IDN names to punycode (RFC 3492) and matches the **longest suffix** against `data/rdap-suffixes.json`.
2. The browser calls the matching registry's RDAP endpoint directly over HTTPS (base URL resolved from the live RFC 9224 bootstrap when available).
3. If the registry doesn't send CORS headers, the request transparently falls back to `/api/rdap` — a minimal Cloudflare Pages Function that only forwards to endpoints from the public list (never an open relay).
4. Results are rendered from the RFC 9083 JSON: statuses, events, nameservers, entities, abuse contacts — plus the raw response for auditing.

## Running it

Static site + one serverless function. Deploy to Cloudflare Pages (or any Pages platform; the function is only needed for the CORS fallback):

```bash
# local dev with functions
npx wrangler pages dev .

# static-only preview (proxy fallback disabled)
python3 -m http.server 8080
```

## Regenerating the registry list

```bash
python3 scripts/sync-iana.py --refresh   # re-download the IANA bootstrap, merge, write
python3 scripts/sync-iana.py             # merge using the cached bootstrap
python3 scripts/validate.py              # same schema checks CI runs
```

The script preserves every `"source": "manual"` entry. IANA wins over manual entries unless the manual entry sets `"override": true`.

## API

- `GET /data/rdap-suffixes.json` — the full list (CORS enabled).
- `GET /api/rdap?q=example.com` — RDAP proxy for CORS-blocked registries. Returns the registry's RFC 9083 response verbatim, with `X-Whois9-Suffix` and `X-Whois9-Endpoint` headers. Only forwards to endpoints present in the public list.

## License & scope

Code and the list are CC0 / MIT — registry data belongs to its operators. Whois9 is not affiliated with IANA, ICANN or the Public Suffix List project. The service queries public RDAP data; it adds no scraping, no accounts, no tracking.
