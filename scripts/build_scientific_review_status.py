"""Add OCR/source-review status to immutable country and report audit ledgers."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    checkpoint = json.loads((args.review / "ocr_checkpoint.json").read_text(encoding="utf-8"))
    recovered = Counter(
        r["report_id"]
        for r in checkpoint["pages"].values()
        if r["status"] == "ocr_recovered_unverified"
    )
    for name in ["country_extraction_review.csv", "all_round_report_review.csv"]:
        with (args.baseline / name).open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            if "report_id" in row:
                row["ocr_recovered_candidate_pages"] = recovered[row["report_id"]]
                row["explicitly_reviewed_estimates"] = 5 if row["report_id"] == "FR404" else 0
                row["pr166_selected_value_resolution"] = (
                    "use_final_FR404_five_values_only"
                    if row["report_id"] in {"PR166", "FR404"}
                    else "not_applicable"
                )
            else:
                row["explicitly_reviewed_estimates"] = 5 if row["country_id"] == "NG" else 0
            row["all_domain_all_round_scientific_acceptance"] = "pending"
            row["independent_researcher_acceptance"] = "not_recorded"
        target = args.output / name
        if target.exists():
            raise ValueError("Choose a new output directory; preserve earlier ledgers")
        with target.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"Wrote {len(rows)} status records to {target}")


if __name__ == "__main__":
    main()
