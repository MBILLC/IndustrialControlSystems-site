# Plan: one release report from several ModCheck bundles (one per library)

Status: plan, not started. Written 2026-12-05, after `report-v2.0.3` was published.

## Why

A library release is tested by more than one case list: `IndustrialControlSystems` (10 cases)
and its separate `Tests` library (313 cases). Since ModCheck PR #54 each case list writes its
report into its own library (`<library>/Resources/HtmlReports/`) and is checked against its own
`ReferenceResults/`. The site, however, takes **one** `HtmlReports` folder:

* `attach_report.py --bundle` takes one folder and zips it at the zip's root;
* `site.yml` keeps the first `report_state.json` it finds (`find ... | head -1`);
* `import_report.py` reads one bundle into one `data/testreport.json` and one
  `static/tests/modcheck/`.

v2.0.3 was published as one combined bundle only through a workaround: a single ModCheck run
over both case lists against a merged copy of the two `ReferenceResults/` (files copied,
manifests concatenated), because ModCheck refuses one run whose case lists name different
reference folders. Two separate runs into one folder would have worked for the data but the
report's header (copied verbatim onto the site's test page) then read "library: Tests | partial
run: 313 of 323". The workaround is not a procedure to repeat at every release.

Decision (owner, 2026-12-04): **the site combines the bundles**; ModCheck keeps writing one
report per library.

## Target

```
tools/attach_report.py --tag v2.1.0 \
    --bundle IndustrialControlSystems/Resources/HtmlReports \
    --bundle Tests/Resources/HtmlReports
```

publishes one `modcheck-report.zip` holding

```
IndustrialControlSystems/   index.html, batch_NNN.html, data/, report_state.json
Tests/                      index.html, batch_NNN.html, data/, report_state.json
```

and the site shows one test report: totals over all bundles, then one section per library
with its own run line (source, reference, date) and a link to that library's ModCheck report.

## Changes

### 1. `tools/attach_report.py`

* `--bundle` repeatable (`action="append"`). Each bundle is named by its library: the top
  package of its `case_models` when they all share one, else `--bundle NAME=PATH`. Refuse two
  bundles with one name.
* Each bundle checked as today (index.html + report_state.json), cleaned (`strip`) and scanned
  for local paths **separately**; the error names the bundle.
* Zip layout: one folder per bundle, named as above. With a single `--bundle` the layout stays
  as it is now (files at the zip's root), so a one-library site gets exactly today's zip.
* Release notes list the libraries and each bundle's case/check counts.
* `--dry-run` unchanged in meaning.

### 2. `tools/import_report.py`

* `--bundle` repeatable; the bundle's library name as above.
* `data/testreport.json` (schema bump, add `"schema": 2`):
  * `bundles`: list of `{library, meta, totals, ncases, nchecks, index}` in the given order
    (`index` = `/tests/modcheck/<library>/index.html`);
  * `totals`, `ncases`, `nchecks`: summed over the bundles;
  * `cases`: as now, each with `library` added and `batch` as a site path
    (`<library>/batch_NNN.html`).
* HTML pages and `data/` copied to `static/tests/modcheck/<library>/`. The exclude-list
  rewriting of batch and index pages runs per bundle (code unchanged, wrapped in a loop).
* **Case names across bundles:** case pages are `/tests/<case>`, and ModCheck's case names drop
  the top package (`IndustrialControlSystems.Controllers.X` and `Tests.Controllers.X` would both
  be `Controllers_X`). Today the two lists happen not to collide (0 of 323). See decision 1.
* A single bundle keeps today's paths (`static/tests/modcheck/index.html`), so a site built
  from an old zip looks as it does now.

### 3. `.github/workflows/site.yml`

* After unzipping, pass every bundle: a `report_state.json` at the zip's root means one bundle
  (all releases up to v2.0.3), otherwise each top-level folder holding one is a bundle, in
  sorted order with the library package (`params.libraryPackage`) first.
* `BUNDLE` becomes a list (write `BUNDLE_ARGS` to `$GITHUB_ENV`, or a file of paths).

### 4. `tools/build.sh`

* `--bundle` repeatable, passed on to `import_report.py`. Usage text updated.

### 5. Templates

* `layouts/partials/testsummary.html`: the totals tiles over all bundles; below, one line per
  bundle: library, its counts, its run line (`meta`), link to its ModCheck index.
* `layouts/tests/list.html`: one table per library (heading = library), or one table with a
  Library column; the "ModCheck's own report" link becomes one per library.
* `layouts/tests/single.html`: the plots link uses `/tests/modcheck/{{ $c.batch }}` (now a
  site path including the library); show the library. Models of `Tests` already render as
  "(not in the documented release)" — keep, or link to the library source instead (decision 3).
* `content/tests/_content.gotmpl`: page path per decision 1.
* Template code must accept `schema` absent (old `testreport.json` never reaches a build,
  since `import_report.py` writes it each build, so only the new shape needs handling).

### 6. Documentation

* Site `README.md`, "Inputs > Test report": several bundles, one per case list, each run with
  ModCheck's defaults (no merged references, no `--html-report-dir`):

  ```
  python ModCheck/regression_testing.py --config <lib>/IndustrialControlSystems/Resources/regression_cases.yaml
  python ModCheck/regression_testing.py --config <lib>/Tests/Resources/regression_cases.yaml
  tools/attach_report.py --tag vX.Y.Z --bundle <lib>/IndustrialControlSystems/Resources/HtmlReports \
                                      --bundle <lib>/Tests/Resources/HtmlReports
  ```

* `attach_report.py` and `import_report.py` docstrings.
* ModCheck's `Documentation.md` §2f ("Reports belong to their library"): one sentence that a
  release report spanning several libraries is assembled by the publishing side from the
  per-library reports. (ModCheck PR, docs only.)
* The library's release checklist (IndustrialControlSystems README or release notes procedure),
  if it names the report step.

### 7. Tests

The site repo has no test suite; CI builds the site on every PR.

* `tools/selftest_report.py` (standard library only): builds two tiny bundles in a temp dir
  (a hand-written `report_state.json`, `index.html`, one `batch_001.html` each), runs
  `attach_report.py --dry-run` with two bundles and with one, unpacks, runs `import_report.py`
  and checks `testreport.json` (totals summed, `library` and `batch` paths, the single-bundle
  layout unchanged, a local path in one bundle refused, a duplicate case name handled per
  decision 1).
* Run it in `site.yml` before the build.
* Back-compatibility by hand: build with the published `report-v2.0.2` and `report-v2.0.3`
  zips (single bundle) and compare `public/tests/` with the current site.
* One full trial: run both ICS case lists with ModCheck defaults on the v2.0.3 tag, attach
  with `--dry-run`, build locally (`tools/build.sh --bundle A --bundle B`), and look at
  `/tests/` before any real release uses it.

## Order of work

1. `import_report.py` + templates + `build.sh` (site renders several bundles), with the
   self-test.
2. `site.yml` (zip layout detection, both shapes).
3. `attach_report.py` (several bundles in, foldered zip out).
4. Docs (site README, ModCheck §2f sentence).
5. Trial on the v2.0.3 tag (dry run only), then the next release uses it.

One PR in the site repo for 1–4 (plus a docs-only ModCheck PR). About half a day of work plus
the trial run (~50 min of Impact time).

## Not changing

* `report-v2.0.3` stays as published (single combined bundle). The new site code still reads
  it. Replacing it would mean deleting a public release; not needed.
* ModCheck's harness: no multi-reference runs, no change to where reports go.

## Decisions for the owner

1. **Case page URLs.** (a) keep `/tests/<case>` and refuse a build where two libraries share a
   case name (recommended: no collision today, URLs stay as they are), or (b) namespace every
   case page as `/tests/<library>/<case>` (no collisions ever; every case URL changes once).
2. **List page.** One table per library (recommended), or one table with a Library column.
3. **`Tests` model links.** Keep "(not in the documented release)" for models of the `Tests`
   library, or link them to their source on GitHub at the release tag.
