#!/usr/bin/env python3
# Copyright © 2026 Model Based Innovation LLC. All rights reserved.
"""Decide whether the site is to be built and deployed, and fetch a release's test report.

  tools/release_watch.py plan                     # reads only; used by .github/workflows/site.yml
  tools/release_watch.py publish --tag v2.0.6     # publishes the release report-v2.0.6 (--dry-run: only zips)

plan follows the event (environment variable EVENT):
  push, pull_request     build, do not deploy
  workflow_dispatch      build REF_INPUT (empty = latest release); deploy when DEPLOY_INPUT is 'true'
  schedule               the library's latest release
  repository_dispatch    the release REF_INPUT, a tag vX.Y.Z from outside: checked before any use
The last two deploy when the release is newer than the one the site shows (/version.txt), its test
report is there, and the repository variable AUTO_DEPLOY is not 'false'. The report is there when
this repository has the release report-<tag> with modcheck-report.zip (or the library release has
that file), or when the library's workflow regression.yml has a successful run on the tag, on the
tag's commit, whose artifact holds a report of every enabled case of both case lists at that
commit; the job 'publish' then publishes it with tools/attach_report.py. Otherwise the site stays
as it is, and the next check looks again: a release without a report does not replace a site
that has one.

plan writes to GITHUB_OUTPUT: build, deploy, publish, require_report (true/false) and ref. With
--shown VERSION it compares with VERSION instead of the site; --ignore-report acts as if no report
was published yet. Both are for trying it out: EVENT=schedule tools/release_watch.py plan

The artifact is data: only the files below reports/<list>/ are unpacked, into a folder of their
own, and nothing in it is run. Needs the GitHub CLI (gh) and the Python standard library.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

LIBRARY = "MBILLC/IndustrialControlSystems"
SITE = "MBILLC/IndustrialControlSystems-site"
VERSION_URL = "https://industrialcontrol.modelbased.cloud/version.txt"
WORKFLOW = "regression.yml"
ASSET = "modcheck-report.zip"
CASE_LISTS = {"applications": "IndustrialControlSystems/Resources/regression_cases.yaml",
              "tests": "Tests/Resources/regression_cases.yaml"}
TAG = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)")
REF = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*")      # a branch or tag typed in the form


def fail(message):
    print(f"::error::{message}")
    sys.exit(1)


def api(path, raw=False, out=None):
    """GET from the GitHub API; None when it does not exist (404). Any other error stops the script."""
    cmd = ["gh", "api", path] + (["-H", "Accept: application/vnd.github.raw+json"] if raw else [])
    r = subprocess.run(cmd, stdout=out or subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        error = r.stderr.decode(errors="replace").strip()
        if "(HTTP 404)" in error:
            return None
        fail(f"GitHub request {path} failed: {error[-300:]!r}")
    if out:
        return True
    return r.stdout.decode("utf-8") if raw else json.loads(r.stdout)


def version(tag):
    m = TAG.fullmatch(tag)
    return tuple(int(n) for n in m.groups()) if m else None


def shown_version():
    """The release the site shows: '' when it has no version.txt, None when it cannot be read."""
    try:
        with urllib.request.urlopen(VERSION_URL, timeout=30) as r:
            return (r.read(200).decode("utf-8", "replace").splitlines() or [""])[0].strip()
    except urllib.error.HTTPError as e:
        return "" if e.code == 404 else None
    except OSError:
        return None


def has_asset(release):
    return bool(release) and any(a["name"] == ASSET for a in release["assets"])


def enabled_cases(text):
    """The names of the enabled cases of a ModCheck case list (generated YAML, one key per line)."""
    names = []
    for block in re.split(r"(?m)^  - (?=name:)", text)[1:]:
        if not re.search(r"(?mi)^    enabled:\s*(false|no|off)\s*(#.*)?$", block):
            names.append(block.splitlines()[0].partition(":")[2].split(" #")[0].strip().strip("'\""))
    return names


def runs_of(tag, sha):
    """The runs of the regression workflow for this release, newest first."""
    answer = api(f"repos/{LIBRARY}/actions/workflows/{WORKFLOW}/runs?head_sha={sha}&per_page=100") or {}
    runs = [r for r in answer.get("workflow_runs", [])
            if r["event"] in ("release", "workflow_dispatch") and r["head_branch"] == tag and r["head_sha"] == sha]
    return sorted(runs, key=lambda r: r["run_number"], reverse=True)


def fetch_report(run, sha, folder):
    """Unpack the reports of a run below folder. Returns '' when they are complete, else why not."""
    name = f"regression-report-{run['run_number']}"
    answer = api(f"repos/{LIBRARY}/actions/runs/{run['id']}/artifacts?per_page=100") or {}
    found = [a for a in answer.get("artifacts", []) if a["name"] == name and not a["expired"]]
    if not found:
        return f"has no artifact {name} (any more)"
    folder.mkdir(parents=True)
    zpath = folder / "artifact.zip"
    with open(zpath, "wb") as f:
        if api(f"repos/{LIBRARY}/actions/artifacts/{max(a['id'] for a in found)}/zip", out=f) is None:
            return f"has no artifact {name} any more"
    with zipfile.ZipFile(zpath) as z:
        for member in z.infolist():
            parts = member.filename.split("/")
            if parts[0] == "reports" and len(parts) > 2 and parts[1] in CASE_LISTS and ".." not in parts:
                z.extract(member, folder)
    for name, path in CASE_LISTS.items():
        text = api(f"repos/{LIBRARY}/contents/{path}?ref={sha}", raw=True)
        wanted = enabled_cases(text or "")
        if not wanted:
            fail(f"no enabled case read from {path} at {sha}")
        state = folder / "reports" / name / "report_state.json"
        have = set(json.loads(state.read_text(encoding="utf-8"))["case_order"]) if state.is_file() else set()
        missing = [c for c in wanted if c not in have]
        if missing:
            return f"is not complete: {len(missing)} of {len(wanted)} cases of the list '{name}' have no report"
    return ""


def find_report(tag, folder, wait=0, poll=20):
    """(folder of a complete report or None, what was found), from the library's regression runs."""
    commit = api(f"repos/{LIBRARY}/commits/{tag}")
    if commit is None:
        fail(f"{LIBRARY} has no commit for {tag}")
    sha = commit["sha"]
    runs = runs_of(tag, sha)
    # The library sends its dispatch from the last job of the run: that run ends moments later.
    for _ in range(wait):
        if not runs or runs[0]["status"] == "completed":
            break
        time.sleep(poll)
        runs = runs_of(tag, sha)
    notes = []
    for run in runs:
        label = f"regression run {run['run_number']}"
        if run["status"] != "completed":
            notes.append(f"{label} is still going ({run['status']})")
        elif run["conclusion"] != "success":
            notes.append(f"{label} ended with {run['conclusion']}")
        else:
            target = folder / f"run-{run['run_number']}"
            why = fetch_report(run, sha, target)
            if not why:
                return target / "reports", f"{label} has the complete report"
            notes.append(f"{label} {why}")
    return None, "; ".join(notes) or f"{WORKFLOW} has no run on this tag yet"


def plan_release(tag, a):
    """(deploy, publish, message) for the library release tag, for the check and the dispatch."""
    shown = a.shown if a.shown is not None else shown_version()
    if shown is None:
        return False, False, "the site's version.txt could not be read; the next check tries again"
    release = api(f"repos/{LIBRARY}/releases/tags/{tag}")
    if release is None:
        fail(f"{LIBRARY} has no release {tag}")
    if release["draft"] or release["prerelease"]:
        return False, False, f"{tag} is a draft or a pre-release"
    if version(shown) and version(tag) <= version(shown):
        return False, False, f"release {tag}; the site shows {shown}: nothing to do"
    new = f"release {tag} is new (the site shows {shown or 'nothing'})"
    if os.environ.get("AUTO_DEPLOY", "").strip().lower() == "false":
        return False, False, f"{new}; held, because the repository variable AUTO_DEPLOY is false"
    report = None if a.ignore_report else api(f"repos/{SITE}/releases/tags/report-{tag}")
    if has_asset(report) or (not a.ignore_report and has_asset(release)):
        return True, False, f"{new} and its test report is published: deploying"
    if report:
        return False, False, (f"{new}, but the release report-{tag} has no {ASSET}: not deploying. "
                              f"Delete report-{tag}, or publish it again with tools/attach_report.py")
    with tempfile.TemporaryDirectory(prefix="release-watch-") as d:
        found, what = find_report(tag, Path(d), wait=15 if a.event == "repository_dispatch" else 0, poll=a.poll)
    if found:
        return True, True, f"{new}; {what}: publishing it and deploying"
    return False, False, f"{new}, but it has no test report yet: {what}. Not deploying; the next check looks again"


def plan(a):
    a.event = os.environ.get("EVENT", "")
    ref = os.environ.get("REF_INPUT", "")
    out = {"build": True, "deploy": False, "publish": False, "require_report": False, "ref": ""}
    if a.event == "workflow_dispatch":
        if ref and (not REF.fullmatch(ref) or ".." in ref):
            fail(f"not a tag or branch name: {ref[:80]!a}")
        out.update(ref=ref, deploy=os.environ.get("DEPLOY_INPUT") == "true")
    elif a.event in ("schedule", "repository_dispatch"):
        if a.event == "schedule":
            ref = (api(f"repos/{LIBRARY}/releases/latest") or {}).get("tag_name", "")
        if not version(ref):
            fail(f"not a release tag vX.Y.Z: {ref[:80]!a}")
        deploy, publish, message = plan_release(ref, a)
        print(f"::notice::{message}")
        out.update(ref=ref, build=deploy, deploy=deploy, publish=publish, require_report=True)
    elif a.event not in ("push", "pull_request"):
        fail(f"unknown event {a.event!a}")
    lines = "".join(f"{k}={str(v).lower() if isinstance(v, bool) else v}\n" for k, v in out.items())
    print(lines, end="")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(lines)


def publish(a):
    if not version(a.tag):
        fail(f"not a release tag vX.Y.Z: {a.tag[:80]!a}")
    with tempfile.TemporaryDirectory(prefix="release-watch-") as d:
        found, what = find_report(a.tag, Path(d))
        print(what, flush=True)
        if not found:
            fail(f"no complete test report of {a.tag}: {what}")
        cmd = [sys.executable, "-I", str(Path(__file__).resolve().parent / "attach_report.py"), "--tag", a.tag]
        for name in CASE_LISTS:
            cmd += ["--bundle", str(found / name)]
        sys.exit(subprocess.run(cmd + (["--dry-run"] if a.dry_run else [])).returncode)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="decide what this workflow run does (reads only)")
    p.add_argument("--shown", help="take this as the version the site shows")
    p.add_argument("--ignore-report", action="store_true", help="act as if no report was published yet")
    p.add_argument("--poll", type=float, default=20, help="seconds between looks at a run that is ending")
    p = sub.add_parser("publish", help="publish the report of a release from its regression run")
    p.add_argument("--tag", required=True)
    p.add_argument("--dry-run", action="store_true", help="fetch, check and zip, do not publish")
    a = ap.parse_args()
    {"plan": plan, "publish": publish}[a.command](a)


if __name__ == "__main__":
    main()
