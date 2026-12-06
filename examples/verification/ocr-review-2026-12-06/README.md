# OCR and source-review evidence — 6 December 2026

This additive snapshot preserves earlier API and native-table audit evidence. It contains no full report PDFs, page images, full-page transcriptions, executable OCR binaries or private reviewer information.

- `ocr_integrity_verification.json`: all 697 selected pages, three source hashes, 1,394 verified render hashes and individual recovery-artifact hashes. Recognition candidates are not accepted estimates. Both model passes use Tesseract.
- `deferred_page_text_summary.json`: all 1,140 geometric deferrals received an orientation-independent text check; 1,074 numeric multisets agree and 66 differ. Cell alignment remains unresolved.
- `low_text_raster_summary.json`: all 5,216 pages flagged by PDFium's fewer-than-30-character rule received a 72-DPI content check; 3,164 rendered uniformly white and 2,052 contained visible content. This is not table recognition or proof of absence. The native Poppler ledger's 4,370 no-word count and PDFium's 4,439 zero-character count have different definitions and scope.
- `api_report_crosschecks.json`: actual API observations for four selected Nigeria feeding IDs and Togo's 1998 household-electricity example. Matching values do not erase population-wording differences or establish cross-round comparability. The report's five-of-eight food-group measure has no asserted API match.
- `new_tools_real_stdio.json`: successful real local MCP calls for OCR and reviewed final-report estimates against cached official PDFs, not new network retrievals.
- `local_engineering_checks.json`: final 97-test wheel-backed regression run and engineering checks.
- `preserved_api_scientific_audit.json`: the original 78 observations, regional 837 observations, 126 reconstructed projects and archived hashes remain intact; unrestricted regional comparisons remain blocked.
- `ledgers/`: all 42 country and 287 report statuses, with five explicitly reviewed FR404 values and no falsely certified complete report. The historical `pages_without_native_text` column is the original Poppler no-word status, excluding earlier coordinate deferrals; it is not the PDFium low-text threshold count.

The versioned package registry `src/surveybridge/data/report_review_resolutions_v1.json` holds the five FR404 feeding values, exact source hash, coordinates, definitions and PR166 publication history. The original PR166 issue record is retained. No publisher erratum or independent researcher acceptance is claimed. See `docs/OCR_SCIENTIFIC_REVIEW.md` for methods, source URLs and remaining review.
