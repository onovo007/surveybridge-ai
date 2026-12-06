# SurveyBridge AI v0.1

**Quantium Insights LLC · public DHS aggregate research for Python, Codex and Claude Code**

The `feat/ssa-coverage` development branch adds UN M49 SSA coverage, publication-first discovery (including reports absent from the aggregate API), optional PDF metadata verification, and checkpointed regional exports. See the [SSA/publication guide](docs/SSA_PUBLICATIONS_GUIDE.md). The original beta tag and four-country outputs remain unchanged; this extension is not a final release.

Read the [concept note with verified CI results](docs/SurveyBridge_AI_Concept_Note_CI_Verified_2026-11-02.docx) for goals, architecture, use cases and the proposed adoption plan, and the [scientific release review](docs/SCIENTIFIC_RELEASE_REVIEW.md) for the verified scope and comparison restrictions. The earlier concept note is preserved alongside this revision.

Discover official country, survey and indicator metadata; retrieve public aggregated DHS estimates; flag comparison risks; export auditable CSV, JSON, Excel and executable notebooks. The released beta exposes seven MCP tools; this development checkout exposes fifteen through the official Python MCP SDK, including report-table candidates, optional OCR recovery and explicitly reviewed report estimates. No AI API key is required by this package.

The [report-table review workflow](docs/REPORT_TABLE_REVIEW.md) indexes every PDF page and extracts source-located candidates with technical parser checks. Install the `tables` extra to use it. Candidates require visual and scientific review before use as estimates; successful parsing is not a claim that every country, survey round or domain is verified.

See the [OCR and Nigeria final-source review](docs/OCR_SCIENTIFIC_REVIEW.md) for installation, recognition safeguards and the five FR404 estimates that resolve PR166's survey-caption ambiguity for those measures. External researcher acceptance remains outstanding.

Status: **tested beta**, distributed through [GitHub](https://github.com/onovo007/surveybridge-ai). See [the build report](docs/BUILD_REPORT.md) for executed checks and remaining release gates. A 14-day sprint is a development target; external beta testing and cross-platform validation are not assumed complete.

Public source installation:

```sh
python -m pip install "git+https://github.com/onovo007/surveybridge-ai.git@v0.1.0-beta.1"
```

Git is required for this command. Prebuilt wheels are available from the [beta release](https://github.com/onovo007/surveybridge-ai/releases/tag/v0.1.0-beta.1).

## Install from this checkout

Python 3.11+ required. Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\surveybridge.exe healthcheck
```

macOS/Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/surveybridge healthcheck
```

For a built wheel, use `python -m pip install /path/to/surveybridge_ai-0.1.0-py3-none-any.whl`. This does not require PyPI publication of SurveyBridge; dependencies require internet or a prepared wheelhouse. See [installation and MCP registration](docs/INSTALLATION.md), including absolute executable paths and skills.

## Research workflow

```sh
surveybridge countries --query Nigeria
surveybridge surveys NG,KE,UG,TZ
surveybridge indicators "DPT 3"
surveybridge series CH_VACC_C_DP3 NG,KE,UG,TZ
surveybridge assess PROJECT_ID_FROM_SERIES
surveybridge export PROJECT_ID_FROM_SERIES my-study
```

`series` returns a persistent project ID. An optional `--project-id` adds another indicator to a new immutable snapshot with matching country/year/breakdown scope. `--from-year`, `--to-year`, and `--breakdown national|subnational|background|all` are supported. Search is token-based over the full cached official catalog; aliases such as “DTP3” may need the catalog wording “DPT 3”.

Exports are restricted to a new directory under `SURVEYBRIDGE_OUTPUT_ROOT` (default `./outputs`). Existing outputs are never silently overwritten. Set `SURVEYBRIDGE_WORKSPACE` to an absolute path for persistent cache/projects when launching from an agent host. `SURVEYBRIDGE_OFFLINE=1` uses exact cached queries, retaining original retrieval dates.

## MCP tools

| Tool | Purpose |
|---|---|
| `surveybridge_healthcheck` | Local version/configuration; does not claim remote availability |
| `surveybridge_list_countries` | Official DHS IDs and country metadata |
| `surveybridge_list_surveys` | Completed rounds, survey types and fieldwork dates |
| `surveybridge_search_indicators` | Exact IDs, definitions, units and denominators |
| `surveybridge_get_indicator_series` | Source-traceable observations and persistent project ID |
| `surveybridge_assess_comparability` | Metadata-based block/caution checks |
| `surveybridge_export_project` | Documented local CSV/JSON/XLSX/notebook bundle |
| `surveybridge_list_publications` | SSA/country official report catalogs, latest known dates and source gaps (development extension) |
| `surveybridge_get_report_metadata` | Official metadata/link verification and optional bounded PDF front-matter check |
| `surveybridge_run_regional_project` | Explicit-indicator country batches with persistent checkpoint/resume |
| `surveybridge_export_regional_project` | Separate SSA coverage, publication, lineage and reproducibility bundle |
| `surveybridge_index_report_tables` | Private source-hashed all-page text inventory and table hints |
| `surveybridge_extract_report_tables` | Bounded page/cell candidates; no automatic scientific acceptance |
| `surveybridge_recover_report_ocr` | Optional two-model OCR candidates with retained disagreements |
| `surveybridge_get_reviewed_report_estimates` | Explicitly curated, hash-matched final-source values and review limits |

Every successful application response follows `{status,data,warnings,source,truncated,pagination}`. SDK input-schema errors follow MCP's protocol error contract. The series response contains at most 500 rows; the project and export contain all retrieved rows. Queries exceeding the bounded page budget fail instead of silently saving partial data.

## Scientific interpretation

The package preserves nulls, zeros, survey labels, fieldwork periods, indicator definitions, units, disaggregation, source denominators, original rows and response bytes. It does not fabricate confidence intervals, interpolate annual observations, estimate from microdata or infer causality. A common catalog ID does not establish survey-specific equivalence. Blocks prevent automated equivalent-series interpretation; blocked extracts remain exportable for source review, with warnings.

The [four-country demonstration](examples/four_country_immunization.md) contains **78 retrieved observations**, three separate indicators and complete outputs. It reproduces normalization offline from original responses and verifies every archived record. Latest survey rounds differ by country; they do not support a contemporaneous ranking. Publication requires review of original survey reports, particularly the possible 12–23 versus 24–35 month denominator.

## Develop and verify

```sh
python -m pytest -q
python -m ruff check src tests scripts
python -m ruff format --check src tests scripts
python scripts/sync_skills.py --check
python -m build
```

Tests run without DHS connectivity. HTTP mocks test failures and paging; archived DHS responses support regression tests; an SDK client starts the real stdio server and exercises the original seven and four additional tools offline. The [active CI workflow](ci/README.md) passed all nine Windows/macOS/Linux and Python 3.11–3.13 combinations on 2 November 2026, with 59 tests per job, integrity audits and distribution builds. See the [successful PR run](https://github.com/onovo007/surveybridge-ai/actions/runs/41405197815). Native Codex and Claude natural-language metadata workflows are verified; independent researcher acceptance remains a separate final release requirement.

See [API verification](docs/API_VERIFICATION.md), [engineering decisions](docs/DECISIONS.md), [data-access policy](DATA_ACCESS_POLICY.md), [acceptance tests](ACCEPTANCE_TESTS.md), [release notes](docs/RELEASE_NOTES.md), and [v0.2 roadmap](docs/ROADMAP.md).

## Attribution and license

The DHS Program Indicator Data API, The Demographic and Health Surveys (DHS) Program. ICF. Originally funded by the United States Agency for International Development (USAID). Available from [api.dhsprogram.com](https://api.dhsprogram.com/). Access dates are recorded in each bundle's provenance manifest.

SurveyBridge AI is independent of The DHS Program. Original SurveyBridge code is MIT licensed. Source data and official documentation retain their own terms; see [LICENSE](LICENSE). Restricted individual-level DHS datasets are outside v0.1.
