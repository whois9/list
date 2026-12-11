# Whois9 — Public Whois/RDAP Lookup for Public Suffixes

**Live service: [whois9.dev](https://whois9.dev/)** · [About the project](https://whois9.dev/about.html)

Whois9 is a free, open service that answers one question: **who holds this domain?**

Every registrable public suffix is held by a different — and mutually distrusting — party. For that delegation model to work, holders must be publicly discoverable. Whois9 surfaces the holder by querying each registry's **own RDAP service** (RFC 9082/9083) straight from the visitor's browser, covering **all IANA bootstrap TLDs plus community-contributed suffixes** (ccTLDs, second-level public suffixes, IDN ccTLDs).

## How the registry list is built

**The database is a single JSON file**: [`data/rdap-suffixes.json`](data/rdap-suffixes.json), held in this repository. It contains exactly two kinds of entries:

- `"source": "iana"` — auto-synced from the [IANA RDAP bootstrap](https://data.iana.org/rdap/dns.json) (RFC 9224) by `scripts/sync-iana.py` (a scheduled job opens an automated PR when IANA changes).
- `"source": "manual"` — contributed via pull request by the suffix's registry operator, **never overwritten** by the sync.

The [Public Suffix List](https://publicsuffix.org/) is **not** synced. Every suffix outside the IANA bootstrap is added exclusively through an ownership-verified PR: the operator must publish a DNS TXT record proving control of the suffix's zone before CI allows the merge (see [CONTRIBUTING.md](CONTRIBUTING.md)).

```dns
_whois9-challenge.<suffix>   TXT   "whois9-verify=<PR number>"
```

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

## Contributing your suffix

Operate a registry or a public suffix outside the IANA bootstrap? The easiest path is the [suffix submission form](https://github.com/whois9/list/issues/new?template=suffix-submission.yml) — fill it in and a bot opens the PR for you, with the JSON entry and metadata already in place. Prefer doing it by hand? One JSON entry plus one TXT record is all it takes — see [CONTRIBUTING.md](CONTRIBUTING.md). CI validates every change to the list and enforces the DNS ownership challenge.

## API

- `GET /data/rdap-suffixes.json` — the full list (CORS enabled).
- `GET /api/rdap?q=example.com` — RDAP proxy for CORS-blocked registries. Returns the registry's RFC 9083 response verbatim, with `X-Whois9-Suffix` and `X-Whois9-Endpoint` headers. Only forwards to endpoints present in the public list.

## License & scope

Code and the list are CC0 / MIT — registry data belongs to its operators. Whois9 is not affiliated with IANA, ICANN or the Public Suffix List project. The service queries public RDAP data; it adds no scraping, no accounts, no tracking.
