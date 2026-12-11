<!--
  Whois9 PR template — registry list changes only need the first section.
-->

## What does this PR change?

<!-- Tick all that apply -->
- [ ] Add an RDAP endpoint for a suffix (`source: "none"` → `"manual"`)
- [ ] Add a new suffix entry (suffix not yet in the list)
- [ ] Fix a stale/broken RDAP endpoint
- [ ] Set `"override": true` on my manual entry
- [ ] Sync-script output (automated IANA refresh)
- [ ] Other (describe below)

## Suffix / entries touched

<!-- List each suffix, e.g. `example`, `example.cn` -->

## Evidence

<!-- Paste the RDAP query you ran and the HTTP result, e.g.

  curl -sH "Accept: application/rdap+json" \
    "https://rdap.example-registry.example/v1/domain/example.tld" -w "\nHTTP %{http_code}\n"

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
- [ ] `source` is `"manual"` (never `"iana"` — that file section is auto-synced)
- [ ] `python3 scripts/validate.py` passes locally
