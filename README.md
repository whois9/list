# Whois9 — Public Whois/RDAP Query Service for All PSL Suffixes

Whois9 is a free, open service that answers one question: **who holds this domain?**

Every registrable public suffix on the [Public Suffix List](https://publicsuffix.org/) is held by a different — and mutually distrusting — party. For that delegation model to work, holders must be publicly discoverable. Whois9 surfaces the holder by querying each registry's **own RDAP service** (RFC 9082/9083) straight from the visitor's browser, covering **all IANA TLDs plus every ICANN-section PSL suffix**.

## How it works

1. A visitor types a domain. The client converts IDN names to punycode (RFC 3492) and matches the **longest suffix** against [`data/rdap-suffixes.json`](data/rdap-suffixes.json).
2. The browser calls the matching registry's RDAP endpoint directly over HTTPS.
3. If the registry doesn't send CORS headers, the request transparently falls back to `/api/rdap` — a minimal Cloudflare Pages Function that only forwards to endpoints from the public list (never an open relay).
4. Results are rendered from the RFC 9083 JSON: statuses, events, nameservers, entities, abuse contacts — plus the raw response for auditing.

**The database is a single JSON file**: `data/rdap-suffixes.json`, held in this repository.

- Entries with `"source": "iana"` are auto-synced from the [IANA RDAP bootstrap](https://data.iana.org/rdap/dns.json) by `scripts/sync-iana.py` (a scheduled job opens an automated PR when IANA changes).
- Entries with `"source": "manual"` were contributed via pull request and are **never overwritten** by the sync.
- Entries with `"source": "none"` are on the PSL but have no known RDAP endpoint — **PRs welcome**.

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
python3 scripts/sync-iana.py --refresh   # re-download IANA bootstrap + PSL, merge, write
python3 scripts/sync-iana.py             # merge using cached sources
```

The script preserves every `"source": "manual"` entry. IANA wins over manual entries unless the manual entry sets `"override": true`.

## Contributing your suffix

Operate a registry or a public suffix? One JSON entry is all it takes — see [CONTRIBUTING.md](CONTRIBUTING.md) and the in-site guide at `/contribute`. CI validates every change to the list.

## API

- `GET /data/rdap-suffixes.json` — the full list (CORS enabled).
- `GET /api/rdap?q=example.com` — RDAP proxy for CORS-blocked registries. Returns the registry's RFC 9083 response verbatim, with `X-Whois9-Suffix` and `X-Whois9-Endpoint` headers. Only forwards to endpoints present in the public list.

## License & scope

Code and the list are CC0 / MIT — registry data belongs to its operators. Whois9 is not affiliated with IANA or ICANN. The service queries public RDAP data; it adds no scraping, no accounts, no tracking.
