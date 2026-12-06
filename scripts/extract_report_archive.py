"""Resume technical cell extraction from indexed PDFs. Scientific verification stays pending."""

import argparse
import csv
import json
from pathlib import Path

from surveybridge.config import Settings
from surveybridge.services.report_tables import ReportTableService
from surveybridge.utils.cache import atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--max-reports", type=int)
    parser.add_argument("--report-id")
    args = parser.parse_args()
    archive = json.loads(
        (args.audit_dir / "archive_review_checkpoint.json").read_text(encoding="utf-8")
    )
    checkpoint = args.audit_dir / "table_extraction_checkpoint.json"
    state = (
        json.loads(checkpoint.read_text(encoding="utf-8"))
        if checkpoint.exists()
        else {"reports": {}}
    )
    service = ReportTableService(Settings(workspace=args.workspace, offline=True))
    processed = 0
    try:
        for report in archive["reports"]:
            if report["status"] != "indexed" or (
                args.report_id and args.report_id != report["report_id"]
            ):
                continue
            task = report["task_id"]
            row = state["reports"].setdefault(
                task,
                {
                    "report_id": report["report_id"],
                    "country_ids": report["country_ids"],
                    "source": report["source"],
                    "pages": {},
                    "status": "pending",
                    "scientific_review_complete": False,
                },
            )
            if row["status"] == "candidate_extraction_complete":
                continue
            if args.max_reports is not None and processed >= args.max_reports:
                break
            try:
                index = service.index(report["source_url"]).data
                for page in index["pages"]:
                    number = page["pdf_page"]
                    if str(number) in row["pages"]:
                        continue
                    if page["ocr_status"] == "ocr_or_blank_review":
                        row["pages"][str(number)] = {
                            "status": "no_text_requires_review",
                            "cells": 0,
                        }
                    else:
                        result = service.extract(
                            report["source_url"], first_page=number, strategy="words"
                        )
                        row["pages"][str(number)] = {
                            "status": "candidate_rows_extracted",
                            "cells": result.data["cell_count"],
                            "artifact": result.data["artifact_path"],
                            "page_checks": result.data["page_checks"],
                        }
                    atomic_json(checkpoint, state)
                    if number % 50 == 0:
                        print(report["report_id"], number, "/", index["page_count"], flush=True)
                row["status"] = "candidate_extraction_complete"
                fields = [
                    "report_id",
                    "source_url",
                    "source_sha256",
                    "pdf_page",
                    "row_index",
                    "column_index",
                    "raw_text",
                    "value",
                    "value_status",
                    "text_verification",
                    "bbox_pdfplumber_top_origin",
                    "row_context",
                    "unit",
                    "denominator",
                    "indicator_id",
                    "scientific_review_complete",
                ]
                dest = args.audit_dir / "candidate-cells" / f"{task}.csv"
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    with dest.open("x", newline="", encoding="utf-8") as stream:
                        writer = csv.DictWriter(stream, fieldnames=fields)
                        writer.writeheader()
                        for number, result in row["pages"].items():
                            if not result.get("artifact"):
                                continue
                            material = json.loads(
                                Path(result["artifact"]).read_text(encoding="utf-8")
                            )
                            for table in material["tables"]:
                                for cell in table["cells"]:
                                    entry = {k: cell.get(k) for k in fields}
                                    entry.update(
                                        report_id=report["report_id"],
                                        source_url=report["source_url"],
                                        source_sha256=row["source"]["sha256"],
                                        pdf_page=number,
                                        bbox_pdfplumber_top_origin=json.dumps(
                                            cell["bbox_pdfplumber_top_origin"]
                                        ),
                                    )
                                    writer.writerow(entry)
                row["candidate_csv"] = str(dest)
            except Exception as exc:
                row.update(status="failed", error_type=type(exc).__name__, error=str(exc))
            processed += 1
            atomic_json(checkpoint, state)
            print("EXTRACT", report["report_id"], row["status"], len(row["pages"]), flush=True)
    finally:
        atomic_json(checkpoint, state)
        service.close()


if __name__ == "__main__":
    main()
