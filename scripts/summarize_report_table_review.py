"""Readable all-country review ledger without implying scientific acceptance."""

import argparse
import csv
import html
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from surveybridge.utils.cache import atomic_json, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit_dir", type=Path)
    args = parser.parse_args()
    root = args.audit_dir
    manifest = json.loads((root / "archive_review_checkpoint.json").read_text(encoding="utf-8"))
    source = root / "native_extraction_checkpoint.json"
    extraction = (
        json.loads(source.read_text(encoding="utf-8"))["reports"] if source.exists() else {}
    )
    for part in root.glob("native_extraction_checkpoint-part*.json"):
        for key, value in json.loads(part.read_text(encoding="utf-8"))["reports"].items():
            if (
                key not in extraction
                or value["status"] != "failed"
                or extraction[key]["status"] == "failed"
            ):
                extraction[key] = value
    selection = json.loads((root / "selection.json").read_text(encoding="utf-8"))
    names = {c["id"]: c["name"] for c in selection["countries"]}
    quality_file = root / "encoding_quality_supplement.json"
    quality = json.loads(quality_file.read_text(encoding="utf-8")) if quality_file.exists() else {}
    reports, countries = [], []
    for r in manifest["reports"]:
        x = extraction.get(r["task_id"], {})
        checks = x.get("page_checks", [])
        supplemental = quality.get(r["task_id"])
        if supplemental:
            if supplemental["source_sha256"] != r.get("source", {}).get("sha256"):
                raise ValueError("Supplementary quality source hash does not match the report")
            checks = [
                dict(p, **{k: v for k, v in q.items() if k != "pdf_page"})
                for p, q in zip(checks, supplemental["pages"], strict=True)
            ]
        counts = x.get("counts", {})
        item = {
            "country_ids": ",".join(r["country_ids"]),
            "report_id": r["report_id"],
            "survey_id": r["survey_id"],
            "survey_year": r["survey_year"],
            "report_type": r["report_type"],
            "publication_date": r["publication_date"],
            "source_url": r["source_url"],
            "source_sha256": r.get("source", {}).get("sha256"),
            "pdf_pages": r.get("page_count"),
            "index_status": r["status"],
            "table_heading_candidate_pages": r.get("candidate_heading_pages"),
            "pages_without_text_or_blank": r.get("pages_without_text"),
            "candidate_audit_status": x.get("status", "pending"),
            "candidate_cells": counts.get("candidate_cells", 0),
            "exact_cell_text_agreements": counts.get("TWO_PARSER_TEXT_AGREEMENT", 0),
            "page_multiset_only_cells": counts.get(
                "PAGE_NUMERIC_MULTISET_AGREEMENT_NOT_CELL_ALIGNMENT", 0
            ),
            "parser_disagreements": counts.get("PARSER_DISAGREEMENT_REQUIRES_REVIEW", 0)
            + counts.get("PARSER_PAGE_DISAGREEMENT_REQUIRES_REVIEW", 0),
            "encoding_flagged_candidate_cells": counts.get(
                "PAGE_ENCODING_DAMAGE_REQUIRES_REVIEW", 0
            ),
            "encoding_flagged_pages": sum(p.get("encoding_damage_detected", False) for p in checks),
            "encoding_profile_not_recorded_pages": sum(
                "encoding_damage_detected" not in p for p in checks
            ),
            "coordinate_deferred_pages": sum(
                p["status"] == "coordinate_transform_requires_review"
                for p in x.get("page_checks", [])
            ),
            "pages_without_native_text": sum(
                p["status"] == "no_text_ocr_or_blank_review" for p in x.get("page_checks", [])
            ),
            "scientific_review_complete": False,
            "finding": "Table 13 caption year needs authoritative clarification"
            if r["report_id"] == "PR166"
            else "Scanned youth reproductive-health study in five Mali regions; no national DHS mapping; OCR/manual extraction needed"
            if r["report_id"] == "FR02"
            else "Scanned report; OCR/manual extraction required; zero candidates is not absence of indicators"
            if r["report_id"] in {"FR101", "FR166"}
            else "Semantic and visual review pending",
            "candidate_file": x.get("candidate_csv_gz", ""),
            "source_error": r.get("error", ""),
            "candidate_error": x.get("error", ""),
        }
        reports.append(item)
    for cid, check in manifest["country_catalog_checks"].items():
        group = [r for r in reports if cid in r["country_ids"].split(",")]
        countries.append(
            {
                "country_id": cid,
                "country_name": names.get(cid),
                "core_reports": len(group),
                "indexed_reports": sum(r["index_status"] == "indexed" for r in group),
                "index_failed": sum(r["index_status"] == "failed" for r in group),
                "index_pending": sum(r["index_status"] == "pending" for r in group),
                "pdf_pages_indexed": sum(r["pdf_pages"] or 0 for r in group),
                "reports_with_candidate_audit": sum(
                    r["candidate_audit_status"] == "numeric_row_candidate_audit_complete"
                    for r in group
                ),
                "candidate_cells": sum(r["candidate_cells"] for r in group),
                "encoding_flagged_pages": sum(r["encoding_flagged_pages"] for r in group),
                "coordinate_deferred_pages": sum(r["coordinate_deferred_pages"] for r in group),
                "pages_without_native_text": sum(r["pages_without_native_text"] for r in group),
                "scientifically_verified_reports": 0,
                "catalog_complete_relative_to_checked_sources": check["official_web_scan_complete"],
            }
        )
    for name, rows in [
        ("country_extraction_review.csv", countries),
        ("all_round_report_review.csv", reports),
    ]:
        with (root / name).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    summary = {
        "updated_utc": datetime.now(UTC).isoformat(),
        "countries": len(countries),
        "surveys_in_discovery": len(selection["surveys"]),
        "core_report_records": len(reports),
        "index_status_counts": dict(Counter(r["index_status"] for r in reports)),
        "candidate_audit_status_counts": dict(
            Counter(r["candidate_audit_status"] for r in reports)
        ),
        "pdf_pages_indexed": sum(r["pdf_pages"] or 0 for r in reports),
        "candidate_cells": sum(r["candidate_cells"] for r in reports),
        "encoding_flagged_pages": sum(r["encoding_flagged_pages"] for r in reports),
        "encoding_profile_not_recorded_pages": sum(
            r["encoding_profile_not_recorded_pages"] for r in reports
        ),
        "coordinate_deferred_pages": sum(r["coordinate_deferred_pages"] for r in reports),
        "pages_without_native_text": sum(r["pages_without_native_text"] for r in reports),
        "scientifically_verified_reports": 0,
        "limitations": [
            "Numeric rows are not a complete reconstructed table/indicator inventory",
            "Page multiset agreement does not verify cell alignment or definitions",
            "All report candidates require semantic review; no API observations changed",
            "Earlier trial failures due to missing local extractor remain in attempt history",
        ],
    }
    atomic_json(root / "review_progress.json", summary)

    def table(rows, fields):
        heading = "".join("<th>" + html.escape(f.replace("_", " ")) + "</th>" for f in fields)
        body = "".join(
            "<tr>"
            + "".join(
                "<td>"
                + html.escape(str(row.get(f, "") if row.get(f) is not None else ""))
                + "</td>"
                for f in fields
            )
            + "</tr>"
            for row in rows
        )
        return "<table><thead><tr>" + heading + "</tr></thead><tbody>" + body + "</tbody></table>"

    report_fields = [
        "country_ids",
        "report_id",
        "survey_id",
        "survey_year",
        "report_type",
        "pdf_pages",
        "index_status",
        "candidate_audit_status",
        "candidate_cells",
        "parser_disagreements",
        "finding",
        "source_url",
    ]
    country_fields = [
        "country_name",
        "country_id",
        "core_reports",
        "indexed_reports",
        "pdf_pages_indexed",
        "reports_with_candidate_audit",
        "candidate_cells",
        "scientifically_verified_reports",
    ]
    document = """<!doctype html><html lang="en"><meta charset="utf-8"><title>SurveyBridge report review</title>
<style>body{font:16px system-ui;margin:2rem;color:#173346}h1,h2{color:#12364b}table{border-collapse:collapse;width:100%;font-size:13px}th,td{border:1px solid #ccd6dc;padding:8px;text-align:left;vertical-align:top}th{background:#eef4f6;position:sticky;top:0}tr:nth-child(even){background:#f8fafb}.scroll{overflow:auto;max-height:70vh}input{padding:10px;width:80%;margin:12px 0}p{max-width:90ch;line-height:1.5}</style>
<h1>SurveyBridge all-country report review</h1><p>All domains and all cataloged survey rounds. This ledger separates source indexing, numerical candidate extraction and scientific verification. No report is certified scientifically complete. Counts describe source-processing coverage, not population health.</p>"""
    document += (
        "<p>Updated "
        + html.escape(summary["updated_utc"])
        + '</p><h2>Country coverage</h2><div class="scroll">'
        + table(countries, country_fields)
        + "</div>"
    )
    document += (
        '<h2>All report rounds</h2><label for="filter">Filter country code, report, survey or status</label><input id="filter" placeholder="For example NG, PR166, or pending"><div id="reports" class="scroll">'
        + table(reports, report_fields)
        + "</div>"
    )
    document += """<script>document.getElementById('filter').addEventListener('input',function(){const q=this.value.toLowerCase();document.querySelectorAll('#reports tbody tr').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q))})</script></html>"""
    (root / "review_dashboard.html").write_text(document, encoding="utf-8")
    manifest_files = [
        "country_extraction_review.csv",
        "all_round_report_review.csv",
        "review_progress.json",
        "review_dashboard.html",
    ]
    atomic_json(
        root / "review_summary_checksums.json",
        {p: digest((root / p).read_bytes()) for p in manifest_files},
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
