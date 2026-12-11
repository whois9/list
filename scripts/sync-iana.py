#!/usr/bin/env python3
"""
Whois9 data sync — regenerate data/rdap-suffixes.json (the single registry file).

The registry contains ONLY two kinds of entries:

  "iana"   — auto-synced from the IANA RDAP bootstrap
             (https://data.iana.org/rdap/dns.json, RFC 9224). Refreshed on
             every run; manual edits to these entries are overwritten unless
             the entry carries "override": true.
  "manual" — contributed via pull request by the registry operator of a
             suffix that is NOT in the IANA bootstrap (ccTLDs, second-level
             public suffixes, etc.). NEVER touched by this script.

The Public Suffix List is NOT synced by default: any suffix outside the
IANA bootstrap must be submitted by its operator through a pull request,
verified by a DNS TXT ownership challenge (see CONTRIBUTING.md and
.github/PULL_REQUEST_TEMPLATE.md).

Usage:
  python3 scripts/sync-iana.py             # merge using cached bootstrap
  python3 scripts/sync-iana.py --refresh   # re-download the bootstrap first
"""

import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
REGISTRY = os.path.join(DATA_DIR, "rdap-suffixes.json")

IANA_URL = "https://data.iana.org/rdap/dns.json"
UA = "Whois9-Sync/1.0"

REFRESH = "--refresh" in sys.argv


def fetch(url: str) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def load_source(cache_name: str, url: str) -> bytes:
    cache = os.path.join(ROOT, "scripts", cache_name)
    if REFRESH or not os.path.exists(cache):
        print(f"downloading {url} ...")
        raw = fetch(url)
        with open(cache, "wb") as f:
            f.write(raw)
    else:
        with open(cache, "rb") as f:
            raw = f.read()
    return raw


def load_registry() -> dict:
    if os.path.exists(REGISTRY):
        with open(REGISTRY, encoding="utf-8") as f:
            return json.load(f)
    return None


def classify(suffix: str) -> str:
    labels = suffix.split(".")
    if len(labels) == 1 and len(labels[0]) == 2:
        return "ccTLD"
    if len(labels) == 1:
        return "gTLD"
    return "ccSLD"


def punycode_key(suffix: str) -> tuple[str, str]:
    """Normalize a suffix to its punycode (ASCII) key.
    Returns (ascii_key, unicode_display) — unicode_display is the original
    form when it differs, else the ascii key."""
    if suffix.isascii():
        return suffix, suffix
    ascii_form = suffix.encode("idna").decode("ascii").lower()
    return ascii_form, suffix


def main() -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # --- IANA bootstrap (RFC 9224) ------------------------------------------
    boot = json.loads(load_source(".iana-cache.json", IANA_URL))
    iana = {}
    for tlds, urls in boot["services"]:
        for tld in tlds:
            iana[tld.lower()] = list(urls)

    # --- existing registry --------------------------------------------------
    reg = load_registry()
    old = reg["suffixes"] if reg else {}

    # --- merge --------------------------------------------------------------
    out = {}
    # 1. IANA bootstrap entries (authoritative unless manually overridden)
    for s, urls in iana.items():
        key, _ = punycode_key(s)
        prev = old.get(key, {})
        if prev.get("source") == "manual" and prev.get("override"):
            continue  # explicit manual override beats IANA
        entry = {"rdap": list(urls), "type": classify(key), "source": "iana"}
        if prev.get("unicode") and prev["unicode"] != key:
            entry["unicode"] = prev["unicode"]
        out[key] = entry
    # 2. preserve manual entries (never clobbered by sync)
    manual_kept = 0
    for s, entry in old.items():
        if entry.get("source") == "manual":
            out[s] = entry
            manual_kept += 1
        # "none" entries from the retired PSL-based format are dropped

    with_rdap = sum(1 for e in out.values() if e.get("rdap"))
    community = {k: out[k] for k in sorted(out) if out[k].get("source") == "manual"}
    result = {
        "$schema": "./SCHEMA.md",
        "name": "Whois9 RDAP registry",
        "description": (
            "Single source of truth: RDAP endpoints for the TLDs published in "
            "the IANA RDAP bootstrap (RFC 9224), auto-synced by "
            "scripts/sync-iana.py, plus suffixes contributed by their registry "
            "operators via verified pull requests (source \"manual\"). The "
            "Public Suffix List is NOT synced; every suffix outside the IANA "
            "bootstrap is added only through an ownership-verified PR. "
            "`suffixes` is the complete merged registry; `community` is the "
            "derived view of operator-contributed entries only — merge it "
            "without pulling in the IANA-synced part."
        ),
        "sources": [IANA_URL],
        "updated": now,
        "stats": {
            "total": len(out),
            "with_rdap": with_rdap,
            "without_rdap": len(out) - with_rdap,
            "iana": sum(1 for e in out.values() if e.get("source") == "iana"),
            "manual": manual_kept,
        },
        "suffixes": {k: out[k] for k in sorted(out)},
        "community": community,
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(REGISTRY, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")

    st = result["stats"]
    print(f"rdap-suffixes.json : {st['total']} suffixes | rdap {st['with_rdap']} "
          f"| iana {st['iana']} | manual {st['manual']}")


if __name__ == "__main__":
    main()
