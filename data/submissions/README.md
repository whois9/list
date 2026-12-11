# data/submissions/

One metadata file per manually contributed suffix. CI (`scripts/pr-gate.py`)
requires it for every PR that adds or modifies a `"manual"` entry in
[`../rdap-suffixes.json`](../rdap-suffixes.json).

Filename must be `<suffix>.json` and match the `suffix` field:

```json
{
  "suffix": "example.cn",
  "registry_url": "https://www.example-registry.cn/",
  "contact_email": "ops@example-registry.cn",
  "rdap_url": "https://rdap.example-registry.cn/v1/"
}
```

| Field | Requirement |
|---|---|
| `suffix` | the exact suffix key in `../rdap-suffixes.json` |
| `registry_url` | the registry's official website (HTTPS, reachable) |
| `contact_email` | operator contact; domain must have MX (or A) records |
| `rdap_url` | identical to the entry's `rdap[0]`; must pass the RFC 9082/9083 + CORS compliance checks |

See [../../CONTRIBUTING.md](../../CONTRIBUTING.md) for the full submission flow,
including the DNS TXT ownership challenge.
