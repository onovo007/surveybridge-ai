"""Complete encoding profiles for earlier audit trials without changing candidate values."""

import argparse
import json
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium

from surveybridge.utils.cache import atomic_json, digest


def profile(task, source_hash, workspace):
    source = workspace / "report-tables/private-sources" / f"{source_hash}.pdf"
    if digest(source.read_bytes()) != source_hash:
        raise ValueError("Source checksum mismatch during supplementary quality review")
    layout = workspace / "native-layouts" / f"{source_hash}.xml"
    marked = layout.with_suffix(".xml.replacement-marked.xml")
    if marked.exists():
        layout = marked
    pages = []
    with pdfium.PdfDocument(source) as document:
        for _, node in ET.iterparse(layout, events=("end",)):
            if node.tag.rsplit("}", 1)[-1] != "page":
                continue
            number = len(pages) + 1
            primary = " ".join(
                "".join(word.itertext())
                for word in node.iter()
                if word.tag.rsplit("}", 1)[-1] == "word"
            )
            with closing(document[number - 1]) as page, closing(page.get_textpage()) as textpage:
                secondary = textpage.get_text_bounded()
            pages.append(
                {
                    "pdf_page": number,
                    "encoding_damage_detected": "\ufffd" in primary or "\ufffd" in secondary,
                }
            )
            node.clear()
        if len(pages) != len(document):
            raise ValueError("Supplementary quality parser page counts disagree")
    return task, {
        "source_sha256": source_hash,
        "pages": pages,
        "scope": "Supplementary full-page replacement-character profile; not semantic acceptance",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    root = args.audit_dir
    states = {}
    for path in [
        root / "native_extraction_checkpoint.json",
        *root.glob("native_extraction_checkpoint-part*.json"),
    ]:
        for task, row in json.loads(path.read_text(encoding="utf-8"))["reports"].items():
            if row["status"] == "numeric_row_candidate_audit_complete":
                states[task] = row
    output = root / "encoding_quality_supplement.json"
    completed = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    jobs = [
        (task, row["source"]["sha256"])
        for task, row in states.items()
        if task not in completed
        and any("encoding_damage_detected" not in p for p in row["page_checks"])
    ]
    with ProcessPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(profile, task, sha, args.workspace) for task, sha in jobs]
        for future in as_completed(futures):
            task, result = future.result()
            completed[task] = result
            atomic_json(output, completed)
            print("encoding profile", len(completed), "reports", flush=True)


if __name__ == "__main__":
    main()
