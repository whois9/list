<!--
  Whois9 PR template.
  Only registry-list changes (data/rdap-suffixes.json) require the full
  template. Code/docs PRs may delete everything below the first heading.
-->

## What does this PR change?

<!-- Tick all that apply -->
- [ ] Add a suffix + RDAP endpoint (suffix **not** in the IANA bootstrap, e.g. a ccTLD or second-level public suffix)
- [ ] Fix a stale/broken RDAP endpoint for a suffix I operate
- [ ] Set `"override": true` on my manual entry
- [ ] Automated IANA bootstrap sync (`scripts/sync-iana.py` output)
- [ ] Code / docs change (delete the sections below)

## Suffix / entries touched

<!-- List each suffix, e.g. `example.cn`, `xn--fiqs8s` -->

## 🔐 Ownership verification (MANDATORY for suffix changes)

> Every manual suffix addition or modification **must** prove that you control
> the suffix's DNS zone. CI will fail until the TXT record below is published.
> The record can be removed after the PR is merged.

For **each** suffix touched, publish this DNS TXT record **before merging**:

```dns
_whois9-challenge.<suffix>   TXT   "whois9-verify=<this PR's number>"
```

Example for suffix `example.cn` opened as PR #42:

```dns
_whois9-challenge.example.cn   TXT   "whois9-verify=42"
```

Steps:

1. Open this PR (you get the PR number)
2. Publish the TXT record(s) in the authoritative zone of the suffix, with the
   PR number filled in
3. Re-run the **verify ownership** check (or push any commit to this branch)
4. The check turns green once every touched suffix resolves correctly

- [ ] TXT record(s) published (fill in: `_whois9-challenge.<suffix> → whois9-verify=<PR#>` for each suffix listed above)

## Evidence

<!-- Paste the RDAP query you ran and the HTTP result, e.g.

  curl -sH "Accept: application/rdap+json" \
    "https://rdap.example-registry.example/domain/example.tld" -w "\nHTTP %{http_code}\n"

  Expected: HTTP 200 and an RFC 9083 domain object.
  For stale-endpoint fixes: show the old URL failing and the new one working.
-->

```text
(paste command output here)
```

## Checklist

- [ ] Keys are lowercase, sorted alphabetically, punycode for IDN suffixes
- [ ] `rdap` URLs are absolute `http(s)`, end with `/`, include any version path
- [ ] `type` is `gTLD` / `ccTLD` / `ccSLD`
- [ ] `source` is `"manual"` (never `"iana"` — that section is auto-synced)
- [ ] I confirm I operate this suffix (or am authorized by its operator)
- [ ] `python3 scripts/validate.py` passes locally
