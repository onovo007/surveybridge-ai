"""Verify OCR artifact/source lineage without accepting recognized estimates."""

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from surveybridge.utils.cache import atomic_json, digest


def verify(archive, checkpoint, workspace):
    reports = {
        r["report_id"]: r
        for r in archive["reports"]
        if r["report_id"] in {"FR101", "FR166", "FR02"}
    }
    totals = Counter()
    per_report = {}
    for code, report in reports.items():
        sha = report["source"]["sha256"]
        source = workspace / "report-tables/private-sources" / (sha + ".pdf")
        if digest(source.read_bytes()) != sha:
            raise ValueError(f"Source hash mismatch: {code}")
        counts = Counter()
        artifacts = []
        for page in range(1, report["page_count"] + 1):
            row = checkpoint["pages"].get(f"{code}:{page}")
            if not row or row["status"] != "ocr_recovered_unverified":
                counts["pending_or_failed_pages"] += 1
                continue
            raw_artifact = Path(row["artifact_path"]).read_bytes()
            data = json.loads(raw_artifact)
            artifacts.append({"pdf_page": page, "artifact_sha256": digest(raw_artifact)})
            if row["source_sha256"] != sha or data["source"]["sha256"] != sha:
                raise ValueError("OCR source identity mismatch")
            if len(data["pages"]) != 1 or data["pages"][0]["pdf_page"] != page:
                raise ValueError("OCR page identity mismatch")
            item = data["pages"][0]
            if data["scientific_review_complete"] or item["scientific_review_complete"]:
                raise ValueError("OCR recognition cannot establish scientific acceptance")
            for run in item["passes"]:
                mode = run["model"]["model_family"]
                image = workspace / "report-ocr/private-renders" / sha / f"{page}-{run['dpi']}.png"
                if digest(image.read_bytes()) != run["render_sha256"]:
                    raise ValueError("OCR render hash mismatch")
                if mode not in {"fast", "best"}:
                    raise ValueError("Unknown model family")
                counts["render_hashes_verified"] += 1
            if {p["model"]["model_family"] for p in item["passes"]} != {"fast", "best"}:
                raise ValueError("Two model passes required")
            words = item["words"]
            if len(words) != row["words"]:
                raise ValueError("Recognized word count mismatch")
            counts["recovered_pages"] += 1
            counts["pages_without_recognized_words"] += not bool(words)
            counts["recognized_words"] += len(words)
            for word in words:
                counts[word["ocr_agreement"]] += 1
        per_report[code] = {
            "expected_pages": report["page_count"],
            "source_sha256": sha,
            **dict(counts),
            "page_artifacts": artifacts,
        }
        totals.update(counts)
    return {
        "verified_utc": datetime.now(UTC).isoformat(),
        "expected_pages": sum(r["page_count"] for r in reports.values()),
        "reports": per_report,
        "totals": dict(totals),
        "recovery_complete": totals["pending_or_failed_pages"] == 0,
        "scientific_review_complete": False,
        "scope": "Source/render hashes and OCR page/word lineage; no semantic acceptance",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Use a new output path to preserve earlier audit evidence")
    result = verify(
        json.loads(args.archive.read_text(encoding="utf-8")),
        json.loads(args.checkpoint.read_text(encoding="utf-8")),
        args.workspace,
    )
    atomic_json(args.output, result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
