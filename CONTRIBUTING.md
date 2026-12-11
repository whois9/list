# Contributing to Whois9

Thank you for helping make domain holders publicly discoverable. This project lives on a single registry file: **`data/rdap-suffixes.json`**.

## Who should contribute

- **Registry operators** whose suffix is **not** in the IANA RDAP bootstrap (ccTLDs, second-level public suffixes like `com.cn`, IDN ccTLDs): publish the RDAP endpoint you operate.
- **Anyone**: fix stale endpoints (with evidence) or report problems via issues.

## How the list is built

The registry contains only two kinds of entries:

| source | Owner | How it changes |
|---|---|---|
| `"iana"` | The sync script | Auto-refreshed from the [IANA RDAP bootstrap](https://data.iana.org/rdap/dns.json) (RFC 9224). **Do not hand-edit** — your change will be overwritten. |
| `"manual"` | You | Only changed by pull request, **after DNS ownership verification**. The sync never touches it. |

The Public Suffix List is **not** synced by default. Any suffix outside the IANA bootstrap — ccTLDs, multi-label suffixes, IDN ccTLDs — is added exclusively through an ownership-verified pull request by its operator.

## Submitting your RDAP endpoint (registry operators)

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
- `rdap`: array of base URLs (first one is used). Trailing slash and any version path included. An empty array is not accepted.
- `type`: `gTLD` (single-label, 3+ chars), `ccTLD` (single-label, 2 chars), `ccSLD` (multi-label, e.g. `com.cn`).
- `source`: always `"manual"` in PRs.
- `note` (optional): verification date, operator contact.
- `override` (optional): if the IANA bootstrap later covers your suffix but its URL is wrong, set `"override": true` to keep your entry authoritative.

### 2. Verify your endpoint locally

```bash
curl -sH "Accept: application/rdap+json" \
  "https://rdap.yourregistry.example/v1/domain/example.yourtld" | python3 -m json.tool
python3 scripts/validate.py
```

### 3. Open a pull request

Use the PR template. The PR number is needed for the next step.

### 4. Publish the DNS ownership challenge 🔐

**Every suffix change requires proof that you control the suffix's DNS zone.** For each suffix touched, publish a TXT record in the suffix's authoritative zone:

```dns
_whois9-challenge.<suffix>   TXT   "whois9-verify=<PR number>"
```

Example — suffix `example.cn`, PR #42:

```dns
_whois9-challenge.example.cn   TXT   "whois9-verify=42"
```

Then re-run the **verify ownership** CI check (push any commit to the branch or click "Re-run jobs"). CI resolves the TXT record directly; the PR cannot merge until it passes. You may remove the record after merge.

### 5. Merge

A maintainer reviews the evidence, re-runs the same RDAP query, and merges.

## Validation

```bash
python3 scripts/validate.py                                  # schema checks (same as CI)
python3 scripts/pr-verify.py --pr 42 --suffix example.cn     # local test of the TXT challenge
```

## Code of conduct

Be precise and evidence-based. Registry data belongs to its operators; Whois9 only routes queries to it.
