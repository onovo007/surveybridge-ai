"""Recheck private sources and candidate exports; never infer scientific acceptance."""

import argparse
import csv
import gzip
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from surveybridge.utils.cache import atomic_json, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    root = args.audit_dir
    manifest = json.loads((root / "archive_review_checkpoint.json").read_text(encoding="utf-8"))
    completed = {}
    for path in [
        root / "native_extraction_checkpoint.json",
        *root.glob("native_extraction_checkpoint-part*.json"),
    ]:
        for task, row in json.loads(path.read_text(encoding="utf-8"))["reports"].items():
            if row["status"] == "numeric_row_candidate_audit_complete":
                completed[task] = row
    if set(completed) != {r["task_id"] for r in manifest["reports"]}:
        raise ValueError("Not every core report has a completed candidate audit")
    totals = Counter()
    for number, report in enumerate(manifest["reports"], 1):
        task = report["task_id"]
        data = completed[task]
        sha = report["source"]["sha256"]
        pdf = args.workspace / "report-tables/private-sources" / f"{sha}.pdf"
        if digest(pdf.read_bytes()) != sha:
            raise ValueError(f"Source PDF checksum mismatch: {report['report_id']}")
        if data["source"]["sha256"] != sha or data["pdf_pages"] != report["page_count"]:
            raise ValueError("Source/page lineage mismatch")
        candidate = Path(data["candidate_csv_gz"])
        if digest(candidate.read_bytes()) != data["candidate_csv_gz_sha256"]:
            raise ValueError("Candidate export checksum mismatch")
        rows = 0
        with gzip.open(candidate, "rt", encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                rows += 1
                if row["source_sha256"] != sha or row["report_id"] != report["report_id"]:
                    raise ValueError("Candidate source identity mismatch")
                if row["scientific_review_complete"] != "False" or any(
                    row[k] for k in ["unit", "denominator", "indicator_id"]
                ):
                    raise ValueError("Unreviewed cells must not acquire accepted semantic metadata")
                if not 1 <= int(row["pdf_page"]) <= report["page_count"]:
                    raise ValueError("Candidate page outside source")
        if rows != data["counts"].get("candidate_cells", 0):
            raise ValueError("Candidate row count mismatch")
        totals["source_pdfs_verified"] += 1
        totals["pdf_pages"] += report["page_count"]
        totals["candidate_csv_rows_verified"] += rows
        if number % 25 == 0:
            print(number, "report sources/exports verified", flush=True)
    result = {
        "verified_utc": datetime.now(UTC).isoformat(),
        **dict(totals),
        "scope": "Source hashes, export hashes, page lineage, candidate identities and no automatic scientific acceptance",
        "scientific_review_complete": False,
    }
    atomic_json(root / "audit_integrity_verification.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
