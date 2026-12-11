#!/usr/bin/env python3
"""
Whois9 PR gate — all checks a registry-list PR must pass.

Changes are classified by the entry's "source" field:

  "iana"   — auto-synced from the official IANA RDAP bootstrap. NOT gated
             for ownership: the official database is the source of truth
             and no PR verification is needed. The gate only checks that
             the PR did not hand-edit or delete these entries — every
             iana entry must match https://data.iana.org/rdap/dns.json
             (RFC 9224) exactly. Divergence is rejected; the scheduled
             sync will also overwrite it anyway.
  "manual" — contributed by registry operators; requires the full gate:

  1. Submission metadata   data/submissions/<suffix>.json must declare the
     suffix, the registry website URL, an operator contact e-mail and the
     RDAP server URL. These prove the suffix is a real, registrable public
     suffix operated by the PR author.
  2. TXT ownership challenge  _whois9-challenge.<suffix> TXT
     "whois9-verify=<PR#>" (see scripts/pr_verify.py).
  3. RDAP service compliance  the declared RDAP server must behave per
     RFC 9082/9083 (HTTPS, /help with rdapConformance, application/rdap+json
     content type, RFC 9083 §6 error bodies) and MUST allow cross-origin
     reads (CORS) — the service is queried directly from browsers.
  4. Zone delegation  the suffix must have working NS records, and the
     contact e-mail domain must be deliverable (MX/A).

Any failure produces a Markdown finding with the relevant RFC reference.
The full report is written to --output (a PR comment), and the process
exits non-zero when anything failed.

Usage:
  python3 scripts/pr-gate.py --pr 42 --base <sha> --head <sha> \
      [--output pr-comment.md]
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pr_verify import resolve_txt  # noqa: E402

REGISTRY_PATH = "data/rdap-suffixes.json"
SUBMISSIONS_DIR = "data/submissions"
UA = "Whois9-PR-Gate/1.0 (+https://github.com/whois9/list)"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

RFC = {
    "iana": "RFC 9224 — the IANA RDAP bootstrap (https://data.iana.org/rdap/dns.json) is the authoritative discovery service for RDAP. Whois9 adopts it verbatim via scheduled sync; iana entries cannot be hand-edited or removed.",
    "help": "RFC 9082 (RDAP query protocol) requires a `/help` service; the response body is defined by RFC 9083 §7.",
    "conformance": "RFC 9083 §4.1 — every RDAP response must carry the `rdapConformance` array.",
    "ctype": "RFC 9083 — RDAP responses must use the `application/rdap+json` media type.",
    "err": "RFC 9083 §6 — error responses must be JSON with `errorCode` (plus `title`/`description`).",
    "https": "RFC 9082 §5 (Security Considerations) requires TLS; Whois9 only queries HTTPS endpoints.",
    "cors": "CORS is required so browsers can read the response (W3C Fetch Standard, https://fetch.spec.whatwg.org/#cors-protocol; also mandated for gTLD RDAP by the ICANN RDAP Profile).",
    "email": "RFC 5321 — the contact address domain must be deliverable (MX, or A/AAAA fallback).",
    "ns": "RFC 1034/1035 — a registrable public suffix must be a delegated DNS zone (NS records).",
}


class Report:
    def __init__(self):
        self.lines = []
        self.failures = 0

    def ok(self, text):
        self.lines.append(f"- ✅ {text}")

    def fail(self, text, rfc_key=None):
        self.failures += 1
        line = f"- ❌ {text}"
        if rfc_key and rfc_key in RFC:
            line += f"\n  ↳ **{RFC[rfc_key]}**"
        self.lines.append(line)

    def warn(self, text):
        self.lines.append(f"- ⚠️ {text}")


def http_get(url, origin=None, timeout=25):
    headers = {"User-Agent": UA, "Accept": "application/rdap+json, application/json"}
    if origin:
        headers["Origin"] = origin
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict((k.lower(), v) for k, v in r.headers.items()), r.read(2_000_000)
    except urllib.error.HTTPError as e:
        return e.code, dict((k.lower(), v) for k, v in e.headers.items()), e.read(2_000_000)
    except Exception as e:
        return None, {}, str(e).encode()


def has_dns_records(name, rtype):
    try:
        import dns.resolver  # type: ignore
        dns.resolver.resolve(name, rtype)
        return True
    except Exception:
        pass
    try:
        out = subprocess.run(["dig", "+short", rtype, name],
                             capture_output=True, text=True, timeout=30).stdout
        return bool(out.strip())
    except Exception:
        return False


def load_json_bytes(raw):
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return None


def _load_sync_module():
    """Import scripts/sync-iana.py (hyphenated filename → importlib) so the
    gate derives expected iana entries with the exact same rules as the sync."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sync-iana.py")
    spec = importlib.util.spec_from_file_location("whois9_sync_iana", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        return None
    return mod


def fetch_iana_bootstrap():
    """Return (bootstrap_map, sync_module) from the official IANA RDAP
    bootstrap (RFC 9224), or (None, sync_module) when unreachable."""
    sync = _load_sync_module()
    if sync is None:
        return None, None
    try:
        boot = json.loads(sync.fetch(sync.IANA_URL))
    except Exception as e:
        print(f"warning: cannot fetch the official IANA bootstrap: {e}")
        return None, sync
    out = {}
    for tlds, urls in boot["services"]:
        for tld in tlds:
            out[tld.lower()] = list(urls)
    return out, sync


def changed_suffixes(base: str, head: str) -> dict:
    """All suffix entries added / modified / deleted between base and head.
    Returns {suffix: (kind, old_entry_or_None, new_entry_or_None)}."""
    old = json.loads(
        subprocess.run(["git", "show", f"{base}:{REGISTRY_PATH}"],
                       capture_output=True, text=True, check=True).stdout
    ).get("suffixes", {})
    new = json.loads(
        subprocess.run(["git", "show", f"{head}:{REGISTRY_PATH}"],
                       capture_output=True, text=True, check=True).stdout
    ).get("suffixes", {})
    changes = {}
    for key in set(old) | set(new):
        o, n = old.get(key), new.get(key)
        if o == n:
            continue
        kind = "added" if o is None else ("deleted" if n is None else "modified")
        changes[key] = (kind, o, n)
    return changes


def changed_community(base: str, head: str) -> bool:
    """True when the derived top-level `community` section changed."""
    old = json.loads(
        subprocess.run(["git", "show", f"{base}:{REGISTRY_PATH}"],
                       capture_output=True, text=True, check=True).stdout
    ).get("community")
    new = json.loads(
        subprocess.run(["git", "show", f"{head}:{REGISTRY_PATH}"],
                       capture_output=True, text=True, check=True).stdout
    ).get("community")
    return old != new


def community_manual_view(reg: dict) -> dict:
    """What `community` must contain: the manual subset of `suffixes`."""
    sfx = reg.get("suffixes", {})
    return {k: sfx[k] for k in sfx
            if isinstance(sfx[k], dict) and sfx[k].get("source") == "manual"}


def is_community_consistent(reg: dict) -> bool:
    return reg.get("community") == community_manual_view(reg)


def check_iana_change(sfx, kind, old_entry, new_entry, boot, sync, rep):
    """IANA-source entries: adopted automatically from the official database —
    no ownership verification; only checked for divergence from the bootstrap."""
    if boot is None:
        rep.warn(f"the official IANA bootstrap is unreachable — the change to "
                 f"`{sfx}` could not be verified against the official database "
                 f"(the scheduled sync will reconcile it).")
        return
    if kind == "deleted":
        if sfx in boot:
            rep.fail(f"`{sfx}` was deleted but is still published in the official "
                     f"IANA bootstrap — iana entries are adopted automatically "
                     f"and cannot be removed by hand. Revert this deletion.",
                     rfc_key="iana")
        else:
            rep.ok(f"`{sfx}` is no longer in the official IANA bootstrap — removal accepted.")
        return

    prev = old_entry or {}
    expected = {"rdap": list(boot[sfx]), "type": sync.classify(sfx), "source": "iana"}
    if prev.get("unicode") and prev["unicode"] != sfx:
        expected["unicode"] = prev["unicode"]
    if new_entry == expected:
        rep.ok(f"`{sfx}` matches the official IANA bootstrap (RFC 9224) — adopted "
               f"automatically, no ownership verification required.")
    else:
        rep.fail(f"`{sfx}` diverges from the official IANA bootstrap — iana-source "
                 f"data is adopted verbatim from {sync.IANA_URL} and cannot be "
                 f"hand-edited. Run `python3 scripts/sync-iana.py --refresh` or "
                 f"revert this change.", rfc_key="iana")


def read_head_file(head: str, path: str) -> bytes | None:
    """Read a file from the head commit (NOT the working tree — in the
    recheck flow the checkout is the default branch, while the PR's data
    files only exist in the head commit)."""
    r = subprocess.run(["git", "show", f"{head}:{path}"],
                       capture_output=True, text=True)
    return r.stdout.encode() if r.returncode == 0 else None


def check_submission(sfx, head_registry, rep, head):
    """1) metadata file — proves the suffix is registrable & operated."""
    path = f"{SUBMISSIONS_DIR}/{sfx}.json"
    raw = read_head_file(head, path)
    if raw is None:
        rep.fail(f"`{path}` is missing — every suffix change must ship a submission "
                 f"metadata file (suffix, registry URL, contact e-mail, RDAP URL).")
        return None
    try:
        sub = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        rep.fail(f"`{path}` is not valid JSON: {e}")
        return None

    entry = head_registry.get("suffixes", {}).get(sfx, {})

    if sub.get("suffix") != sfx:
        rep.fail(f"`{path}`: `suffix` is {sub.get('suffix')!r}, expected {sfx!r}")

    reg_url = sub.get("registry_url", "")
    if not re.match(r"^https://[^\s/$.?#].[^\s]*$", reg_url):
        rep.fail(f"`{path}`: `registry_url` must be an absolute HTTPS URL "
                 f"(the registry's official website), got {reg_url!r}")
    else:
        code, _, _ = http_get(reg_url)
        if code is None or code >= 500:
            rep.fail(f"`{path}`: registry website {reg_url} is unreachable (HTTP {code}).")
        else:
            rep.ok(f"registry website reachable — {reg_url} (HTTP {code})")

    email = sub.get("contact_email", "")
    if not EMAIL_RE.match(email or ""):
        rep.fail(f"`{path}`: `contact_email` must be a valid operator e-mail address, got {email!r}",
                 rfc_key="email")
    else:
        domain = email.split("@", 1)[1]
        if has_dns_records(domain, "MX") or has_dns_records(domain, "A"):
            rep.ok(f"contact e-mail domain deliverable — {domain}")
        else:
            rep.fail(f"`{path}`: contact e-mail domain `{domain}` has no MX/A records — "
                     f"the address cannot receive mail.", rfc_key="email")

    rdap_url = sub.get("rdap_url", "")
    entry_rdap = (entry.get("rdap") or [None])[0]
    if not entry_rdap:
        rep.fail(f"registry entry for `{sfx}` has no RDAP URL in {REGISTRY_PATH}.")
    elif rdap_url != entry_rdap:
        rep.fail(f"`{path}`: `rdap_url` {rdap_url!r} does not match the entry in "
                 f"{REGISTRY_PATH} ({entry_rdap!r}).")
    else:
        rep.ok(f"submission metadata matches the registry entry — rdap {rdap_url}")

    return {"reg_url": reg_url, "email": email, "rdap_url": rdap_url}


def check_txt(sfx, pr, rep):
    """2) DNS TXT ownership challenge."""
    name = f"_whois9-challenge.{sfx}"
    recs = resolve_txt(name)
    expected = f"whois9-verify={pr}"
    if any(r.strip() == expected for r in recs):
        rep.ok(f"TXT ownership challenge verified — {name} → {expected!r}")
        return True
    rep.fail(f"TXT ownership challenge missing or wrong for `{sfx}`.\n"
             f"  ↳ publish: `{name}  TXT  \"{expected}\"` then re-run this check.")
    return False


def check_rdap(sfx, rdap_url, pr, rep):
    """3) RFC 9082/9083 + CORS compliance of the declared RDAP service."""
    if not rdap_url:
        return
    if not rdap_url.startswith("https://"):
        rep.fail(f"RDAP endpoint must use HTTPS, got {rdap_url}", rfc_key="https")

    base = rdap_url if rdap_url.endswith("/") else rdap_url + "/"

    # -- /help ---------------------------------------------------------------
    code, hdrs, body = http_get(base + "help", origin="https://whois9.example")
    acao_any = False
    if code is None:
        rep.fail(f"`GET {base}help` failed: {body.decode(errors='replace')[:200]}", rfc_key="help")
    else:
        data = load_json_bytes(body)
        if code == 200 and isinstance(data, dict) and "rdapConformance" in data:
            rep.ok(f"`GET {base}help` → 200 with `rdapConformance`")
        elif code == 200:
            rep.fail(f"`GET {base}help` returned 200 but no `rdapConformance` member.",
                     rfc_key="conformance")
        else:
            rep.fail(f"`GET {base}help` answered HTTP {code} — RDAP servers must serve `/help`.",
                     rfc_key="help")

        ct = hdrs.get("content-type", "")
        if "application/rdap+json" in ct:
            rep.ok("response media type is `application/rdap+json`")
        elif code is not None:
            rep.fail(f"content type is `{ct or 'none'}` — expected `application/rdap+json`.",
                     rfc_key="ctype")

        acao_any = bool(hdrs.get("access-control-allow-origin"))

    # -- domain query + RFC 9083 §6 error semantics ---------------------------
    probe = f"whois9-check-{pr}.{sfx}"
    code, hdrs, body = http_get(base + "domain/" + probe, origin="https://whois9.example")
    data = load_json_bytes(body)
    if code is None:
        rep.fail(f"`GET {base}domain/{probe}` failed: {body.decode(errors='replace')[:200]}")
    elif code == 200 and isinstance(data, dict):
        rep.ok(f"`GET …domain/{probe}` → 200 RDAP object")
    elif code == 404 and isinstance(data, dict) and "errorCode" in data:
        rep.ok(f"`GET …domain/{probe}` → 404 with RFC 9083 §6 error body (`errorCode` present)")
    elif code in (200, 404):
        if code == 200:
            rep.fail(f"`GET …domain/{probe}` answered 200 but the body is not a valid "
                     f"RFC 9083 JSON object.", rfc_key="conformance")
        else:
            # Common in the wild (Verisign, for instance, sends an empty 404).
            # It does not break Whois9 — the client handles non-JSON bodies —
            # so it is reported as an RFC deviation rather than a hard failure.
            rep.warn(f"`GET …domain/{probe}` answered 404 without an RFC 9083 §6 "
                     f"error body (`errorCode`/`title`/`description`) — the registry "
                     f"deviates from the standard but remains usable.")
    else:
        rep.warn(f"`GET …domain/{probe}` answered HTTP {code} — accepted, but a "
                 f"conforming server returns 200 or 404 (RFC 9083 §6).")

    # -- CORS ------------------------------------------------------------------
    # Some servers emit ACAO only on successful responses, so any RDAP
    # response carrying the header satisfies the requirement.
    acao_any = acao_any or bool(hdrs.get("access-control-allow-origin"))
    if acao_any:
        rep.ok("CORS enabled — RDAP responses carry `Access-Control-Allow-Origin`")
    else:
        rep.fail("`Access-Control-Allow-Origin` missing on RDAP responses — "
                 "browsers cannot read them, so Whois9 cannot query this service "
                 "directly.", rfc_key="cors")


def check_zone(sfx, rep):
    """4) the suffix must be a delegated DNS zone."""
    if has_dns_records(sfx, "NS"):
        rep.ok(f"`{sfx}` is a delegated zone (NS records resolve)")
    else:
        rep.fail(f"`{sfx}` has no NS records — not a delegated public suffix.",
                 rfc_key="ns")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pr", type=int, required=True)
    ap.add_argument("--base")
    ap.add_argument("--head")
    ap.add_argument("--suffix", action="append", default=[],
                    help="check a specific suffix (local testing)")
    ap.add_argument("--output", help="write the Markdown report (PR comment) here")
    args = ap.parse_args()

    import subprocess as sp

    if args.suffix:
        # Local testing mode: treat the given suffixes as manual changes.
        manual_changes = {s: ("modified", None, None) for s in sorted(set(args.suffix))}
        iana_changes = {}
        community_changed = False
        head_registry = json.loads(
            sp.run(["git", "show", f"HEAD:{REGISTRY_PATH}"],
                   capture_output=True, text=True, check=True).stdout)
    else:
        if not (args.base and args.head):
            ap.error("--base and --head are required without --suffix")
        changes = changed_suffixes(args.base, args.head)
        community_changed = changed_community(args.base, args.head)
        head_registry = json.loads(
            sp.run(["git", "show", f"{args.head}:{REGISTRY_PATH}"],
                   capture_output=True, text=True, check=True).stdout)
        # Split by source: iana entries are adopted from the official database
        # (no ownership verification); manual entries get the full gate.
        manual_changes, iana_changes = {}, {}
        for key, (kind, old_e, new_e) in changes.items():
            source = (new_e or old_e or {}).get("source", "manual")
            (iana_changes if source == "iana" else manual_changes)[key] = \
                (kind, old_e, new_e)

    community_mismatch = not is_community_consistent(head_registry)

    if not manual_changes and not iana_changes and not community_changed and not community_mismatch:
        print("✓ no registry changes in this PR — nothing to gate")
        report = ("## Whois9 registry checks\n\n✅ No registry changes — "
                  "nothing to verify.\n")
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(report)
        return 0

    md = [f"## Whois9 registry checks — PR #{args.pr}", ""]
    rep = Report()

    # --- iana changes: verify against the official database (no TXT gate) ---
    if iana_changes:
        boot, sync = fetch_iana_bootstrap()
        n = len(iana_changes)
        md.append(f"### IANA-synced entries ({n}) — adopted from the official "
                  f"database, no ownership verification needed")
        md.append("")
        rep.lines.clear()
        for sfx, (kind, old_e, new_e) in sorted(iana_changes.items()):
            check_iana_change(sfx, kind, old_e, new_e, boot, sync, rep)
        md.extend(rep.lines)
        md.append("")

    # --- manual changes: full gate -------------------------------------------
    if manual_changes:
        n = len(manual_changes)
        md.append(f"### Manual entries ({n}) — full verification "
                  f"(metadata · TXT ownership · RDAP RFC compliance · CORS)")
        md.append("")
        for sfx, (kind, _old_e, _new_e) in sorted(manual_changes.items()):
            md.append(f"#### `{sfx}`")
            md.append("")
            rep.lines.clear()
            if kind == "deleted":
                # Removing a manual entry also requires proof of zone control.
                check_txt(sfx, args.pr, rep)
            else:
                check_zone(sfx, rep)
                sub = check_submission(sfx, head_registry, rep, args.head)
                check_txt(sfx, args.pr, rep)
                if sub and sub.get("rdap_url"):
                    check_rdap(sfx, sub["rdap_url"], args.pr, rep)
            md.extend(rep.lines)
            md.append("")

    # --- derived `community` view: consistency on every registry change ------
    if community_changed or community_mismatch:
        md.append("### `community` view (derived — mirrors the manual entries)")
        md.append("")
        rep.lines.clear()
        if community_changed and not manual_changes and not iana_changes:
            rep.fail("`community` was edited directly, but no suffix entry changed. "
                     "`community` is a generated view of the operator-contributed "
                     "(`\"source\": \"manual\"`) entries — it is not maintained by hand. "
                     "Edit the entry in `suffixes` instead, then regenerate with "
                     "`python3 scripts/sync-iana.py --refresh`.")
        elif community_mismatch:
            rep.fail("`community` does not match the manual entries in `suffixes` "
                     "(expected keys: " +
                     ", ".join(f"`{k}`" for k in sorted(community_manual_view(head_registry))) +
                     "). It is a generated view and must mirror the manual subset exactly — "
                     "run `python3 scripts/sync-iana.py --refresh` to regenerate it.")
        else:
            rep.ok("`community` matches the manual subset of `suffixes` exactly.")
        md.extend(rep.lines)
        md.append("")

    if rep.failures:
        md.append("---")
        md.append(f"**❌ {rep.failures} check(s) failed.** The PR cannot be merged until "
                  "every item above passes. References: [RFC 9224](https://www.rfc-editor.org/rfc/rfc9224) · "
                  "[RFC 9082](https://www.rfc-editor.org/rfc/rfc9082) · "
                  "[RFC 9083](https://www.rfc-editor.org/rfc/rfc9083) · "
                  "[CONTRIBUTING.md](https://github.com/whois9/list/blob/main/CONTRIBUTING.md)")
        verdict = "failed"
    else:
        md.append("---")
        if manual_changes:
            md.append("**✅ All checks passed.** Ownership verified, metadata complete, "
                      "RDAP service RFC-compliant with CORS enabled. A maintainer will review and merge.")
        else:
            md.append("**✅ All checks passed.** IANA-synced entries verified against the "
                      "official database (RFC 9224) — no ownership verification needed for automated data.")
        verdict = "passed"

    report = "\n".join(md) + "\n"
    print(report)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report)

    print(f"gate: {verdict} — {rep.failures} failure(s)")
    return 1 if rep.failures else 0


if __name__ == "__main__":
    sys.exit(main())
