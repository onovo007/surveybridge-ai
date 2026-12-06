"""Check deferred-page numeric text without claiming recovered cell coordinates."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium

from surveybridge.services.report_tables import normalized
from surveybridge.utils.cache import atomic_json, digest


def check(row, workspace):
    wanted = {
        p["pdf_page"]
        for p in row["page_checks"]
        if p["status"] == "coordinate_transform_requires_review"
    }
    sha = row["source"]["sha256"]
    source = workspace / "report-tables/private-sources" / (sha + ".pdf")
    if digest(source.read_bytes()) != sha:
        raise ValueError("Deferred-page source hash mismatch")
    layout = workspace / "native-layouts" / (sha + ".xml")
    marked = layout.with_suffix(".xml.replacement-marked.xml")
    if marked.exists():
        layout = marked
    results = []
    number = 0
    with pdfium.PdfDocument(source) as doc:
        for _, node in ET.iterparse(layout, events=("end",)):
            if node.tag.rsplit("}", 1)[-1] != "page":
                continue
            number += 1
            if number in wanted:
                primary = " ".join(
                    "".join(w.itertext()) for w in node.iter() if w.tag.rsplit("}", 1)[-1] == "word"
                )
                with closing(doc[number - 1]) as page, closing(page.get_textpage()) as text:
                    secondary = text.get_text_bounded()
                    rotation = page.get_rotation()
                numbers = [
                    Counter(re.findall(r"-?\d+(?:[.,]\d+)*", normalized(t).replace("−", "-")))
                    for t in (primary, secondary)
                ]
                results.append(
                    {
                        "pdf_page": number,
                        "rotation": rotation,
                        "numeric_multiset_agreement": numbers[0] == numbers[1],
                        "numeric_tokens_primary": sum(numbers[0].values()),
                        "numeric_tokens_secondary": sum(numbers[1].values()),
                        "encoding_damage_detected": "\ufffd" in primary + secondary,
                        "cell_coordinate_verification": "unresolved",
                        "scientific_review_complete": False,
                    }
                )
            node.clear()
        if number != len(doc) or {p["pdf_page"] for p in results} != wanted:
            raise ValueError("Deferred-page scope mismatch")
    return {"report_id": row["report_id"], "source_sha256": sha, "pages": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Use a new output path; preserve previous evidence")
    states = {}
    for path in [
        args.audit_dir / "native_extraction_checkpoint.json",
        *args.audit_dir.glob("native_extraction_checkpoint-part*.json"),
    ]:
        for task, row in json.loads(path.read_text(encoding="utf-8"))["reports"].items():
            if row["status"] == "numeric_row_candidate_audit_complete":
                states[task] = row
    results = {}
    for task, row in states.items():
        if any(p["status"] == "coordinate_transform_requires_review" for p in row["page_checks"]):
            results[task] = check(row, args.workspace)
    pages = [p for r in results.values() for p in r["pages"]]
    atomic_json(
        args.output,
        {
            "reports": results,
            "pages_checked": len(pages),
            "numeric_multiset_agreement_pages": sum(p["numeric_multiset_agreement"] for p in pages),
            "encoding_flagged_pages": sum(p["encoding_damage_detected"] for p in pages),
            "cell_coordinate_verification": "unresolved",
            "scientific_review_complete": False,
        },
    )
    print(f"Checked {len(pages)} deferred pages; cell geometry remains unresolved")


if __name__ == "__main__":
    main()
