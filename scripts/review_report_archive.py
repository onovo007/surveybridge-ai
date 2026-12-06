"""Explicit live, resumable all-round report audit. No scientific acceptance is inferred."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from surveybridge.config import Settings
from surveybridge.services.report_tables import ReportTableService
from surveybridge.utils.cache import atomic_json, canonical, digest


def build_manifest(catalog_dir):
    reports, countries = {}, {}
    for path in sorted(catalog_dir.glob("catalog-??.json")):
        catalog = json.loads(path.read_text(encoding="utf-8"))
        cid = path.stem.removeprefix("catalog-")
        countries[cid] = catalog["data"]["source_completeness"]
        for row in catalog["data"]["publications"]:
            if not any(
                x in (row.get("report_type") or "").casefold()
                for x in ("final", "preliminary", "key indicator", "interim")
            ):
                continue
            key = digest(
                canonical([row.get("report_id"), row.get("source_url"), row.get("catalog_url")])
            )
            if key in reports:
                reports[key]["country_ids"] = sorted(set(reports[key]["country_ids"] + [cid]))
                continue
            reports[key] = {
                "task_id": key,
                "country_ids": [cid],
                "report_id": row.get("report_id"),
                "survey_id": row.get("survey_id"),
                "survey_year": row.get("survey_year"),
                "report_type": row.get("report_type"),
                "title": row.get("title"),
                "publication_date": row.get("publication_date"),
                "source_url": row.get("source_url"),
                "catalog_url": row.get("catalog_url"),
                "source_history": row.get("source_history"),
                "status": "pending",
                "scientific_review_complete": False,
            }
    ordered = sorted(
        reports.values(),
        key=lambda r: (
            r["report_id"] != "PR166",
            -(r.get("survey_year") or 0),
            r.get("report_id") or "",
        ),
    )
    return {
        "scope": "All cataloged SSA core survey final/preliminary/KIR reports, all domains and rounds",
        "country_catalog_checks": countries,
        "reports": ordered,
        "limitations": [
            "Country-led reports not indexed by checked official sources may be absent",
            "Table detection and parser agreement are not scientific validation",
            "Other publication types are outside the core survey-report extraction scope",
        ],
    }


def summaries(manifest, output):
    rows = []
    for cid, check in manifest["country_catalog_checks"].items():
        reports = [r for r in manifest["reports"] if cid in r["country_ids"]]
        counts = Counter(r["status"] for r in reports)
        rows.append(
            {
                "country_id": cid,
                "core_report_records": len(reports),
                "catalog_complete_relative_to_checked_sources": check["official_web_scan_complete"],
                "indexed": counts["indexed"],
                "failed": counts["failed"],
                "pending": counts["pending"],
                "pdf_pages_indexed": sum(r.get("page_count", 0) for r in reports),
                "candidate_heading_pages": sum(
                    r.get("candidate_heading_pages", 0) for r in reports
                ),
                "extraction_pages_completed": sum(
                    r.get("extraction_pages_completed", 0) for r in reports
                ),
                "scientifically_verified_reports": 0,
            }
        )
    with (output / "country_review_status.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--extract-all", action="store_true")
    parser.add_argument("--max-reports", type=int)
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    output = args.catalog_dir
    checkpoint = output / "archive_review_checkpoint.json"
    manifest = (
        json.loads(checkpoint.read_text(encoding="utf-8"))
        if checkpoint.exists()
        else build_manifest(output)
    )
    settings = Settings(
        workspace=args.workspace, max_report_bytes=100_000_000, max_web_requests=2000, retries=2
    )
    service = ReportTableService(settings)
    processed = 0
    try:
        for record in manifest["reports"]:
            if record["status"] == "failed" and not args.retry_failed:
                continue
            if record["status"] == "indexed" and (
                not args.extract_all or record.get("extraction_complete")
            ):
                continue
            if args.max_reports is not None and processed >= args.max_reports:
                break
            try:
                result = service.index(record["source_url"])
                index = result.data
                record.update(
                    {
                        "status": "indexed",
                        "source": index["source"],
                        "page_count": index["page_count"],
                        "candidate_heading_pages": sum(
                            p["table_candidate"] for p in index["pages"]
                        ),
                        "pages_without_text": sum(
                            p["ocr_status"] == "ocr_or_blank_review" for p in index["pages"]
                        ),
                    }
                )
                atomic_json(output / "page-indexes" / f"{record['task_id']}.json", index)
                if args.extract_all:
                    done = record.setdefault("extracted_pages", [])
                    for page in index["pages"]:
                        number = page["pdf_page"]
                        if number in done:
                            continue
                        if page["ocr_status"] == "ocr_or_blank_review":
                            record.setdefault("unresolved_pages", []).append(number)
                            done.append(number)
                            continue
                        extracted = service.extract(record["source_url"], first_page=number)
                        if not extracted.data["table_count"]:
                            extracted = service.extract(
                                record["source_url"], first_page=number, strategy="text"
                            )
                        record.setdefault("extraction_artifacts", []).append(
                            extracted.data["artifact_path"]
                        )
                        record["candidate_cells"] = (
                            record.get("candidate_cells", 0) + extracted.data["cell_count"]
                        )
                        done.append(number)
                        record["extraction_pages_completed"] = len(done)
                        atomic_json(checkpoint, manifest)
                    record["extraction_complete"] = True
            except Exception as exc:
                record.update(
                    {"status": "failed", "error_type": type(exc).__name__, "error": str(exc)}
                )
            processed += 1
            atomic_json(checkpoint, manifest)
            summaries(manifest, output)
            print(
                processed,
                record["country_ids"],
                record["report_id"],
                record["status"],
                record.get("page_count"),
                record.get("error", ""),
                flush=True,
            )
    finally:
        service.close()
        atomic_json(checkpoint, manifest)
        summaries(manifest, output)
    print(json.dumps(dict(Counter(r["status"] for r in manifest["reports"])), indent=2))


if __name__ == "__main__":
    main()
