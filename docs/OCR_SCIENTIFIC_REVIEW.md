# OCR recovery and final-source verification — 6 December 2026

## Scope and acceptance

The archive inventory covers 42 DHS-covered SSA countries, 276 survey records and 287 core reports containing 109,095 pages. The completed native-text audit produced candidates rather than accepted observations. It recorded 1,140 coordinate-deferred pages, 682 encoding-flagged pages and 4,370 pages with no words in its Poppler audit path. That last count excludes pages deferred before text checking. A separate PDFium index identifies **4,439 zero-character pages** and **5,216 pages with fewer than 30 stripped native-text characters**. These are different parser/scope measures, not interchangeable estimates of scan coverage. They include blank pages, images, scans and sparse text and do not establish missing indicators. Whole-report scientific acceptance remains incomplete.

The three reports with no native numerical candidates are Togo FR101 (312 pages), Guinea FR166 (297 pages) and Mali FR02 (88 pages). FR02 is a youth reproductive-health baseline in five regions, not a nationally representative DHS estimate source. The checkpointed two-pass OCR recovery completed all **697 pages**, with no failed page tasks. The integrity check verified source hashes, **1,394 render hashes** and page/word lineage. It retained **257,792 primary-pass words**, including **70,415 disagreements or unmatched words**; **187,377** agreed with the second model. Twenty-one pages yielded no recognized words and appeared blank in a rendered contact-sheet review; zero recognized words alone is not a blank-page test. These counts describe recognition, not recovered-table completeness or accepted estimates.

The separate check of all **1,140 coordinate-deferred pages** found matching numeric multisets on **1,074** and differing multisets on **66**; five pages carried replacement-character damage. This orientation-independent text check does not repair cell coordinates or establish row/column semantics. The original geometric deferrals remain open. Sanitized integrity results and 42-country/287-report status ledgers are under `examples/verification/ocr-review-2026-12-06/`.

All **5,216 low-text PDFium pages** also received a bounded 72-DPI raster-content check: **3,164 rendered uniformly white**, and **2,052 contained nonwhite content**. Uniform white at one rendering resolution is not proof of absent source data. Visible content can be a cover, map, graph, sparse text, scanned table or scan noise; it is not automatically a numerical table. Report/page ledgers preserve the need for content classification. OCR completion for the three selected reports does not imply that every image elsewhere in the archive has been transcribed.

## Optional local OCR

Install `python -m pip install -e '.[tables,ocr]'`. `tesserocr` needs a compatible Tesseract installation or supported platform wheel. On the verified Windows environment, tesserocr 2.13.0 includes Tesseract 5.5.4. Installation on other platforms may require their Tesseract development libraries; cross-platform OCR execution has not been certified.

Obtain language models from the official [fast](https://github.com/tesseract-ocr/tessdata_fast) and [best](https://github.com/tesseract-ocr/tessdata_best) repositories. Set `SURVEYBRIDGE_OCR_MODELS_ROOT` to an absolute directory containing `fast/fra.traineddata` and `best/fra.traineddata` for French. Supported language codes are `fra`, `eng` and `por`; each requires both matching files. The service records actual model hashes and does not download executables or models through MCP.

Verified French model SHA-256 values for this run:

| Family | SHA-256 |
|---|---|
| fast | ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca |
| best | 907743d98915c91a3906dfbf6e48b97598346698fe53aaa797e1a064ffcac913 |

Run `surveybridge report-ocr URL --first-page 40` or MCP `surveybridge_recover_report_ocr`. At most three pages are processed per call, using 300/350-DPI passes. Full words, render coordinates, scores, model/source hashes and disagreements persist privately; the MCP preview is bounded. Both passes use Tesseract, so agreement is correlated recognition evidence, not scientific confirmation. Scores are uncalibrated OCR scores, never confidence intervals. No character or decimal repair is performed.

For the reproducible archive job, use `scripts/recover_scanned_reports.py` with the archive manifest, private workspace, models directory and a new output directory. It checkpoints each page, supports resumption and uses at most four local worker processes. Original PDFs and validated API exports remain unchanged. Do not redistribute private source PDFs, full-page text or render archives in the public repository.

## Nigeria PR166 resolution

PR166 Table 13, PDF page 31 (printed 29), carries a 2023–24 caption despite the report's 2025–26 Mini-DHS identity. The original PDF hash and issue remain preserved. The official final report [FR404](https://dhsprogram.com/pubs/pdf/FR404/FR404.pdf), Table 11.10, PDF page 277 (printed 241), explicitly identifies Nigeria Mini-DHS 2025–26 and confirms all five selected values and displayed denominators. Its [official publication record](https://dhsprogram.com/publications/publication-FR404-DHS-Final-Reports.cfm) gives November 2026 and survey number 636, NG2025DHS.

| Measure | Percent | Displayed denominator |
|---|---:|---:|
| Early initiation within one hour | 47.3 | 6,786 |
| Exclusive breastfeeding, age 0–5 months | 34.2 | 1,840 |
| Minimum dietary diversity, age 6–23 months | 17.9 | 4,347 |
| Sweet beverages, age 6–23 months | 52.9 | 4,347 |
| Selected unhealthy foods, age 6–23 months | 31.8 | 4,347 |

Population and previous-day definitions are retained per measure in the packaged review registry. Displayed denominators are not relabelled as unweighted sample sizes. No confidence intervals are supplied or invented. Earlier PR157/FR395 tables contain different values (35.5, 28.8, 12.4, 41.2 and 23.7), supporting separation of rounds. PR157 was not found in the currently checked catalog listings; its canonical survey join is deliberately unasserted. Historical discovery is therefore not claimed exhaustive.

Use `surveybridge reviewed-report-estimates URL` or MCP `surveybridge_get_reviewed_report_estimates` for registered values. The service verifies current cached or refreshed PDF bytes against the registered SHA-256 and refuses changed sources. A PR166 request explicitly returns FR404-sourced values, never rewritten PR166 values or API observations. This resolves use of these five estimates through final-source evidence; it is not a publisher erratum, an inference that every preliminary table is superseded, or certification of cross-round comparability.

Fresh API requests on 6 December also returned four matching NG2025DHS values and weighted denominators: CN_BRFI_C_1HR (47.3; 6,786), CN_BFSS_C_EBF (34.2; 1,840), CN_EFUF_C_SWE (52.9; 4,347) and CN_EFUF_C_UNH (31.8; 4,347). Actual API unweighted counts are respectively 6,411, 1,697, 4,151 and 4,151, demonstrating why displayed weighted denominators must not be called sample sizes. This availability statement is scoped to those four queried IDs. No verified API match is asserted for the report's minimum-diversity measure; older four-food-group indicators must not substitute for its five-of-eight definition.

Value agreement does not establish identical definitions. In particular the early-initiation API catalog specifies **last-born children**, whereas FR404's summary denominator says **children born in the preceding two years, living or dead**. The exclusive-breastfeeding API catalog also has less detailed population wording than the report summary. These differences remain visible; the reviewed-report registry deliberately does not assign API IDs automatically. API observations and report estimates remain separate source records, not independent surveys or pooled estimates.

## Source checks and remaining review

Togo FR101 Table 2.7, PDF page 40, visually shows national household electricity of 15.3%. Official API indicator HC_ELEC_H_ELC for TG1998DHS also returns 15.3 with displayed denominator 7,517. OCR variants include decimal and O/0 disagreements and remain unaccepted until image review. The household measure must not be confused with the population-electricity indicator.

Guinea FR166 Table 2.6 distinguishes weighted and unweighted age distributions (for example women 15–19: 18.8% versus 15.7%). Mali FR02 Table 5.2 contains local-circle youth estimates, not national all-women estimates. These checks expose material interpretation risks; they do not certify every table in those reports.

Final researcher acceptance requires documented review of populations, definitions, table structure, geography, weighting, suppression and version history. Archive processing, parser agreement, OCR agreement and passing software tests do not substitute for that acceptance. Keep PR #1 in draft while these requirements remain unmet.
