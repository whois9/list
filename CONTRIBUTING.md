# Contributing to Whois9

Thank you for helping make domain holders publicly discoverable. This project lives on a single registry file: **`data/rdap-suffixes.json`**.

## Who should contribute

- **Registry operators** (gTLD, ccTLD, ccSLD): publish the RDAP endpoint you operate for your suffix.
- **Public-suffix operators** (PSL entries of any section): same, if you publish RDAP data for individual registrations under your suffix.
- **Anyone**: fix stale endpoints (with evidence) or report problems via issues.

## The one-file model

Each entry in `"suffixes"` has a `source` field that defines ownership:

| source | Owner | How it changes |
|---|---|---|
| `"iana"` | The sync script | Auto-refreshed from the [IANA RDAP bootstrap](https://data.iana.org/rdap/dns.json). **Do not hand-edit** — your change will be overwritten. |
| `"manual"` | You | Only changed by pull request. The sync never touches it. |
| `"none"` | — | Suffix is on the PSL but no RDAP endpoint is known. Replace via PR. |

If the IANA bootstrap later covers your suffix but its URL is wrong, add `"override": true` to your `manual` entry to keep it authoritative.

## Submitting your RDAP endpoint (registry operators)

1. **Fork** the repo, open `data/rdap-suffixes.json`.
2. **Add or replace** the entry for your suffix:

   ```json
   "yourtld": {
     "rdap": ["https://rdap.yourregistry.example/v1/"],
     "type": "ccTLD",
     "source": "manual",
     "note": "verified 2026-12-11, ops@example-registry.example"
   }
   ```

   Field rules:
   - `suffix` key: lowercase, punycode form for IDN TLDs, sorted alphabetically.
   - `rdap`: array of base URLs (first one is used). Trailing slash and any version path included.
   - `type`: `gTLD` (single-label, 3+ chars), `ccTLD` (single-label, 2 chars), `ccSLD` (multi-label, e.g. `com.cn`).
   - `source`: always `"manual"` in PRs.
   - `note` (optional): verification date, operator contact — helps maintainers.
   - `override` (optional): `true` as described above.

3. **Verify locally** that your endpoint answers an RFC 9083 domain query:

   ```bash
   curl -sH "Accept: application/rdap+json" \
     "https://rdap.yourregistry.example/v1/domain/example.yourtld" | python3 -m json.tool
   ```

4. **Open a pull request** using the template. CI checks JSON validity, key sorting, URL shape and IANA cross-references. A maintainer performs the same live query and merges.

## Submitting other fixes

- Broken/stale endpoint: PR replacing the `rdap` URL, with evidence in the PR description (the failing query you ran).
- Missing suffix: PR adding the entry. ICANN-section PSL suffixes are accepted directly; private-section suffixes need an issue first to agree on scope.
- Anything else: normal PR flow.

## Validation

```bash
python3 scripts/validate.py   # same checks CI runs
```

## Code of conduct

Be precise and evidence-based. Registry data belongs to its operators; Whois9 only routes queries to it.
