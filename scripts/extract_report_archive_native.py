"""Fast local archive audit: Poppler coordinate text checked against independent PDFium.

The external Poppler CLI is operator-provided, not bundled into the MIT Python package.
Outputs are numeric-row candidates, never semantically accepted survey estimates.
"""

import argparse
import csv
import gzip
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pypdfium2 as pdfium

from surveybridge.services.report_tables import normalized, parse_cell, text_agreement
from surveybridge.utils.cache import atomic_json, digest

IMPLEMENTATION_SHA256 = digest(Path(__file__).read_bytes())


def safe_layout_xml(path):
    """Preserve invalid XML characters as replacement markers, never guessed digits."""
    original = path.read_bytes()
    damaged = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")
    count = len(damaged.findall(original))
    if not count:
        return path, {"invalid_xml_controls": 0, "layout_sha256": digest(original)}
    target = path.with_suffix(".xml.replacement-marked.xml")
    replacement = damaged.sub(b"\xef\xbf\xbd", original)
    if target.exists():
        if target.read_bytes() != replacement:
            raise ValueError(
                "Previously marked layout differs; preserve and review source versions"
            )
    else:
        target.write_bytes(replacement)
    return target, {
        "invalid_xml_controls": count,
        "layout_sha256": digest(original),
        "replacement_marked_layout_sha256": digest(replacement),
        "transform": "XML-invalid controls replaced by U+FFFD; affected pages require review",
    }


def numeric_rows(words):
    rows = []
    for word in sorted(words, key=lambda w: (round(w["top"] / 2), w["x0"])):
        if not rows or abs(rows[-1][0]["top"] - word["top"]) > 2:
            rows.append([])
        rows[-1].append(word)
    return [
        row
        for row in rows
        if sum(bool(re.fullmatch(r"\(?[−-]?\d+(?:\.\d+)?\)?", w["text"])) for w in row) >= 2
    ]


def audit_report(report, workspace, output, binary, cell_check=False):
    sha = report["source"]["sha256"]
    source = workspace / "report-tables/private-sources" / f"{sha}.pdf"
    if digest(source.read_bytes()) != sha:
        raise ValueError("Private report source checksum mismatch")
    xml = workspace / "native-layouts" / f"{sha}.xml"
    xml.parent.mkdir(parents=True, exist_ok=True)
    if not xml.exists():
        subprocess.run(
            [str(binary), "-bbox", "-enc", "UTF-8", str(source), str(xml)],
            check=True,
            capture_output=True,
            timeout=180,
        )
    if xml.stat().st_size > 500_000_000:
        raise ValueError("Layout XML exceeds configured 500 MB audit budget")
    xml, xml_provenance = safe_layout_xml(xml)
    dest = output / "native-candidate-cells" / f"{report['task_id']}.csv.gz"
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(".partial.gz")
    if dest.exists():
        raise FileExistsError("Existing candidate output is not overwritten; reconcile checkpoint")
    counts, checks = Counter(), []
    page_number = 0
    with (
        pdfium.PdfDocument(source) as document,
        gzip.open(partial, "wt", encoding="utf-8", newline="") as stream,
    ):
        fields = [
            "report_id",
            "source_url",
            "source_sha256",
            "retrieved_utc",
            "pdf_page",
            "row_index",
            "word_index",
            "raw_text",
            "value",
            "value_status",
            "text_verification",
            "bbox_top_origin",
            "row_context",
            "unit",
            "denominator",
            "indicator_id",
            "scientific_review_complete",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for _, element in ET.iterparse(xml, events=("end",)):
            if element.tag.rsplit("}", 1)[-1] != "page":
                continue
            page_number += 1
            if page_number > len(document):
                raise ValueError("Independent parser page counts disagree")
            words = []
            for word in element.iter():
                if word.tag.rsplit("}", 1)[-1] == "word":
                    words.append(
                        {
                            "text": "".join(word.itertext()),
                            "x0": float(word.attrib["xMin"]),
                            "x1": float(word.attrib["xMax"]),
                            "top": float(word.attrib["yMin"]),
                            "bottom": float(word.attrib["yMax"]),
                        }
                    )
            width, height = float(element.attrib["width"]), float(element.attrib["height"])
            with (
                closing(document[page_number - 1]) as page,
                closing(page.get_textpage()) as textpage,
            ):
                bounds = page.get_bbox()
                if (
                    page.get_rotation()
                    or abs(page.get_width() - width) > 0.2
                    or abs(page.get_height() - height) > 0.2
                    or abs(bounds[0]) > 0.2
                    or abs(bounds[1]) > 0.2
                ):
                    checks.append(
                        {"pdf_page": page_number, "status": "coordinate_transform_requires_review"}
                    )
                    element.clear()
                    continue
                full_text = textpage.get_text_bounded()
                primary_text = " ".join(w["text"] for w in words)
                encoding_damaged = "\ufffd" in primary_text or "\ufffd" in full_text
                primary_numbers = Counter(
                    re.findall(r"-?\d+(?:[.,]\d+)*", normalized(primary_text).replace("−", "-"))
                )
                secondary_numbers = Counter(
                    re.findall(r"-?\d+(?:[.,]\d+)*", normalized(full_text).replace("−", "-"))
                )
                page_numbers_agree = primary_numbers == secondary_numbers
                checks.append(
                    {
                        "pdf_page": page_number,
                        "numeric_multiset_agreement": page_numbers_agree,
                        "encoding_damage_detected": encoding_damaged,
                        "status": "text_layer_checked" if words else "no_text_ocr_or_blank_review",
                    }
                )
                for r, row in enumerate(numeric_rows(words)):
                    context = " ".join(w["text"] for w in row)
                    for c, word in enumerate(row):
                        raw = word["text"]
                        if not re.fullmatch(r"[()\d.,−-]+|\*+|na|n/a|[–—]", raw, re.I):
                            continue
                        parsed = parse_cell(raw)
                        if parsed[
                            "value_status"
                        ] == "text_or_locale_unresolved" and not re.fullmatch(
                            r"\(?[\d,.]+\)?", raw
                        ):
                            continue
                        x0, top, x1, bottom = word["x0"], word["top"], word["x1"], word["bottom"]
                        if cell_check:
                            secondary = textpage.get_text_bounded(
                                left=x0 - 0.3,
                                right=x1 + 0.3,
                                bottom=height - bottom - 0.3,
                                top=height - top + 0.3,
                            )
                            status = (
                                "TWO_PARSER_TEXT_AGREEMENT"
                                if text_agreement(raw, secondary)
                                else "PARSER_DISAGREEMENT_REQUIRES_REVIEW"
                            )
                        else:
                            status = (
                                "PAGE_NUMERIC_MULTISET_AGREEMENT_NOT_CELL_ALIGNMENT"
                                if page_numbers_agree
                                else "PARSER_PAGE_DISAGREEMENT_REQUIRES_REVIEW"
                            )
                        if encoding_damaged:
                            status = "PAGE_ENCODING_DAMAGE_REQUIRES_REVIEW"
                        counts[status] += 1
                        counts[parsed["value_status"]] += 1
                        counts["candidate_cells"] += 1
                        writer.writerow(
                            {
                                "report_id": report["report_id"],
                                "source_url": report["source_url"],
                                "source_sha256": sha,
                                "retrieved_utc": report["source"]["retrieved_utc"],
                                "pdf_page": page_number,
                                "row_index": r,
                                "word_index": c,
                                "raw_text": raw,
                                "value": parsed["value"],
                                "value_status": parsed["value_status"],
                                "text_verification": status,
                                "bbox_top_origin": json.dumps([x0, top, x1, bottom]),
                                "row_context": context,
                                "unit": None,
                                "denominator": None,
                                "indicator_id": None,
                                "scientific_review_complete": False,
                            }
                        )
            element.clear()
        if page_number != len(document):
            raise ValueError("Independent parser page counts disagree")
    partial.rename(dest)
    return {
        "status": "numeric_row_candidate_audit_complete",
        "pdf_pages": page_number,
        "counts": dict(counts),
        "page_checks": checks,
        "candidate_csv_gz": str(dest),
        "candidate_csv_gz_sha256": digest(dest.read_bytes()),
        "scientific_review_complete": False,
        "layout_provenance": xml_provenance,
        "reviewed_utc": datetime.now(UTC).isoformat(),
        "engine": "Poppler bbox primary and independent PDFium textpage crosscheck",
        "crosscheck_scope": "cell_coordinates"
        if cell_check
        else "page_numeric_multiset_not_cell_alignment",
        "script_sha256": IMPLEMENTATION_SHA256,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--pdftotext", type=Path, required=True)
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument(
        "--cell-check",
        action="store_true",
        help="Slower cell-coordinate check; default checks page numeric multisets",
    )
    args = parser.parse_args()
    if not 1 <= args.shards <= 8 or not 0 <= args.shard_index < args.shards:
        raise SystemExit("Use 1–8 local audit shards and a valid zero-based shard index")
    if not args.pdftotext.is_file():
        raise SystemExit(
            "Operator-provided pdftotext executable was not found; no source audit attempted"
        )
    baseline = args.audit_dir / "native_extraction_checkpoint.json"
    checkpoint = (
        baseline
        if args.shards == 1
        else args.audit_dir / f"native_extraction_checkpoint-part{args.shard_index}.json"
    )
    state = (
        json.loads(checkpoint.read_text(encoding="utf-8"))
        if checkpoint.exists()
        else {"reports": {}}
    )
    if args.shards > 1 and not checkpoint.exists() and baseline.exists():
        previous_state = json.loads(baseline.read_text(encoding="utf-8"))
        state["reports"] = {
            key: value
            for key, value in previous_state["reports"].items()
            if int(key[:8], 16) % args.shards == args.shard_index
        }
    manifest = json.loads(
        (args.audit_dir / "archive_review_checkpoint.json").read_text(encoding="utf-8")
    )
    for report in manifest["reports"]:
        if int(report["task_id"][:8], 16) % args.shards != args.shard_index:
            continue
        previous = state["reports"].get(report["task_id"])
        if report["status"] != "indexed" or (
            previous and not (args.retry_failed and previous["status"] == "failed")
        ):
            continue
        try:
            result = audit_report(
                report, args.workspace, args.audit_dir, args.pdftotext, args.cell_check
            )
        except Exception as exc:
            result = {
                "status": "failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "scientific_review_complete": False,
            }
        result.update(
            report_id=report["report_id"],
            country_ids=report["country_ids"],
            source=report["source"],
        )
        if previous:
            result["prior_attempt"] = previous
        state["reports"][report["task_id"]] = result
        atomic_json(checkpoint, state)
        print(
            report["report_id"],
            result["status"],
            result.get("pdf_pages"),
            result.get("counts", {}).get("candidate_cells"),
            result.get("error", ""),
            flush=True,
        )


if __name__ == "__main__":
    main()
