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
| `tools/selftest_report.py` | tests the two scripts above on synthetic bundles (run in CI) |
| `.github/workflows/site.yml` | builds on push and pull request; deploys on a manual run with `deploy`, a library-release dispatch, or a new library release (daily check, with `AUTO_DEPLOY`) |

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
  `import_report.py` refuses a bundle that contains local paths. The default engine is Modelon
  Impact: run the library's case lists (`IndustrialControlSystems/Resources/regression_cases.yaml`,
  `Tests/Resources/regression_cases.yaml`) with ModCheck by hand on the release's tag (the
  Impact server needs an interactive login, so CI cannot), then publish the `HtmlReports` folder
  with `tools/attach_report.py --bundle <HtmlReports> --tag <tag>`, which removes local paths
  from the public zip first (`--dry-run` checks and zips only).
* **Credibility report.** The executed notebooks
  `Resources/Notebooks/*_Credibility_Part<N>.ipynb` of the library checkout, joined into one page by
  `import_credibility.py`: text and displayed results, without the code. It refuses notebooks with
  errors, unexecuted cells or local paths. A release without the notebooks is built without the report,
  and the home page then does not link it.
  Impact: on the release's tag, run each case list by itself with ModCheck's defaults, so each
  library's report goes to its own `Resources/HtmlReports/` and is checked against its own
  `ReferenceResults/` (the Impact server needs an interactive login, so CI cannot):

  ```sh
  # in ModCheck's Resources folder; LIB is the library checkout at the tag
  python ModCheck/regression_testing.py --config $LIB/IndustrialControlSystems/Resources/regression_cases.yaml
  python ModCheck/regression_testing.py --config $LIB/Tests/Resources/regression_cases.yaml
  # in this repository
  tools/attach_report.py --tag <tag> --bundle $LIB/IndustrialControlSystems/Resources/HtmlReports \
                                     --bundle $LIB/Tests/Resources/HtmlReports
  ```

  `attach_report.py` removes local paths from the public zip first (`--dry-run` checks and
  zips only). `tools/selftest_report.py` tests both scripts on synthetic bundles; CI runs it.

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

A deployment happens only

* by hand: *Actions → site → Run workflow* on `main` with **deploy** ticked (and optionally a
  library tag or branch as **ref**; empty means the latest release);
* on a `repository_dispatch` of type `library-release` (`client_payload.ref` = the tag), which
  needs a token with access to this repository in the sending repository; or
* by the daily check (05:17 UTC), when the library's latest release differs from
  `/version.txt` and the repository variable `AUTO_DEPLOY` is `true`. Without the variable the
  check only reports a notice.
