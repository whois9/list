#!/usr/bin/env python3
"""
Whois9 PR ownership verification.

Every pull request that adds or modifies a "manual" suffix entry in
data/rdap-suffixes.json must prove control over the suffix's DNS zone by
publishing a TXT record:

    _whois9-challenge.<suffix>  TXT  "whois9-verify=<PR-number>"

For example, for the suffix `example.cn` in PR #42:

    dig TXT _whois9-challenge.example.cn
    → "whois9-verify=42"

The record must exist before the check re-runs (push to the PR branch or
click "Re-run jobs" after publishing the TXT record).

This script is run by CI (.github/workflows/validate.yml). It:
  1. diffs data/rdap-suffixes.json between the PR base and head
  2. collects every manual suffix that was added or modified
  3. resolves _whois9-challenge.<suffix> TXT records for each
  4. fails unless every suffix carries "whois9-verify=<PR-number>"

Usage:
  python3 scripts/pr-verify.py --pr 42 --base <git-sha> --head <git-sha>
  python3 scripts/pr-verify.py --pr 42 --suffix example.cn   # local testing
"""

import argparse
import json
import re
import subprocess
import sys

REGISTRY_PATH = "data/rdap-suffixes.json"
CHALLENGE_LABEL = "_whois9-challenge"
VALUE_RE = re.compile(r"whois9-verify=(\d+)")


def git_show(rev: str) -> dict:
    out = subprocess.run(
        ["git", "show", f"{rev}:{REGISTRY_PATH}"],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def changed_manual_suffixes(base: str, head: str) -> list[str]:
    old = git_show(base)
    new = git_show(head)
    old_sfx = old.get("suffixes", {})
    new_sfx = new.get("suffixes", {})
    changed = []
    for key, entry in new_sfx.items():
        if entry.get("source") != "manual":
            continue
        if key not in old_sfx or old_sfx[key] != entry:
            changed.append(key)
    return sorted(changed)


def resolve_txt(name: str) -> list[str]:
    """Return all TXT record strings for `name`. Tries dnspython, then dig."""
    try:
        import dns.resolver  # type: ignore
        answers = dns.resolver.resolve(name, "TXT")
        return [b"".join(r.strings).decode("utf-8", "replace")
                for r in answers]
    except ImportError:
        pass
    except Exception:
        return []

    try:
        out = subprocess.run(
            ["dig", "+short", "TXT", name],
            capture_output=True, text=True, timeout=30,
        ).stdout
        return [line.strip().strip('"') for line in out.splitlines()
                if line.strip()]
    except FileNotFoundError:
        pass

    try:
        out = subprocess.run(
            ["nslookup", "-type=TXT", name],
            capture_output=True, text=True, timeout=30,
        ).stdout
        recs = []
        for line in out.splitlines():
            m = re.search(r'text = "(.*)"', line)
            if m:
                recs.append(m.group(1))
        return recs
    except FileNotFoundError:
        print("FATAL: no DNS resolver available (install dnspython or bind utils)")
        sys.exit(2)
    return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pr", type=int, required=True,
                    help="pull request number")
    ap.add_argument("--base", help="git sha of the PR base")
    ap.add_argument("--head", help="git sha of the PR head")
    ap.add_argument("--suffix", action="append", default=[],
                    help="verify a specific suffix (local testing; bypasses diff)")
    args = ap.parse_args()

    if args.suffix:
        suffixes = sorted(set(args.suffix))
    else:
        if not (args.base and args.head):
            ap.error("--base and --head are required without --suffix")
        suffixes = changed_manual_suffixes(args.base, args.head)

    if not suffixes:
        print("✓ no manual suffix changes in this PR — nothing to verify")
        return 0

    print(f"PR #{args.pr}: verifying ownership for {len(suffixes)} manual suffix(es)\n")
    failures = []
    for sfx in suffixes:
        name = f"{CHALLENGE_LABEL}.{sfx}"
        recs = resolve_txt(name)
        expected = f"whois9-verify={args.pr}"
        if any(VALUE_RE.fullmatch(r.strip()) and r.strip() == expected
               for r in recs):
            print(f"  ✓ {sfx:30s} {name} → {expected!r}")
        else:
            shown = recs if recs else "no TXT record"
            print(f"  ✗ {sfx:30s} {name} → {shown}")
            failures.append(
                f"{sfx}: publish TXT record\n"
                f"      {name}  TXT  \"{expected}\"\n"
                f"      then re-run this check."
            )

    if failures:
        print(f"\n✗ {len(failures)} suffix(es) failed ownership verification:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"\n✓ all {len(suffixes)} suffix(es) verified for PR #{args.pr}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
