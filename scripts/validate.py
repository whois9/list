#!/usr/bin/env python3
"""
CI validation for data/rdap-suffixes.json.

Checks (see data/SCHEMA.md):
  1. valid JSON / UTF-8
  2. suffix keys: lowercase punycode, sorted, well-formed
  3. rdap URLs: absolute http(s), trailing slash
  4. type/source enum values
  5. stats block matches contents
  6. "iana" entries still match the current IANA bootstrap (skip with --skip-iana
     when running offline)

Exit code 0 = clean, 1 = problems found.
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join(ROOT, "data", "rdap-suffixes.json")
IANA_CACHE = os.path.join(ROOT, "scripts", ".iana-cache.json")

KEY_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*$")
URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)
TYPES = {"gTLD", "ccTLD", "ccSLD"}
SOURCES = {"iana", "manual"}

problems = []


def problem(msg):
    problems.append(msg)


def main():
    skip_iana = "--skip-iana" in sys.argv

    try:
        with open(REGISTRY, encoding="utf-8") as f:
            reg = json.load(f)
    except Exception as e:
        print(f"FATAL: cannot parse {REGISTRY}: {e}")
        return 1

    suffixes = reg.get("suffixes")
    if not isinstance(suffixes, dict):
        problem("top-level 'suffixes' missing or not an object")
        suffixes = {}

    keys = list(suffixes.keys())
    if keys != sorted(keys):
        problem("suffix keys are not sorted alphabetically")

    counts = {"iana": 0, "manual": 0, "none": 0, "with_rdap": 0}
    for key, entry in suffixes.items():
        where = f"[{key}]"
        if not KEY_RE.match(key):
            problem(f"{where} key is not a well-formed lowercase punycode suffix")
        if key != key.lower():
            problem(f"{where} key contains uppercase characters")

        if not isinstance(entry, dict):
            problem(f"{where} entry is not an object")
            continue

        rdap = entry.get("rdap")
        if not isinstance(rdap, list):
            problem(f"{where} 'rdap' must be an array")
        else:
            for u in rdap:
                if not isinstance(u, str) or not URL_RE.match(u):
                    problem(f"{where} bad rdap URL: {u!r}")
                elif not u.endswith("/"):
                    problem(f"{where} rdap URL must end with '/': {u}")
            if rdap:
                counts["with_rdap"] += 1

        if entry.get("type") not in TYPES:
            problem(f"{where} 'type' must be one of {sorted(TYPES)}, got {entry.get('type')!r}")

        src = entry.get("source")
        if src not in SOURCES:
            problem(f"{where} 'source' must be one of {sorted(SOURCES)}, got {src!r}")
        else:
            counts[src] += 1
            # "iana" entries always carry the bootstrap endpoints. "manual"
            # entries normally have one (proven working at PR time), but a
            # registry service can disappear later — an empty `rdap` array is
            # then accepted and lookups answer 404/no_rdap honestly.
            if not rdap and src == "iana":
                problem(f"{where} source={src!r} entry has no RDAP endpoint")

    st = reg.get("stats", {})
    expected = {
        "total": len(suffixes),
        "with_rdap": counts["with_rdap"],
        "without_rdap": len(suffixes) - counts["with_rdap"],
        "iana": counts["iana"],
        "manual": counts["manual"],
    }
    for k, v in expected.items():
        if st.get(k) != v:
            problem(f"stats.{k} says {st.get(k)!r}, actual {v!r}")

    # `community` is the derived view of operator-contributed (manual)
    # entries only — it must mirror the manual subset of `suffixes` exactly
    # so third parties can merge it in isolation.
    community = reg.get("community")
    if not isinstance(community, dict):
        problem("top-level 'community' missing or not an object")
    else:
        manual_view = {k: suffixes[k] for k in suffixes
                       if isinstance(suffixes[k], dict) and suffixes[k].get("source") == "manual"}
        if list(community.keys()) != sorted(community.keys()):
            problem("community keys are not sorted alphabetically")
        if community != manual_view:
            problem("'community' does not match the manual subset of 'suffixes' — "
                    "it is a generated view, never hand-edit it "
                    "(run scripts/sync-iana.py --refresh to regenerate)")

    # cross-check auto-synced entries against the IANA bootstrap snapshot
    if not skip_iana and os.path.exists(IANA_CACHE):
        with open(IANA_CACHE, encoding="utf-8") as f:
            boot = json.load(f)
        iana = {t.lower(): urls for tlds, urls in boot["services"] for t in tlds}
        for key, entry in suffixes.items():
            if entry.get("source") != "iana":
                continue
            if key not in iana:
                problem(f"[{key}] marked iana but absent from bootstrap (run scripts/sync-iana.py)")
            elif entry.get("rdap") != iana[key]:
                problem(f"[{key}] iana entry drifted from bootstrap (run scripts/sync-iana.py)")
        for key in iana:
            if key not in suffixes:
                problem(f"[{key}] in bootstrap but missing from registry (run scripts/sync-iana.py)")

    if problems:
        print(f"✗ {len(problems)} problem(s):")
        for p in problems:
            print("  -", p)
        return 1
    total = len(suffixes)
    print(f"✓ registry OK — {total} suffixes, {counts['with_rdap']} with RDAP, "
          f"{counts['iana']} iana, {counts['manual']} manual, "
          f"{len(suffixes) - counts['with_rdap']} awaiting RDAP")
    return 0


if __name__ == "__main__":
    sys.exit(main())
