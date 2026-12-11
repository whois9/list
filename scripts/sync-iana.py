#!/usr/bin/env python3
"""
Whois9 data sync — regenerate data/rdap-suffixes.json (the single registry file).

The registry holds EVERY ICANN-section public suffix. Each entry carries a
"source" field that decides who owns it:

  "iana"   — auto-synced from the IANA RDAP bootstrap
             (https://data.iana.org/rdap/dns.json). Refreshed on every run;
             manual edits to these entries are overwritten.
  "manual" — contributed via pull request. NEVER touched by this script,
             unless the upstream IANA bootstrap later covers the same suffix
             and the entry has no "override": true flag (IANA is then
             treated as authoritative).
  "none"   — suffix is on the Public Suffix List but no RDAP endpoint is
             known yet. PRs welcome.

Usage:
  python3 scripts/sync-iana.py             # merge using cached sources
  python3 scripts/sync-iana.py --refresh   # re-download IANA + PSL first
"""

import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
REGISTRY = os.path.join(DATA_DIR, "rdap-suffixes.json")

IANA_URL = "https://data.iana.org/rdap/dns.json"
PSL_URL = "https://publicsuffix.org/list/public_suffix_list.dat"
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

    # --- IANA bootstrap -----------------------------------------------------
    boot = json.loads(load_source(".iana-cache.json", IANA_URL))
    iana = {}
    for tlds, urls in boot["services"]:
        for tld in tlds:
            iana[tld.lower()] = [u for u in urls]

    # --- existing registry --------------------------------------------------
    reg = load_registry()
    old = reg["suffixes"] if reg else {}

    # --- PSL ICANN section --------------------------------------------------
    psl_raw = load_source(".psl-cache.dat", PSL_URL).decode("utf-8")
    in_icann = False
    psl_suffixes = set()
    exceptions = set()
    for line in psl_raw.splitlines():
        line = line.strip()
        if line.startswith("// ===BEGIN ICANN DOMAINS==="):
            in_icann = True
            continue
        if line.startswith("// ===BEGIN PRIVATE DOMAINS==="):
            break
        if not in_icann or not line or line.startswith("//"):
            continue
        if line.startswith("!"):
            exceptions.add(line[1:].lower())
            continue
        psl_suffixes.add(line[2:].lower() if line.startswith("*.") else line.lower())
    psl_suffixes |= exceptions

    # --- merge --------------------------------------------------------------
    out = {}
    # 1. every PSL ICANN suffix gets a base entry (keys normalized to punycode)
    for s in psl_suffixes:
        key, uni = punycode_key(s)
        entry = {"rdap": [], "type": classify(key), "source": "none"}
        if uni != key:
            entry["unicode"] = uni
        out[key] = entry
    # 2. IANA bootstrap entries (authoritative for non-overridden manuals)
    for s, urls in iana.items():
        key, _ = punycode_key(s)
        prev = old.get(key, {})
        if prev.get("source") == "manual" and prev.get("override"):
            continue  # explicit manual override beats IANA
        entry = {"rdap": list(urls), "type": classify(key), "source": "iana"}
        uni = out.get(key, {}).get("unicode")
        if uni and uni != key:
            entry["unicode"] = uni
        out[key] = entry
    # 3. preserve manual entries (never clobbered by sync)
    manual_kept = 0
    for s, entry in old.items():
        if entry.get("source") == "manual" and s in out:
            out[s] = entry
            manual_kept += 1
        elif entry.get("source") == "manual":
            out[s] = entry  # manual entry for a suffix no longer in PSL: keep, flagged in review
            manual_kept += 1

    with_rdap = sum(1 for e in out.values() if e.get("rdap"))
    result = {
        "$schema": "./SCHEMA.md",
        "name": "Whois9 RDAP registry",
        "description": (
            "Single source of truth: RDAP endpoints for every ICANN-section public "
            "suffix plus all IANA TLDs. Entries with source \"iana\" are auto-synced "
            "from the IANA RDAP bootstrap by scripts/sync-iana.py; entries with "
            "source \"manual\" are contributed via pull request and are never "
            "overwritten by the sync. source \"none\" means no RDAP endpoint is "
            "known yet — PRs welcome."
        ),
        "sources": [IANA_URL, PSL_URL],
        "updated": now,
        "stats": {
            "total": len(out),
            "with_rdap": with_rdap,
            "without_rdap": len(out) - with_rdap,
            "iana": sum(1 for e in out.values() if e.get("source") == "iana"),
            "manual": manual_kept,
        },
        "suffixes": {k: out[k] for k in sorted(out)},
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(REGISTRY, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")

    st = result["stats"]
    print(f"rdap-suffixes.json : {st['total']} suffixes | rdap {st['with_rdap']} "
          f"| none {st['without_rdap']} | iana {st['iana']} | manual {st['manual']}")


if __name__ == "__main__":
    main()
