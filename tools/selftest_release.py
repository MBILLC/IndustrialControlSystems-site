#!/usr/bin/env python3
# Copyright © 2026 Model Based Innovation LLC. All rights reserved.
"""Self-test of tools/release_watch.py (which release to deploy, and is its test report there)
and of tools/import_credibility.py (fold-outs in the claim tables).

release_watch.py runs as a command, as in the workflow, against a stand-in for the GitHub CLI: a
script named gh, first on PATH, that answers from files and logs each call. No network, no token.

Only the Python standard library is used. Exit status 0 when every check passes.

Usage: tools/selftest_release.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
LIB = "repos/MBILLC/IndustrialControlSystems"
SITE = "repos/MBILLC/IndustrialControlSystems-site"
LISTS = {"applications": ("IndustrialControlSystems", ["App_One", "App_Two"]),
         "tests": ("Tests", ["T1", "T2", "T3"])}
SHA = "a" * 40
FAILED = []

GH = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
root = Path(os.environ["FAKE_GH"])
args = sys.argv[1:]
with open(root / "calls.log", "a") as f:
    f.write(json.dumps(args) + "\\n")
answers = json.loads((root / "answers.json").read_text())
if args[0] == "api":
    key = next(a for a in args[1:] if a.startswith("repos/"))
    a = answers.get(key)
    if isinstance(a, list):          # one answer per call, the last one repeated
        n = root / ("n" + str(sum(map(ord, key))))
        i = int(n.read_text()) if n.exists() else 0
        n.write_text(str(i + 1))
        a = a[min(i, len(a) - 1)]
    if a is None:
        sys.exit("gh: Not Found (HTTP 404)")
    if "error" in a:
        sys.exit(a["error"])
    sys.stdout.buffer.write(Path(a["file"]).read_bytes() if "file" in a else
                            (a["text"] if "text" in a else json.dumps(a["json"])).encode())
elif args[:2] == ["release", "view"]:
    sys.exit(1)
elif args[:2] == ["release", "create"]:
    print("created")
else:
    sys.exit("fake gh: unexpected " + repr(args))
'''


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


def case_list(names, disabled=("Off",)):
    return "library: X\n\ncases:\n" + "".join(
        f"  - name: {n}\n    # a comment\n    enabled: {'false' if n in disabled else 'true'}\n    model: X.{n}\n"
        for n in [*names, *disabled])


def artifact(path, lists, extra=()):
    """The artifact of a regression run: regression.log and reports/<list>/ for {list: [cases]}."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("regression.log", "log /home/runner/x\n")
        for name, cases in lists.items():
            pkg = LISTS[name][0]
            state = {"schema": 1, "case_order": cases, "case_models": {c: f"{pkg}.{c}" for c in cases},
                     "rows": [{"case": c, "verdict": "PASS", "funnel_dir": "/tmp/x"} for c in cases]}
            z.writestr(f"reports/{name}/report_state.json", json.dumps(state))
            z.writestr(f"reports/{name}/index.html", "<html></html>")
        for name, body in extra:
            z.writestr(name, body)
    return path


def run_entry(number, conclusion="success", status="completed", **kw):
    return {"id": 1000 + number, "run_number": number, "event": "release", "head_branch": "v2.0.5",
            "head_sha": SHA, "status": status, "conclusion": conclusion, "html_url": f"https://example.org/{number}",
            **kw}


class World:
    """The GitHub of one test: the library's latest release is v2.0.5."""

    def __init__(self, tmp, name):
        self.root = tmp / name
        self.root.mkdir()
        self.answers = {}
        self.release("v2.0.4")
        self.release("v2.0.5")
        self.answers[f"{LIB}/releases/latest"] = self.answers[f"{LIB}/releases/tags/v2.0.5"]
        for path, (pkg, cases) in LISTS.items():
            self.answers[f"{LIB}/contents/{pkg}/Resources/regression_cases.yaml?ref={SHA}"] = {"text": case_list(cases)}
        self.runs()

    def release(self, tag, prerelease=False, assets=()):
        self.answers[f"{LIB}/releases/tags/{tag}"] = {"json": {
            "tag_name": tag, "draft": False, "prerelease": prerelease, "assets": [{"name": a} for a in assets]}}
        self.answers[f"{LIB}/commits/{tag}"] = {"json": {"sha": SHA}}

    def report(self, tag, assets=("modcheck-report.zip",)):
        self.answers[f"{SITE}/releases/tags/report-{tag}"] = {"json": {
            "tag_name": f"report-{tag}", "draft": False, "prerelease": False, "assets": [{"name": a} for a in assets]}}

    def runs(self, *lists_of_runs):
        key = f"{LIB}/actions/workflows/regression.yml/runs?head_sha={SHA}&per_page=100"
        answers = [{"json": {"workflow_runs": r}} for r in lists_of_runs or [[]]]
        self.answers[key] = answers

    def artifact(self, number, lists, expired=False, extra=()):
        path = artifact(self.root / f"artifact{number}.zip", lists, extra)
        self.answers[f"{LIB}/actions/runs/{1000 + number}/artifacts?per_page=100"] = {"json": {"artifacts": [
            {"id": 2000 + number, "name": f"regression-report-{number}", "expired": expired}]}}
        self.answers[f"{LIB}/actions/artifacts/{2000 + number}/zip"] = {"file": str(path)}

    def call(self, *args, **env):
        (self.root / "answers.json").write_text(json.dumps(self.answers))
        (self.root / "calls.log").write_text("")
        out = self.root / "output"
        out.write_text("")
        bin_dir = self.root / "bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "gh").write_text(GH)
        (bin_dir / "gh").chmod(0o755)
        r = subprocess.run([sys.executable, "-I", str(TOOLS / "release_watch.py"), *args], text=True,
                           capture_output=True, env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}",
                                                     "FAKE_GH": str(self.root), "GITHUB_OUTPUT": str(out), **env})
        r.out = dict(line.split("=", 1) for line in out.read_text().splitlines())
        r.calls = [json.loads(c) for c in (self.root / "calls.log").read_text().splitlines()]
        return r

    def plan(self, event="schedule", shown="v2.0.4", **env):
        return self.call("plan", "--shown", shown, "--poll", "0", EVENT=event, **{
            "REF_INPUT": "", "DEPLOY_INPUT": "", "AUTO_DEPLOY": "", **env})


FULL = {name: cases for name, (_, cases) in LISTS.items()}


def test_plan(tmp):
    def expect(r, what, deploy, publish=False, says=""):
        ok = (r.returncode == 0 and r.out.get("deploy") == str(deploy).lower()
              and r.out.get("publish") == str(publish).lower() and says in r.stdout
              and all(c[0] == "api" and "-X" not in c and "--method" not in c for c in r.calls))
        check(ok, f"plan: {what}" + ("" if ok else f"\n{r.returncode} {r.out}\n{r.stdout}{r.stderr}"))

    w = World(tmp, "none")
    r = w.plan(shown="v2.0.5")
    expect(r, "no new release: nothing to do", False)
    check(r.out.get("build") == "false", "plan: a check that deploys nothing builds nothing")
    expect(w.plan(shown="v2.0.10"), "versions compare as numbers, an older release does not replace a newer one", False)
    expect(w.plan(), "new release without any run: waits", False, says="::notice::")

    w = World(tmp, "report")
    w.report("v2.0.5")
    r = w.plan()
    expect(r, "report-<tag> exists: deploys without looking for a run", True)
    check(r.out.get("ref") == "v2.0.5" and r.out.get("build") == "true" and r.out.get("require_report") == "true"
          and not any("actions/" in c[-1] for c in r.calls), "plan: the release's tag, and the build needs the report")
    expect(w.plan(shown=""), "a site that shows nothing yet gets the release", True)
    expect(w.plan(AUTO_DEPLOY="false"), "AUTO_DEPLOY=false holds the check", False, says="AUTO_DEPLOY")
    expect(w.plan("repository_dispatch", REF_INPUT="v2.0.5", AUTO_DEPLOY="false"),
           "AUTO_DEPLOY=false holds the dispatch", False, says="AUTO_DEPLOY")
    expect(w.plan(AUTO_DEPLOY="true"), "AUTO_DEPLOY=true changes nothing", True)
    expect(w.plan("repository_dispatch", REF_INPUT="v2.0.5"), "dispatch of the new release", True)
    expect(w.plan("repository_dispatch", REF_INPUT="v2.0.4", shown="v2.0.5"),
           "a dispatch of an older release does not turn the site back", False)
    w.report("v2.0.5", assets=())
    expect(w.plan(), "report-<tag> without its zip: does not deploy", False, says="modcheck-report.zip")
    w = World(tmp, "libreport")
    w.release("v2.0.5", assets=["modcheck-report.zip"])
    expect(w.plan("repository_dispatch", REF_INPUT="v2.0.5"), "a report on the library release itself counts", True)

    w = World(tmp, "run")
    w.runs([run_entry(20)])
    w.artifact(20, FULL)
    expect(w.plan(), "a successful complete run: publish its report, then deploy", True, publish=True)
    expect(w.plan("repository_dispatch", REF_INPUT="v2.0.5"), "the same by dispatch", True, publish=True)
    w.runs([run_entry(20, event="workflow_dispatch")])
    expect(w.plan(), "a run started by hand on the tag counts", True, publish=True)
    for what, change in (("a push run", {"event": "push"}), ("a run of the default branch", {"head_branch": "master"}),
                         ("a run of another commit", {"head_sha": "b" * 40})):
        w.runs([run_entry(20, **change)])
        expect(w.plan(), f"{what} does not count", False)
    w.runs([run_entry(21, "failure"), run_entry(20)])
    expect(w.plan(), "a complete run before a failed one counts", True, publish=True)
    w.runs([run_entry(20, "failure")])
    expect(w.plan(), "run failed", False, says="failure")
    w.runs([run_entry(20, None, "in_progress")])
    expect(w.plan(), "run still going", False, says="still")
    w.runs([run_entry(20, None, "in_progress")], [run_entry(20)])
    expect(w.plan("repository_dispatch", REF_INPUT="v2.0.5"),
           "a dispatch sent by the run's last job waits for the run to end", True, publish=True)
    w.runs([run_entry(20, None, "in_progress")])
    expect(w.plan("repository_dispatch", REF_INPUT="v2.0.5"), "a dispatch does not wait for ever", False, says="still")

    w.runs([run_entry(20)])
    for what, lists in (("only the applications list", {"applications": FULL["applications"]}),
                        ("only the tests list", {"tests": FULL["tests"]}),
                        ("one case", {"tests": ["T1"]}),
                        ("both lists, one with a case missing", {**FULL, "tests": ["T1", "T3"]}),
                        ("both lists, one empty", {**FULL, "applications": []})):
        w.artifact(20, lists)
        expect(w.plan(), f"run with {what}", False, says="not complete")
    w.artifact(20, FULL, expired=True)
    expect(w.plan(), "an expired artifact", False, says="artifact")
    del w.answers[f"{LIB}/actions/runs/1020/artifacts?per_page=100"]
    w.answers[f"{LIB}/actions/runs/1020/artifacts?per_page=100"] = {"error": "gh: Server Error (HTTP 502)"}
    r = w.plan()
    check(r.returncode != 0 and r.out.get("deploy") != "true", "plan: an API error is an error, not 'no report'")

    w = World(tmp, "bad")
    w.report("v2.0.5")
    for tag in ("", "master", "v2.0", "v2.0.5-rc1", "v2.0.5\n", "v2.0.5\ndeploy=true", "v2.0.5; id", "$(id)",
                "../v2.0.5", "V2.0.5", "v2.0.٥"):
        r = w.plan("repository_dispatch", REF_INPUT=tag)
        check(r.returncode != 0 and not r.out and not r.calls and len(r.stdout.splitlines()) <= 1,
              f"plan: refuses the tag {tag!a} before any request")
    r = w.plan("repository_dispatch", REF_INPUT="v9.9.9")
    check(r.returncode != 0 and "v9.9.9" in r.stdout + r.stderr and not r.out, "plan: refuses a tag without a release")
    w.release("v2.1.0", prerelease=True)
    w.report("v2.1.0")
    expect(w.plan("repository_dispatch", REF_INPUT="v2.1.0"), "a pre-release is not deployed", False)

    for event, deploy in (("push", ""), ("pull_request", ""), ("workflow_dispatch", "false")):
        r = w.plan(event, DEPLOY_INPUT=deploy)
        expect(r, f"{event}: builds, does not deploy", False)
        check(r.out.get("build") == "true" and not r.calls, f"plan: {event}: no request")
    r = w.plan("workflow_dispatch", DEPLOY_INPUT="true", REF_INPUT="master", AUTO_DEPLOY="false")
    expect(r, "a manual run with deploy=true deploys what it is told, also when held", True)
    check(r.out.get("ref") == "master" and r.out.get("require_report") == "false",
          "plan: a manual run may show a branch and needs no report")
    r = w.plan("workflow_dispatch", DEPLOY_INPUT="true", REF_INPUT="x\ny=1")
    check(r.returncode != 0 and not r.out, "plan: a manual ref with a line break is refused")


def test_publish(tmp):
    w = World(tmp, "publish")
    w.runs([run_entry(20)])
    w.artifact(20, FULL, extra=[("../evil.txt", "x"), ("reports/tests/../../../evil2.txt", "x"), ("gh", "x")])
    r = w.call("publish", "--tag", "v2.0.5")
    create = [c for c in r.calls if c[:2] == ["release", "create"]]
    check(r.returncode == 0 and len(create) == 1 and create[0][2] == "report-v2.0.5"
          and create[0][3].endswith("modcheck-report.zip"), f"publish: one release report-<tag> {r.stderr[-300:]}")
    if create:
        with zipfile.ZipFile(create[0][3]) as z:
            names = z.namelist()
            state = z.read("Tests/report_state.json").decode()
        check({"IndustrialControlSystems/index.html", "Tests/index.html"} <= set(names)
              and not any("evil" in n or "log" in n or n == "gh" for n in names),
              "publish: one folder per library, nothing else from the artifact")
        check("/tmp/x" not in state, "publish: local paths removed")
    r = w.call("publish", "--tag", "v2.0.5", "--dry-run")
    check(r.returncode == 0 and all(c[0] == "api" for c in r.calls), "publish: --dry-run publishes nothing")
    w.artifact(20, {"tests": ["T1"]})
    r = w.call("publish", "--tag", "v2.0.5")
    check(r.returncode != 0 and all(c[0] == "api" for c in r.calls), "publish: refuses an incomplete report")
    r = w.call("publish", "--tag", "v2.0.5;id")
    check(r.returncode != 0 and not r.calls, "publish: refuses a bad tag")


def test_credibility(tmp):
    """A claim table as the 2.0.6 report writes it: fold-outs with lists and links in its cells."""
    def cell(i, body=""):
        return (f'<div><a href="https://github.com/O/R/blob/v1/Lib/A.mo#L{i}">claim-{i}</a></div>'
                f'<details><summary>1 test(s), 1 check(s)</summary><ul><li><a href="/tests/T{i}">T{i}</a>'
                f'<ul><li>check: passed, error / toler&shy;ance 0.1</li></ul></li></ul>{body}</details>')

    def table(n, body=""):
        return ('<table class="dataframe rd-tbl"><caption>claims &lt;tr&gt;</caption><thead><tr><th>claim</th></tr></thead>'
                "<tbody>" + "".join(f"<tr><td>{cell(i, body)}</td></tr>" for i in range(n)) + "</tbody></table>")

    inner = "<table><tr><td>a</td></tr><tr><td>b</td></tr></table>"
    tables = [table(3), table(40, inner), table(70)]
    nb = {"cells": [{"cell_type": "markdown", "source": "# Part\n## 3 Claims\ntext"}] + [
        {"cell_type": "code", "source": "show()", "execution_count": i + 1,
         "outputs": [{"output_type": "display_data", "data": {"text/html": t}}]} for i, t in enumerate(tables)]}
    folder = tmp / "credlib" / "Resources" / "Notebooks"
    folder.mkdir(parents=True)
    (folder / "Lib_Credibility_Part1.ipynb").write_text(json.dumps(nb), encoding="utf-8")
    (tmp / "credsite").mkdir()
    r = subprocess.run([sys.executable, "-I", str(TOOLS / "import_credibility.py"), "--library", str(tmp / "credlib"),
                        "--site", str(tmp / "credsite")], capture_output=True, text=True)
    check(r.returncode == 0, f"credibility: import of a report with fold-outs {r.stderr[-300:]}")
    blocks = [b for b in json.loads((tmp / "credsite/data/credibility.json").read_text(encoding="utf-8"))["blocks"]
              if b["kind"] == "html"]
    check([b["html"] for b in blocks] == tables, "credibility: details and links pass through unchanged")
    check([b["rows"] for b in blocks] == [4, 41, 71],
          f"credibility: only the table's own rows count, not those in a fold-out ({[b['rows'] for b in blocks]})")
    limit = int(re.search(r"default 0 \.rows\)\) (\d+)", (TOOLS.parent / "layouts/credibility/single.html").read_text()).group(1))
    check([b["rows"] > limit for b in blocks] == [False, False, True], "credibility: only the long table is folded")


def main():
    with tempfile.TemporaryDirectory(prefix="selftest-release-") as d:
        tmp = Path(d)
        test_plan(tmp)
        test_publish(tmp)
        test_credibility(tmp)
    print(f"\n{len(FAILED)} failed" if FAILED else "\nall checks passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
