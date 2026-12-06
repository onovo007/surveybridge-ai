# Report-table extraction and verification

## Requested scope

The 6 December 2026 review covers all domains and all survey rounds across the DHS-covered SSA countries, including preliminary, mini-DHS, Key Indicators and final core survey reports. The refreshed catalog is a discovery snapshot, not proof that every country-led publication is indexed. Other publication types remain cataloged separately. Core report versions remain separate and are not counted as independent epidemiological observations.

## Implemented development workflow

Install the source checkout with `python -m pip install -e '.[dev,reports,analysis,tables]'`. The `tables` extra adds permissively licensed pdfplumber and pypdfium2. This is an additive development feature; the published beta tag does not acquire it automatically.

The report-download cap defaults to 20 MB. An operator can set `SURVEYBRIDGE_MAX_REPORT_BYTES` up to 100,000,000 for larger public reports; tool callers cannot choose arbitrary remote origins or remove the upper bound. The all-round audit used the 100 MB cap and a separate private workspace.

`surveybridge report-table-index URL` and MCP `surveybridge_index_report_tables` inspect every PDF page for text, table-heading candidates and domain keyword hints. `surveybridge report-tables URL --first-page 25 --strategy words` and MCP `surveybridge_extract_report_tables` extract explicit pages (one-based PDF page numbers, at most five per call). These tools preserve page coordinates, original text, source URL/hash/retrieval time and parser versions. Full candidate cells persist locally; MCP returns at most 200 cells and explicitly marks truncation.

The index's page-label field is PDF metadata, not a verified printed page number. Domain hints are multilingual keyword matches, not semantic classification or proof that a domain is present/absent. A report's table of contents, prose references, continuation pages and appendices can require manual inventory correction.

`lines` and `text` strategies propose grids. DHS multi-level headers can be fragmented by inferred columns; no header mapping is accepted automatically. `words` preserves numeric-bearing rows and exact word coordinates without inventing column semantics. These row groups are not reconstructed tables; prose, dates and questionnaire codes can also generate candidates. All-suppressed or single-value rows may require grid or manual extraction. A lack of detected candidates is never proof of no table.

## Verification states

1. Indexed: every page was inspected for text-layer discovery. This is not numerical table verification.
2. Extracted candidate: raw cell or numeric-row content with page and coordinate lineage is available.
3. Technical text agreement: pdfplumber and PDFium return the same normalized tokens from the same coordinates. Decimal punctuation, signs, repeated tokens and replacement characters are checked conservatively. This is two software parsers reading one source, not independent epidemiological corroboration.
4. Visual/layout review: check the rendered page, merged headers, row labels, continued tables, printed page number and footnotes.
5. Scientific interpretation: verify survey identity, source finality, caption year, population, geography, unit, denominator, ascertainment/recall and suppression/sample-size meaning. Only then can a cell be considered a reviewed report estimate, with reviewer attribution and source locators.

The new tools stop before scientific acceptance. Every returned candidate has `scientific_review_complete=false`, with null indicator ID, denominator and unit. No candidate is inserted into API observations or combined as a preferred estimate. Parentheses retain a review flag; suppression, non-applicability, unresolved markers, comma-decimal/thousands ambiguity and true zero remain distinct. Missing confidence intervals are never constructed.

Known source issues are versioned and matched to the exact PDF hash and affected pages. PR166 Table 13 (PDF page 31, printed page 29) names Nigeria DHS 2023–24 in its caption although the report identifies mini-DHS 2025–26. The original issue is retained. An additive resolution now verifies five feeding values against official final FR404 Table 11.10, whose caption explicitly identifies the 2025–26 Mini-DHS. Use that final source for those five values, not an automatic reassignment of preliminary candidates. No publisher erratum was observed. A later changed PDF does not inherit this review without hash-matched revalidation. See [OCR and final-source review](OCR_SCIENTIFIC_REVIEW.md).

Rotated/cropped pages are explicitly deferred when coordinate transforms are unsupported. Scanned/blank pages require classification and, for scanned tables, independently verified OCR. There is no credential request or access to restricted microdata.

## Source retention and reproducibility

The existing metadata/front-matter tool is unchanged. The optional extraction workflow retains hash-addressed source PDFs privately under the configured workspace's `report-tables/private-sources/` directory so repeated page extraction can reproduce the same bytes offline. This is a separate opt-in research workflow; full PDFs must not be committed or redistributed in public bundles. Refresh preserves earlier hash-addressed source versions. Stored source checksums are checked before reuse.

Do not overwrite earlier validated API bundles, reports or release evidence. Source PDF publication rights remain with their publishers. Exported candidate records retain source attribution and are not accepted research findings.

## All-round archive review

`scripts/review_report_archive.py --catalog-dir PATH --workspace PATH` builds a resumable all-round core-report manifest from country catalog checkpoints. It downloads/indexes serially, recording failed and pending reports and country totals. The optional `--extract-all` attempts grids page by page. `scripts/extract_report_archive.py --audit-dir PATH --workspace PATH` separately resumes offline numeric-row candidates from already indexed sources. Each page/report has a status; partial extraction never means no data.

Scientific acceptance must be recorded separately from process completion. An extraction marked `candidate_extraction_complete` means all pages were attempted by that candidate method, not that all tables or estimates were verified. Full country/round/domain verification cannot be claimed while scanned pages, unresolved semantics, source gaps or unreviewed cells remain.

The optional `scripts/extract_report_archive_native.py` audit uses an operator-provided Poppler `pdftotext` CLI plus PDFium. That external binary is not bundled into this Python package. Default archive checks compare complete page-level numeric multisets; the `--cell-check` option performs slower coordinate-level text checks. Page-level agreement is explicitly not cell alignment or population/column verification. XML-invalid source-layout controls are replaced with visible U+FFFD markers in a separate layout copy; original bytes/hashes are retained, and affected pages remain flagged. There is no digit repair or removal that could silently create a number. Local CPU-only sharding is optional and does not add network requests to DHS.

`scripts/summarize_report_table_review.py AUDIT_DIR` writes country and all-round CSV ledgers plus a filterable offline HTML dashboard. It distinguishes processing coverage from scientific acceptance. Six currently discovered core report records lack a canonical survey join and remain unresolved rather than receiving inferred IDs. Dynamic audit files belong in a separate review directory; do not present an in-progress dashboard as a completed scientific review.
