# Contributing to Whois9

Thank you for helping make domain holders publicly discoverable. This project lives on a single registry file: **`data/rdap-suffixes.json`**.

## Who should contribute

- **Registry operators** whose suffix is **not** in the IANA RDAP bootstrap (ccTLDs, second-level public suffixes like `com.cn`, IDN ccTLDs): publish the RDAP endpoint you operate.
- **Anyone**: fix stale endpoints (with evidence) or report problems via issues.

## How the list is built

The registry contains only two kinds of entries:

| source | Owner | How it changes |
|---|---|---|
| `"iana"` | The sync script | Adopted **automatically from the official IANA database** ([IANA RDAP bootstrap](https://data.iana.org/rdap/dns.json), RFC 9224). No PR verification is needed for these entries — CI checks them against the official bootstrap and rejects any hand-edit or deletion. **Do not hand-edit** — your change will be rejected and later overwritten by the scheduled sync. |
| `"manual"` | You | Only changed by pull request, **after DNS ownership verification**. The sync never touches it. |

The Public Suffix List is **not** synced by default. Any suffix outside the IANA bootstrap — ccTLDs, multi-label suffixes, IDN ccTLDs — is added exclusively through an ownership-verified pull request by its operator.

## Submitting your RDAP endpoint (registry operators)

**Easiest path — the submission form.** Open the [suffix submission form](https://github.com/whois9/list/issues/new?template=suffix-submission.yml), fill in the suffix, RDAP URL(s), registry website and contact e-mail, and submit. A bot immediately:

1. opens a pull request with the correct JSON entry and `data/submissions/<suffix>.json` metadata,
2. comments on the issue with the **PR number** and the exact TXT record to publish,
3. runs every check (metadata, RDAP RFC 9082/9083 compliance, CORS) and posts the report with the relevant RFC citations.

Publish the TXT challenge (see step 5 below), then comment `/check` on the issue to re-run the gate.

<details>
<summary>Manual path (do it yourself)</summary>

### 1. Add your entry

Fork the repo, open `data/rdap-suffixes.json`, add or replace the entry for your suffix:

```json
"yourtld": {
  "rdap": ["https://rdap.yourregistry.example/v1/"],
  "type": "ccTLD",
  "source": "manual",
  "note": "verified 2026-12-11, ops@example-registry.example"
}
```

Field rules:

- Suffix key: lowercase, punycode form for IDN suffixes, sorted alphabetically.
- `rdap`: array of base URLs (first one is used). Trailing slash and any version path included. New submissions must include at least one working endpoint — an empty array only exists when a previously verified service has gone offline.
- `type`: `gTLD` (single-label, 3+ chars), `ccTLD` (single-label, 2 chars), `ccSLD` (multi-label, e.g. `com.cn`).
- `source`: always `"manual"` in PRs.
- `note` (optional): verification date, operator contact.
- `override` (optional): if the IANA bootstrap later covers your suffix but its URL is wrong, set `"override": true` to keep your entry authoritative.

After editing, **regenerate the derived top-level sections** — `community` (the merge-ready view of operator-contributed entries) and `stats` must mirror `suffixes` exactly, and CI rejects mismatches:

```bash
python3 scripts/sync-iana.py --refresh
```

Never hand-edit `community` or `stats` directly.

### 2. Add the submission metadata file

Create **`data/submissions/<suffix>.json`** declaring your operation. This proves the suffix is a real, registrable public suffix and tells maintainers whom to contact:

```json
{
  "suffix": "yourtld",
  "registry_url": "https://www.yourregistry.example/",
  "contact_email": "ops@yourregistry.example",
  "rdap_url": "https://rdap.yourregistry.example/v1/"
}
```

| Field | Requirement |
|---|---|
| `suffix` | exactly the suffix key added to `data/rdap-suffixes.json`; must match the filename |
| `registry_url` | the registry's official website, reachable over HTTPS |
| `contact_email` | operator contact; the domain must have MX (or A) records so it can receive mail |
| `rdap_url` | must be identical to the entry's `rdap[0]` |

### 3. Verify your endpoint locally

```bash
curl -sH "Accept: application/rdap+json" \
  "https://rdap.yourregistry.example/v1/domain/example.yourtld" | python3 -m json.tool
python3 scripts/validate.py
```

Your server must be RFC 9082/9083 compliant and **CORS-enabled** — CI checks this automatically:

- HTTPS only (RFC 9082 §5)
- `GET /help` → 200 with `rdapConformance` (RFC 9082 / RFC 9083 §7)
- `Content-Type: application/rdap+json` (RFC 9083)
- domain query → valid RFC 9083 object, or JSON error body with `errorCode` (RFC 9083 §6)
- `Access-Control-Allow-Origin` present on responses (W3C Fetch Standard; ICANN RDAP Profile)

### 4. Open a pull request

Use the PR template. The PR number is needed for the next step.

### 5. Publish the DNS ownership challenge 🔐

**Every suffix change requires proof that you control the suffix's DNS zone.** For each suffix touched, publish a TXT record in the suffix's authoritative zone:

```dns
_whois9-challenge.<suffix>   TXT   "whois9-verify=<PR number>"
```

Example — suffix `example.cn`, PR #42:

```dns
_whois9-challenge.example.cn   TXT   "whois9-verify=42"
```

Then re-run the **pr-gate** CI check (push any commit to the branch or click "Re-run jobs"). The gate runs every check and posts a review comment on the PR — each failure cites the relevant RFC. The PR cannot merge until everything passes. You may remove the record after merge.

### 6. Merge

A maintainer reviews the evidence, re-runs the same RDAP query, and merges.

</details>

## Validation

```bash
python3 scripts/validate.py                                  # schema checks (same as CI)
python3 scripts/pr-gate.py --pr 42 --suffix example.cn       # run the full gate locally
```

## Code of conduct

Be precise and evidence-based. Registry data belongs to its operators; Whois9 only routes queries to it.
