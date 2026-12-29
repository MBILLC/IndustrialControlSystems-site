# IndustrialControlSystems-site

Website of the [IndustrialControlSystems](https://github.com/MBILLC/IndustrialControlSystems) Modelica library:
its documentation and its ModCheck test report, for one library release. Built with Hugo in
the MBI branding of [modelbased.cloud](https://www.modelbased.cloud).

Status: published at <https://industrialcontrol.modelbased.cloud>.

## Layout

| path | what |
|---|---|
| `hugo.yaml` | site configuration and menu |
| `themes/ma-hugo-theme/` | the MBI variant of ma-hugo-theme, copied from `MBILLC/www.modelbased.cloud` (`themes/ma-hugo-theme`); Bootstrap 5.3.3 and Font Awesome 6.5.2 are submodules at the versions the main site uses |
| `layouts/` | site templates: home page, documentation pages, test report |
| `content/tests/_content.gotmpl` | Hugo content adapter: one page per ModCheck case |
| `tools/build.sh` | the build, used locally and in CI |
| `tools/import_credibility.py` | imports the release's credibility report (executed notebooks) for `/credibility/` |
| `tools/import_report.py` | imports the ModCheck `HtmlReports` bundles, one per library |
| `tools/attach_report.py` | publishes a release's bundles as `modcheck-report.zip` of the release `report-<tag>` |
| `tools/release_watch.py` | decides whether a library release goes online, and publishes its test report from the library's test runs |
| `tools/library.json` | the library, the site, and the test workflows and case lists that a release needs |
| `tools/selftest_*.py` | test the scripts above on synthetic data (run in CI) |
| `.github/workflows/release-check.yml` | runs `site.yml` every hour to look for a new library release |
| `.github/workflows/site.yml` | builds on push and pull request; deploys a new library release by itself once its test report is there, and on a manual run with `deploy` |

Generated at build time and not committed: `library/` (the library at the release tag),
`content/docs/`, `static/docs-resources/`, `static/tests/modcheck/`, `data/*.json`.

## Building locally

```sh
git clone --recurse-submodules https://github.com/MBILLC/IndustrialControlSystems-site.git
cd IndustrialControlSystems-site
tools/build.sh --ref master --library-src ~/GitHub/IndustrialControlSystems \
               --bundle <HtmlReports of the library> --bundle <HtmlReports of Tests>
hugo server       # preview at http://localhost:1313
```

Needs Hugo extended (≥ 0.126, for content adapters), git and Python 3.

## Inputs

* **Library release.** `build.sh` clones the library at `--ref`. The home page takes the
  description from the top package's description string and the version from its `version`
  annotation; the license page shows the release's `LICENSE.md` unchanged.
* **Documentation.** Generated from the library's Modelica sources with
  [modelica-json](https://github.com/lbl-srg/modelica-json) (`tools/extract_docs.sh`, a
  pinned commit, Node 20, MSL 4.1.0) and turned into Hugo pages by `tools/json2hugo.py`.
  The class icons are drawn from the same JSON by `tools/icons.py` (base-class graphics,
  connector icons at their placements, `%name`/`%parameter` text); the MSL classes they build
  on are run through modelica-json as well. `tools/icons.py --json DIR --render CLASS` prints one
  icon as SVG.
* **Test report.** One ModCheck `HtmlReports` folder per library that the release is tested
  with (`index.html`, `batch_NNN.html`, `data/`, `report_state.json` with schema 1). In CI they
  are the asset `modcheck-report.zip` of this repository's release `report-<tag>` (a published
  release cannot take new assets once it is immutable), else of the library release itself;
  without it the site is built without a report. The zip holds one folder per library, or, for
  one library and every report up to v2.0.3, the bundle's files at its root; `import_report.py`
  reads both. The test page shows the totals over all libraries, then one table per library with
  its own run line and its own ModCheck report; case pages are `/tests/<case>`, so case names
  must be unique across the libraries. Models without a documentation page (the `Tests`
  library) link to their source at the release on GitHub (`params.github`).
  `import_report.py` refuses a bundle that contains local paths.

  The report is made by the library's workflow `regression.yml`, which runs both case lists
  (`IndustrialControlSystems/Resources/regression_cases.yaml`, `Tests/Resources/regression_cases.yaml`)
  with ModCheck on a Modelon Impact server, with an API key. This site takes the report from the
  run's artifact (see *Publishing*). The artifact is kept for 10 days.

  By hand, for a run made elsewhere or an expired artifact: run each case list by itself on the
  release's tag with ModCheck's defaults, so that each library's report goes to its own
  `Resources/HtmlReports/`, then publish them:

  ```sh
  # in ModCheck's Resources folder; LIB is the library checkout at the tag
  python ModCheck/regression_testing.py --config $LIB/IndustrialControlSystems/Resources/regression_cases.yaml
  python ModCheck/regression_testing.py --config $LIB/Tests/Resources/regression_cases.yaml
  # in this repository
  tools/attach_report.py --tag <tag> --bundle $LIB/IndustrialControlSystems/Resources/HtmlReports \
                                     --bundle $LIB/Tests/Resources/HtmlReports
  ```

  `attach_report.py` removes local paths from the public zip first (`--dry-run` checks and
  zips only).
* **Credibility report.** The executed notebooks
  `Resources/Notebooks/*_Credibility_Part<N>.ipynb` of the library checkout, joined into one page by
  `import_credibility.py`: text and displayed results, without the code. It refuses notebooks with
  errors, unexecuted cells or local paths. A release without the notebooks is built without the report,
  and the home page then does not link it.

* **Exclusions.** `exclude.txt` lists classes left off the site although the documented release
  still has them: no documentation page, and their cases are dropped from the test report.
* **No private links.** The site is public: links into the private ModCheck repository are
  replaced by their text, and `build.sh` fails if one is left.

## Publishing

The site is served by GitHub Pages at <https://industrialcontrol.modelbased.cloud> (Pages source
"GitHub Actions"; the `github-pages` environment deploys from `main` only). DNS: a `CNAME`
record `industrialcontrol` → `mbillc.github.io` in the `modelbased.cloud` zone; the domain is
verified for the MBILLC organization. Each deployment writes `/version.txt` with the library
release it shows.

### After a library release

The site follows a library release by itself:

1. Publishing the release starts the library's `regression.yml` on the tag (about 70 minutes).
2. This repository's workflow looks every hour for a library release newer than `/version.txt`.
   The library can also ask at once, with a `repository_dispatch` of type `library-release`
   (`client_payload.ref` = the tag), which needs a token with access to this repository there.
3. If there is no release `report-<tag>` here yet, the workflow takes the report from a
   successful regression run on the tag and the tag's commit, checks that every enabled case of
   both case lists is in it, and publishes it as `report-<tag>`.
4. It builds the site and deploys it.

Until there is a complete report, the site stays as it is: a release without a test report does not
replace a site that has one. The check says why in a notice and looks again an hour later. A
failed regression run therefore holds the release back until a run on the tag succeeds
(*Actions → regression → Run workflow* in the library, with the tag as the branch and `both`) or
a report is published by hand. Pre-releases are not deployed, and an older release does not
replace a newer one.

`EVENT=schedule python3 -I tools/release_watch.py plan` shows what the check would do now, and
changes nothing.

**A further test workflow or case list** is one more entry in `tools/library.json`: under `workflows`
its file, the name of its artifact, and each report folder in the artifact with the case list it must
cover. From then on a release waits for all of them, so add it when the release that brings the
workflow is due. Each list needs its own top package.

**Shared with the other library site.** `site.yml`, `release-check.yml`, `release_watch.py`,
`attach_report.py`, `import_report.py`, `selftest_release.py` and `selftest_report.py` are the same
files in [Requirements-site](https://github.com/MBILLC/Requirements-site), so a fix can be copied. What
differs is in `tools/library.json`.

**To hold it**, set the repository variable `AUTO_DEPLOY` to `false`: then neither the check nor the
dispatch publishes or deploys anything. Delete the variable to go on. It is not needed otherwise.

**The hourly check can stop.** GitHub disables scheduled workflows in a public repository after 60
days without activity in it. Then enable the workflow again under *Actions → release-check*. The
schedule has a workflow file of its own, so that `site.yml` stays enabled: the dispatch does not
depend on the schedule and is the safe way. Keep the library's token for it valid.

### By hand

*Actions → site → Run workflow* on `main` with **deploy** ticked, and optionally a library tag or
branch as **ref** (empty means the latest release). This deploys at once, also when `AUTO_DEPLOY` is
`false` and also without a test report. After a branch was deployed by hand, the
hourly check replaces it with the latest release as soon as that has a report.
