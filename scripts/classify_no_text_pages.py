"""Inventory raster content on low/absent-text pages; never certify absence of data."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium

from surveybridge.utils.cache import atomic_json, digest


def classify(report, workspace):
    sha = report["source"]["sha256"]
    index = workspace / "report-tables/indexes" / (sha + ".json")
    pages = json.loads(index.read_text(encoding="utf-8"))["pages"]
    wanted = [p["pdf_page"] for p in pages if p["ocr_status"] == "ocr_or_blank_review"]
    source = workspace / "report-tables/private-sources" / (sha + ".pdf")
    if digest(source.read_bytes()) != sha:
        raise ValueError("Raster classification source checksum mismatch")
    records = []
    with pdfium.PdfDocument(source) as document:
        for number in wanted:
            with closing(document[number - 1]) as page:
                if page.get_width() * page.get_height() > 10_000_000:
                    raise ValueError("Classification render exceeds pixel budget")
                with closing(page.render(scale=1)) as bitmap:
                    image = bitmap.to_pil().convert("L")
                    histogram = image.histogram()
                    pixels = image.width * image.height
                    records.append(
                        {
                            "pdf_page": number,
                            "dpi": 72,
                            "pixel_sha256": digest(image.tobytes()),
                            "pixel_count": pixels,
                            "nonwhite_pixels": pixels - histogram[255],
                            "pixels_below_240": sum(histogram[:240]),
                            "status": (
                                "uniform_white_at_72dpi_not_proof_of_source_absence"
                                if histogram[255] == pixels
                                else "visible_content_requires_review"
                            ),
                        }
                    )
                    image.close()
    return report["task_id"], {
        "report_id": report["report_id"],
        "source_sha256": sha,
        "pages": records,
        "scientific_review_complete": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Choose a new output path to preserve prior evidence")
    reports = json.loads(args.archive.read_text(encoding="utf-8"))["reports"]
    results = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(classify, r, args.workspace) for r in reports]
        for future in as_completed(futures):
            task, result = future.result()
            results[task] = result
    counts = Counter(p["status"] for r in results.values() for p in r["pages"])
    atomic_json(
        args.output,
        {
            "reports": results,
            "counts": dict(counts),
            "scientific_review_complete": False,
            "scope": "Raster visibility at 72 DPI for all pages with fewer than 30 stripped native-text characters; not table recognition or proof of absent data",
        },
    )
    print(json.dumps(dict(counts)))


if __name__ == "__main__":
    main()
