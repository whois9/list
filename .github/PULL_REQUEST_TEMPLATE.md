<!--
  Whois9 PR template.
  Only registry-list changes (data/rdap-suffixes.json) require the full
  template. Code/docs PRs may delete everything below the first heading.

  Easiest way to submit a suffix: the issue form
  https://github.com/whois9/list/issues/new?template=suffix-submission.yml
  — it opens the PR for you with the JSON entry and metadata already in place.
-->

## What does this PR change?

<!-- Tick all that apply -->
- [ ] Add a suffix + RDAP endpoint (suffix **not** in the IANA bootstrap, e.g. a ccTLD or second-level public suffix)
- [ ] Fix a stale/broken RDAP endpoint for a suffix I operate
- [ ] Set `"override": true` on my manual entry
- [ ] Automated IANA bootstrap sync (`scripts/sync-iana.py` output)
- [ ] Code / docs change (delete the sections below)

> **Note:** entries with `"source": "iana"` are adopted automatically from the
> official IANA database (RFC 9224). Automated sync PRs skip the ownership
> verification below — CI only checks that iana data matches the official
> bootstrap. The metadata + TXT verification sections apply to **manual**
> suffix changes only.
>
> The top-level `community` section (and `stats`) of
> `data/rdap-suffixes.json` is a **generated view** of the manual entries —
> never hand-edit it. After changing `suffixes`, regenerate with
> `python3 scripts/sync-iana.py --refresh`. CI fails if `community` does not
> mirror the manual subset exactly.

## Suffix / entries touched

<!-- List each suffix, e.g. `example.cn`, `xn--fiqs8s` -->

## 📋 Submission metadata (MANDATORY for manual suffix changes)

> For **each** suffix touched, add a metadata file **`data/submissions/<suffix>.json`**
> declaring who operates it. This proves the suffix is a real, registrable public
> suffix and tells us whom to contact if the endpoint breaks.

```json
{
  "suffix": "example.cn",
  "registry_url": "https://www.example-registry.cn/",
  "contact_email": "ops@example-registry.cn",
  "rdap_url": "https://rdap.example-registry.cn/v1/"
}
```

| Field | Meaning |
|---|---|
| `suffix` | the exact suffix key added to `data/rdap-suffixes.json` (must match the filename) |
| `registry_url` | the registry's official website (proof of a real registry operation) |
| `contact_email` | operator contact; its domain must be able to receive mail (MX) |
| `rdap_url` | the RDAP base URL — must be identical to the entry's `rdap[0]` |

- [ ] `data/submissions/<suffix>.json` added for every touched suffix

## 🔐 Ownership verification (MANDATORY for manual suffix changes)

> Every suffix change must prove you control the suffix's DNS zone. CI will fail
> until the TXT record below is published. The record can be removed after merge.

```dns
_whois9-challenge.<suffix>   TXT   "whois9-verify=<this PR's number>"
```

Steps:

1. Open this PR (you get the PR number)
2. Publish the TXT record(s) in the authoritative zone of the suffix
3. Re-run the **pr-gate** check (or push any commit to this branch)
4. The check turns green once every touched suffix resolves correctly

- [ ] TXT record(s) published

## 🧪 RDAP service compliance (checked automatically)

The CI gate queries your RDAP server and will fail — with a PR comment citing the
relevant RFC — unless it satisfies **all** of:

- HTTPS only (RFC 9082 §5)
- `GET /help` returns 200 with an `rdapConformance` member (RFC 9082 / RFC 9083 §7)
- Responses use the `application/rdap+json` media type (RFC 9083)
- A domain query returns a valid RFC 9083 object, or a JSON error body with `errorCode` (RFC 9083 §6)
- **CORS enabled** — responses carry `Access-Control-Allow-Origin` (W3C Fetch Standard; ICANN RDAP Profile)

## Evidence

<!-- Paste the RDAP query you ran and the HTTP result, e.g.

  curl -sH "Accept: application/rdap+json" \
    "https://rdap.example-registry.cn/v1/domain/example.cn" -w "\nHTTP %{http_code}\n"

  For stale-endpoint fixes: show the old URL failing and the new one working.
-->

```text
(paste command output here)
```

## Checklist

- [ ] Keys are lowercase, sorted alphabetically, punycode for IDN suffixes
- [ ] `rdap` URLs are absolute `https`, end with `/`, include any version path
- [ ] `type` is `gTLD` / `ccTLD` / `ccSLD`
- [ ] `source` is `"manual"` (never `"iana"` — that section is auto-synced)
- [ ] `community` / `stats` regenerated via `python3 scripts/sync-iana.py --refresh` (not hand-edited)
- [ ] I confirm I operate this suffix (or am authorized by its operator)
- [ ] `python3 scripts/validate.py` passes locally
