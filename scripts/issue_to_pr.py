#!/usr/bin/env python3
"""
Whois9 issue → PR bridge.

Turns a "📦 Submit a suffix" GitHub issue into a complete pull request:

  1. parses the issue's YAML form answers (suffix, RDAP URLs, registry
     website, contact e-mail),
  2. writes the registry entry (source "manual") and
     data/submissions/<suffix>.json on a submission branch,
  3. opens/updates a PR credited to the issue author,
  4. runs scripts/pr-gate.py inline (PRs created with GITHUB_TOKEN do not
     trigger pull_request workflows) and posts the report to the issue,
     including the exact TXT record the operator must publish next.

Re-running the check after the TXT record is published: comment `/check`
on the issue, or dispatch the workflow with the issue number. The script
then re-uses the existing branch/PR and only re-runs the gate.

Usage (CI):
  python3 scripts/issue_to_pr.py --issue 42
  python3 scripts/issue_to_pr.py --issue 42 --recheck
Requires: gh CLI authenticated (GITHUB_TOKEN), git, fetch-depth: 0.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REGISTRY_PATH = "data/rdap-suffixes.json"
SUBMISSIONS_DIR = "data/submissions"
KEY_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
URL_RE = re.compile(r"^https://[^\s/$.?#].[^\s]*$", re.IGNORECASE)
DEFAULT_BRANCH = "main"


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed:\n{r.stdout}\n{r.stderr}")
    return r


def gh(*args: str) -> str:
    env = dict(os.environ, GH_TOKEN=os.environ.get("GH_TOKEN", ""))
    r = subprocess.run(["gh", *args], capture_output=True, text=True,
                       cwd=ROOT, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def punycode(suffix: str) -> str:
    if suffix.isascii():
        return suffix.lower()
    return suffix.strip().encode("idna").decode("ascii").lower()


def classify(suffix: str) -> str:
    labels = suffix.split(".")
    if len(labels) == 1 and len(labels[0]) == 2:
        return "ccTLD"
    if len(labels) == 1:
        return "gTLD"
    return "ccSLD"


def parse_form(body: str) -> dict:
    """Parse a GitHub issue-form markdown body into {label: value}.
    Checkboxes become a list of (label, checked)."""
    sections = {}
    current = None
    for line in body.splitlines():
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            current = m.group(1)
            sections[current] = []
            continue
        if current is not None:
            sections[current].append(line)
    out = {}
    for k, lines in sections.items():
        text = "\n".join(lines).strip()
        boxes = re.findall(r"^- \[( |x|X)\]\s+(.*)$", text, re.M)
        if boxes:
            out[k] = [(lbl, mark.lower() == "x") for mark, lbl in boxes]
        else:
            out[k] = text
    return out


def fetch_issue(num: int, repo: str) -> dict:
    raw = gh("api", f"repos/{repo}/issues/{num}")
    data = json.loads(raw)
    return {"body": data.get("body") or "", "author": data["user"]["login"],
            "title": data.get("title", ""), "state": data.get("state")}


def extract_fields(form: dict) -> dict:
    def value(label):
        v = form.get(label, "")
        return v if isinstance(v, str) else ""

    suffix = punycode(value("Suffix").strip().strip("."))
    rdap = [c.rstrip("/") + "/"
            for c in re.split(r"[\s,;]+", value("RDAP base URL(s)").strip())
            if c.strip()]
    fields = {
        "suffix": suffix,
        "rdap": rdap,
        "registry_url": value("Registry website URL").strip(),
        "contact_email": value("Operator contact e-mail").strip(),
        "notes": value("Notes (optional)").strip(),
        "confirmed": isinstance(form.get("Confirmations"), list)
        and len(form["Confirmations"]) >= 2
        and all(c for _, c in form["Confirmations"][:2]),
    }
    return fields


def validate_fields(f: dict) -> list[str]:
    errs = []
    sfx = f["suffix"]
    if not sfx:
        errs.append("`Suffix` is empty.")
    elif not KEY_RE.match(sfx):
        errs.append(f"`{sfx}` is not a well-formed lowercase punycode suffix.")
    if not f["rdap"]:
        errs.append("`RDAP base URL(s)` is empty.")
    for u in f["rdap"]:
        if not URL_RE.match(u):
            errs.append(f"RDAP URL `{u}` is not an absolute HTTPS URL.")
    if not URL_RE.match(f["registry_url"]):
        errs.append(f"Registry website `{f['registry_url']}` is not an absolute HTTPS URL.")
    if not EMAIL_RE.match(f["contact_email"]):
        errs.append(f"Contact e-mail `{f['contact_email']}` is not a valid address.")
    if not f["confirmed"]:
        errs.append("Both confirmations must be ticked.")
    return errs


def apply_registry_changes(f: dict, note: str) -> str:
    """Insert the entry + metadata file, recompute stats, validate. Returns suffix."""
    sfx = f["suffix"]
    with open(os.path.join(ROOT, REGISTRY_PATH), encoding="utf-8") as fh:
        reg = json.load(fh)

    entry = {"rdap": f["rdap"], "type": classify(sfx), "source": "manual"}
    if f.get("registry_url"):
        # Where visitors can register a domain under this suffix — powers the
        # "available to register" CTA on not-found results.
        entry["register_url"] = f["registry_url"]
    if f["notes"]:
        entry["note"] = f["notes"]
    elif note:
        entry["note"] = note
    if sfx in reg["suffixes"] and reg["suffixes"][sfx].get("source") == "iana":
        raise RuntimeError(f"`{sfx}` is already covered by the IANA bootstrap — "
                           f"manual submission not needed.")
    reg["suffixes"][sfx] = entry

    counts = {"iana": 0, "manual": 0, "with_rdap": 0}
    for e in reg["suffixes"].values():
        if e.get("source") in ("iana", "manual"):
            counts[e["source"]] += 1
        if e.get("rdap"):
            counts["with_rdap"] += 1
    reg["stats"] = {
        "total": len(reg["suffixes"]),
        "with_rdap": counts["with_rdap"],
        "without_rdap": len(reg["suffixes"]) - counts["with_rdap"],
        "iana": counts["iana"],
        "manual": counts["manual"],
    }
    # community = derived view of operator-contributed (manual) entries only,
    # so third parties can merge the community section without the IANA part.
    reg["community"] = {
        k: reg["suffixes"][k] for k in sorted(reg["suffixes"])
        if reg["suffixes"][k].get("source") == "manual"
    }

    with open(os.path.join(ROOT, REGISTRY_PATH), "w", encoding="utf-8") as fh:
        json.dump(reg, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")

    os.makedirs(os.path.join(ROOT, SUBMISSIONS_DIR), exist_ok=True)
    sub = {
        "suffix": sfx,
        "registry_url": f["registry_url"],
        "contact_email": f["contact_email"],
        "rdap_url": f["rdap"][0],
        "issue": f["issue_num"],
        "submitted_by": f["author"],
    }
    with open(os.path.join(ROOT, SUBMISSIONS_DIR, f"{sfx}.json"), "w",
              encoding="utf-8") as fh:
        json.dump(sub, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")

    r = sh(["python3", "scripts/validate.py", "--skip-iana"])
    print(r.stdout)
    return sfx


def git_branch_flow(sfx: str, issue_num: int, author: str, repo: str) -> tuple[str, str]:
    """Create/update the submission branch; return (branch, head_sha)."""
    branch = f"submission/{sfx}-issue-{issue_num}"
    sh(["git", "config", "user.name", "whois9-bot"])
    sh(["git", "config", "user.email", "whois9-bot@users.noreply.github.com"])
    sh(["git", "fetch", "origin", DEFAULT_BRANCH, "--quiet"])
    sh(["git", "checkout", "-B", branch, f"origin/{DEFAULT_BRANCH}"])
    sh(["git", "add", REGISTRY_PATH, f"{SUBMISSIONS_DIR}/{sfx}.json"])
    sh(["git", "commit", "-m",
        f"Add {sfx} (from issue #{issue_num})\n\n"
        f"Co-authored-by: {author} <{author}@users.noreply.github.com>"])
    sh(["git", "push", "--force", "origin", branch])
    head = sh(["git", "rev-parse", branch]).stdout.strip()
    return branch, head


def open_or_update_pr(sfx: str, f: dict, issue_num: int, author: str,
                      repo: str, branch: str) -> tuple[int, bool]:
    """Return (pr_number, created)."""
    existing = gh("pr", "list", "--head", branch, "--json", "number",
                  "--repo", repo)
    prs = json.loads(existing) if existing.strip() else []
    body = f"""Closes #{issue_num}

Automated submission converted from issue #{issue_num} (opened by @{author}).

| Field | Value |
|---|---|
| Suffix | `{sfx}` |
| RDAP | {', '.join('`' + u + '`' for u in f['rdap'])} |
| Registry | {f['registry_url']} |
| Contact | `{f['contact_email']}` |

### 🔐 Ownership verification — next step for the submitter

Publish this TXT record in the suffix's authoritative zone, then comment
`/check` on issue #{issue_num}:

```dns
_whois9-challenge.{sfx}   TXT   "whois9-verify=<PR number>"
```

(The PR number appears in the bot comment on the issue once this PR exists.)
CI will then verify the challenge plus RDAP RFC 9082/9083 compliance and CORS.
"""
    if prs:
        num = prs[0]["number"]
        gh("pr", "edit", str(num), "--body", body, "--repo", repo)
        return num, False
    out = gh("pr", "create", "--base", DEFAULT_BRANCH, "--head", branch,
             "--title", f"Add `{sfx}` (from issue #{issue_num})",
             "--body", body, "--repo", repo)
    url = out.strip()
    num = int(url.rstrip("/").split("/")[-1])
    return num, True


def run_gate(pr_num: int, head: str) -> str:
    base = sh(["git", "rev-parse", f"origin/{DEFAULT_BRANCH}"]).stdout.strip()
    report_path = os.path.join(ROOT, "gate-report.md")
    r = subprocess.run(
        ["python3", "scripts/pr-gate.py", "--pr", str(pr_num),
         "--base", base, "--head", head, "--output", "gate-report.md"],
        capture_output=True, text=True, cwd=ROOT)
    print(r.stdout, r.stderr)
    if not os.path.exists(report_path):
        return f"## Whois9 registry checks\n\n⚠️ The gate crashed: `{r.stderr[-500:]}`"
    with open(report_path, encoding="utf-8") as fh:
        return fh.read()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--issue", type=int, required=True)
    ap.add_argument("--recheck", action="store_true",
                    help="re-run the gate for an existing submission PR")
    args = ap.parse_args()

    repo = os.environ.get("GITHUB_REPOSITORY", "whois9/list")

    if args.recheck:
        branch_candidates = sh(["git", "branch", "-r", "--list",
                                f"origin/submission/*-issue-{args.issue}"]).stdout
        branches = [b.strip() for b in branch_candidates.splitlines() if b.strip()]
        if not branches:
            print(f"no submission branch for issue #{args.issue}")
            return 1
        branch = branches[0].replace("origin/", "")
        prs = json.loads(gh("pr", "list", "--head", branch, "--json", "number",
                            "--repo", repo) or "[]")
        if not prs:
            print(f"no PR for branch {branch}")
            return 1
        pr_num = prs[0]["number"]
        head = sh(["git", "rev-parse", f"origin/{branch}"]).stdout.strip()
        report = run_gate(pr_num, head)
        gh("pr", "comment", str(pr_num), "--body",
           "<!-- whois9-recheck -->\n**Re-check requested on issue** — "
           "results below.\n\n" + report, "--repo", repo)
        print(f"recheck posted to PR #{pr_num}")
        return 0

    issue = fetch_issue(args.issue, repo)
    form = parse_form(issue["body"])
    if "Suffix" not in form:
        print("not a suffix-submission form issue — nothing to do")
        return 0

    f = extract_fields(form)
    f["issue_num"] = args.issue
    f["author"] = issue["author"]
    errs = validate_fields(f)

    if errs:
        msg = ("## ⚠️ Submission form has problems\n\n" +
               "\n".join(f"- {e}" for e in errs) +
               "\n\nEdit the issue description to fix them — this submission is "
               "converted automatically every time the issue is opened.")
        gh("issue", "comment", str(args.issue), "--body", msg, "--repo", repo)
        return 1

    note = f"submitted via issue #{args.issue} by @{issue['author']}"
    try:
        sfx = apply_registry_changes(f, note)
        branch, head = git_branch_flow(sfx, args.issue, issue["author"], repo)
        pr_num, created = open_or_update_pr(sfx, f, args.issue, issue["author"],
                                            repo, branch)
    except Exception as e:
        gh("issue", "comment", str(args.issue), "--body",
           f"## ❌ Could not create the submission PR\n\n```\n{str(e)[:1200]}\n```",
           "--repo", repo)
        raise

    report = run_gate(pr_num, head)
    comment = (
        f"✅ **Pull request #{pr_num} opened automatically** — "
        f"https://github.com/{repo}/pull/{pr_num}\n\n"
        f"### Next step: publish the TXT ownership challenge\n\n"
        f"```dns\n_whois9-challenge.{sfx}   TXT   \"whois9-verify={pr_num}\"\n```\n\n"
        f"Then comment `/check` on this issue to re-run every check.\n\n"
        f"{report}"
    )
    gh("issue", "comment", str(args.issue), "--body", comment, "--repo", repo)
    print(f"issue #{args.issue} → PR #{pr_num} ({'created' if created else 'updated'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
