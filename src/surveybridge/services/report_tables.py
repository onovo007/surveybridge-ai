"""Source-located PDF table candidates; text agreement is not scientific acceptance."""

import io
import json
import math
import re
import unicodedata
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from importlib.metadata import version
from importlib.resources import files

from surveybridge.clients.official_web import OfficialWebClient, official_url
from surveybridge.models import Result
from surveybridge.services.publication_html import report_code
from surveybridge.utils.cache import atomic_json, canonical, digest

TABLE_HEADING = re.compile(
    r"(?im)^\s*(?:table(?:au)?|quadro|tabela|tabla)\s+([A-Z]?\d+(?:[.\-]\d+)*[A-Za-z]?)\s+([^\n]{0,180})"
)
NUMBER = re.compile(r"(?<!\w)[(]?[−-]?\d[\d ,\u00a0]*(?:[.,]\d+)?[)]?%?(?!\w)")
DOMAINS = {
    "immunization": r"vaccin|immuni|imuni",
    "maternal_health": r"antenatal|prenatal|prénatal|postnatal|accouchement|delivery|obstétr|obstetr",
    "nutrition": r"nutrition|allaitement|breastfeed|feeding|alimenta|anthropom|anémie|anemia",
    "hiv": r"\bHIV\b|\bVIH\b|\bSIDA\b|\bAIDS\b",
    "malaria": r"malaria|paludisme|paludismo|moustiquaire|mosquito",
    "fertility_family_planning": r"fertil|fécond|fecund|contracept|family planning|planification familiale",
    "mortality": r"mortality|mortalité|mortalidade",
    "water_sanitation": r"sanitation|assainissement|saneamento|drinking water|eau de boisson",
    "violence_protection": r"violence|violência|mutilation|circumcision|excision",
}


def normalized(text):
    """Whitespace/Unicode normalization only; preserve decimal punctuation and signs."""
    return " ".join(unicodedata.normalize("NFKC", text or "").split())


def known_source_findings(source_hash, pages=None):
    registry = json.loads(
        files("surveybridge.data")
        .joinpath("report_review_findings_v1.json")
        .read_text(encoding="utf-8")
    )
    findings = [
        r
        for r in registry["findings"]
        if r["pdf_sha256"] == source_hash
        and (pages is None or set(pages).intersection(r["pdf_pages"]))
    ]
    resolutions = json.loads(
        files("surveybridge.data")
        .joinpath("report_review_resolutions_v1.json")
        .read_text(encoding="utf-8")
    )
    for finding in findings:
        matches = [
            r
            for r in resolutions["resolutions"]
            if r["finding_id"] == finding["finding_id"]
            and r["preliminary_source_sha256"] == source_hash
        ]
        if len(matches) == 1:
            r = matches[0]
            finding["historical_status"] = finding["status"]
            finding["current_status"] = r["resolution_status"]
            finding["resolution"] = {
                k: r[k]
                for k in [
                    "resolution_status",
                    "preferred_report_id",
                    "preferred_source_url",
                    "preferred_source_sha256",
                    "current_research_action",
                    "publisher_erratum_observed",
                ]
            }
            finding["historical_required_action"] = finding["required_action"]
            finding["required_action"] = r["current_research_action"]
    return findings


def text_agreement(primary, secondary):
    if "\ufffd" in (primary or "") or "\ufffd" in (secondary or ""):
        return False
    left = Counter(normalized(primary).split())
    right = Counter(normalized(secondary).split())
    return bool(left) and left == right


def parse_cell(raw):
    """Retain raw cells and source suppression. Locale-ambiguous numbers stay unresolved."""
    text = normalized(raw)
    if not text:
        return {"raw_text": raw, "value": None, "value_status": "empty_cell"}
    if text in {"*", "**", "***"}:
        return {"raw_text": raw, "value": None, "value_status": "suppressed"}
    if text.casefold() in {"na", "n/a", "(na)", "non applicable"}:
        return {"raw_text": raw, "value": None, "value_status": "not_applicable"}
    if text in {"-", "–", "—", ".", "..", "..."}:
        return {"raw_text": raw, "value": None, "value_status": "source_marker_unresolved"}
    parenthesized = text.startswith("(") and text.endswith(")")
    token = text[1:-1].strip() if parenthesized else text
    token = token.replace("−", "-")
    # No automatic thousands/comma-decimal inference or footnote stripping.
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", token):
        return {"raw_text": raw, "value": None, "value_status": "text_or_locale_unresolved"}
    try:
        number = float(Decimal(token))
    except (InvalidOperation, OverflowError):
        number = math.inf
    if not math.isfinite(number):
        raise ValueError("Non-finite report cell")
    return {
        "raw_text": raw,
        "value": number,
        "value_status": "parenthesized_requires_footnote_review" if parenthesized else "numeric",
        "precision": len(token.split(".")[1]) if "." in token else 0,
    }


def page_inventory(text, pdf_page, label):
    headings = [
        {"table_label": m[1], "caption_fragment": normalized(m[2])}
        for m in TABLE_HEADING.finditer(text)
        if not re.search(r"\.{3,}", m[2])
    ]
    numbers = len(NUMBER.findall(text))
    return {
        "pdf_page": pdf_page,
        "pdf_page_label": label,
        "text_characters": len(text),
        "numeric_token_count": numbers,
        "table_heading_candidates": headings,
        "domain_keyword_hints": [
            k for k, pattern in DOMAINS.items() if re.search(pattern, text, re.I)
        ],
        "table_candidate": bool(headings and numbers >= 4),
        "numeric_page_without_heading": bool(not headings and numbers >= 15),
        "ocr_status": "text_layer_present" if len(text.strip()) >= 30 else "ocr_or_blank_review",
    }


class ReportTableService:
    def __init__(self, settings, web=None):
        self.settings = settings
        self.web = web or OfficialWebClient(settings)
        self.root = settings.workspace / "report-tables"
        self._readers = None
        self._reader_hash = None

    def close(self):
        if self._readers:
            for reader in self._readers:
                reader.close()
            self._readers = None
        self.web.close()

    @contextmanager
    def _open_readers(self, body, source_hash):
        import pdfplumber
        import pypdfium2 as pdfium

        if self._reader_hash != source_hash or self._readers is None:
            if self._readers:
                for reader in self._readers:
                    reader.close()
            self._readers = None
            try:
                primary = pdfplumber.open(io.BytesIO(body))
            except Exception as exc:
                raise ValueError("Primary PDF table parser rejected the source") from exc
            try:
                secondary = pdfium.PdfDocument(body)
            except Exception as exc:
                primary.close()
                raise ValueError("Independent PDF parser rejected the source") from exc
            self._readers = (primary, secondary)
            self._reader_hash = source_hash
        yield self._readers

    def _document(self, report_url, refresh=False):
        official_url(report_url)
        if not report_url.lower().endswith(".pdf") or not report_code(report_url):
            raise ValueError("Supply an official DHS PDF with a report identifier")
        key = digest(report_url.encode())
        pointer = self.root / "urls" / f"{key}.json"
        if pointer.exists() and not refresh:
            src = json.loads(pointer.read_text(encoding="utf-8"))
            path = self.root / "private-sources" / f"{src['sha256']}.pdf"
            body = path.read_bytes()
            if digest(body) != src["sha256"]:
                raise ValueError("Stored report checksum mismatch")
            return body, src
        body, src = self.web.get(report_url, pdf=True)
        path = self.root / "private-sources" / f"{src['sha256']}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if digest(path.read_bytes()) != src["sha256"]:
                raise ValueError("Stored report checksum mismatch")
        else:
            with path.open("xb") as stream:
                stream.write(body)
        atomic_json(pointer, src)
        return body, src

    def index(self, report_url, refresh=False):
        try:
            import pypdfium2 as pdfium
        except ImportError as exc:
            raise ValueError(
                "Report table indexing requires installation with the tables extra"
            ) from exc

        body, src = self._document(report_url, refresh)
        path = self.root / "indexes" / f"{src['sha256']}.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            data["known_source_findings"] = known_source_findings(src["sha256"])
            return Result(
                data=data,
                source=[src],
                warnings=data["warnings"]
                + [r["required_action"] for r in data["known_source_findings"]],
            )
        pages = []
        try:
            opened = pdfium.PdfDocument(body)
        except pdfium.PdfiumError as exc:
            raise ValueError("PDF index parser rejected the source") from exc
        with opened as document:
            if len(document) > 1500:
                raise ValueError("Report exceeds 1500-page limit")
            for i in range(len(document)):
                with closing(document[i]) as page, closing(page.get_textpage()) as tp:
                    text = tp.get_text_bounded()
                pages.append(page_inventory(text, i + 1, document.get_page_label(i)))
        data = {
            "report_id": report_code(report_url),
            "source": src,
            "indexed_utc": datetime.now(UTC).isoformat(),
            "index_method": "pdfium_all_pages_text_layer",
            "parser_versions": {"pypdfium2": version("pypdfium2")},
            "page_count": len(pages),
            "pages": pages,
            "verification_status": "TABLE_INDEX_ONLY_NOT_VERIFIED_ESTIMATES",
            "scientific_review_complete": False,
            "known_source_findings": known_source_findings(src["sha256"]),
            "warnings": [
                "Headings and domain keyword hints are discovery aids, not a complete semantic table inventory",
                "Continuation tables, scanned pages, captions and populations require source review",
                "Private source PDFs are retained locally and must not be redistributed with public bundles",
            ],
        }
        atomic_json(path, data)
        return Result(
            data=data,
            source=[src],
            warnings=data["warnings"]
            + [r["required_action"] for r in data["known_source_findings"]],
        )

    def extract(self, report_url, first_page=1, page_count=1, strategy="lines", refresh=False):
        try:
            import pdfplumber  # noqa: F401
            import pypdfium2  # noqa: F401
        except ImportError as exc:
            raise ValueError(
                "Report table extraction requires installation with the tables extra"
            ) from exc
        if type(first_page) is not int or first_page < 1:
            raise ValueError("first_page must be a positive one-based integer")
        if type(page_count) is not int or not 1 <= page_count <= 5:
            raise ValueError("page_count must be between 1 and 5; resume with subsequent pages")
        if strategy not in {"lines", "text", "words"}:
            raise ValueError("strategy must be lines, text or words")
        body, src = self._document(report_url, refresh)
        extraction_id = digest(
            canonical(
                {
                    "source": src["sha256"],
                    "first": first_page,
                    "count": page_count,
                    "strategy": strategy,
                    "schema": 2,
                    "parsers": {k: version(k) for k in ("pdfplumber", "pypdfium2")},
                }
            )
        )
        path = self.root / "extractions" / f"{extraction_id}.json"
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            return self._response(saved, path)
        tables, page_checks = [], []
        with self._open_readers(body, src["sha256"]) as (primary, secondary):
            if len(primary.pages) != len(secondary) or len(secondary) > 1500:
                raise ValueError("Parser page counts disagree or page limit exceeded")
            if first_page > len(secondary):
                raise ValueError("Requested page is outside report")
            stop = min(first_page - 1 + page_count, len(secondary))
            for i in range(first_page - 1, stop):
                pg = primary.pages[i]
                with closing(secondary[i]) as other, closing(other.get_textpage()) as textpage:
                    other_text = textpage.get_text_bounded()
                    page_checks.append(
                        {
                            "pdf_page": i + 1,
                            "text_layer_present": len(other_text.strip()) >= 30,
                            "rotation": pg.rotation,
                            "table_detection_status": "not_yet_checked",
                        }
                    )
                    if pg.rotation or tuple(pg.cropbox) != tuple(pg.mediabox):
                        page_checks[-1]["table_detection_status"] = (
                            "coordinate_transform_requires_review"
                        )
                        pg.close()
                        continue
                    if strategy == "words":
                        word_rows = []
                        for word in sorted(
                            pg.extract_words(x_tolerance=1, y_tolerance=2),
                            key=lambda w: (round(w["top"] / 2), w["x0"]),
                        ):
                            if not word_rows or abs(word_rows[-1][0]["top"] - word["top"]) > 2:
                                word_rows.append([])
                            word_rows[-1].append(word)
                        candidate_rows = []
                        for words in word_rows:
                            numeric = [
                                w for w in words if parse_cell(w["text"])["value"] is not None
                            ]
                            if len(numeric) >= 2:
                                candidate_rows.append((words, numeric))
                        cells = []
                        for row_number, (words, _numeric) in enumerate(candidate_rows):
                            for column, word in enumerate(words):
                                raw = word["text"]
                                parsed = parse_cell(raw)
                                if parsed[
                                    "value_status"
                                ] == "text_or_locale_unresolved" and not re.fullmatch(
                                    r"\(?[\d,.]+\)?", raw
                                ):
                                    continue
                                x0, top, x1, bottom = (
                                    word["x0"],
                                    word["top"],
                                    word["x1"],
                                    word["bottom"],
                                )
                                check = textpage.get_text_bounded(
                                    left=x0 - 0.3,
                                    bottom=pg.height - bottom - 0.3,
                                    right=x1 + 0.3,
                                    top=pg.height - top + 0.3,
                                )
                                cells.append(
                                    {
                                        "row_index": row_number,
                                        "column_index": column,
                                        "bbox_pdfplumber_top_origin": [x0, top, x1, bottom],
                                        **parsed,
                                        "secondary_text": check,
                                        "row_context": " ".join(w["text"] for w in words),
                                        "text_verification": "TWO_PARSER_TEXT_AGREEMENT"
                                        if text_agreement(raw, check)
                                        else "PARSER_DISAGREEMENT_OR_EMPTY",
                                        "scientific_review_complete": False,
                                        "unit": None,
                                        "indicator_id": None,
                                        "denominator": None,
                                    }
                                )
                        if cells:
                            tables.append(
                                {
                                    "pdf_page": i + 1,
                                    "candidate_table_number": 1,
                                    "bbox_pdfplumber_top_origin": [0, 0, pg.width, pg.height],
                                    "rows": len(candidate_rows),
                                    "columns": None,
                                    "cells": cells,
                                    "table_semantics_status": "NUMERIC_ROW_CANDIDATES_NOT_RECONSTRUCTED_TABLE_GRID",
                                }
                            )
                        page_checks[-1]["table_detection_status"] = (
                            "numeric_rows_found"
                            if cells
                            else "no_numeric_rows_not_proof_of_no_table"
                        )
                        pg.close()
                        continue
                    detected = pg.find_tables(
                        {"vertical_strategy": strategy, "horizontal_strategy": strategy}
                    )
                    page_checks[-1]["table_detection_status"] = (
                        "candidates_found" if detected else "no_grid_detected_not_proof_of_no_table"
                    )
                    for j, table in enumerate(detected, 1):
                        matrix = table.extract()
                        if len(matrix) < 2 or max(map(len, matrix), default=0) < 2:
                            continue
                        cells = []
                        for r, row in enumerate(table.rows):
                            for c, bbox in enumerate(row.cells):
                                if bbox is None:
                                    continue
                                raw = matrix[r][c]
                                x0, top, x1, bottom = bbox
                                check = textpage.get_text_bounded(
                                    left=x0,
                                    bottom=pg.height - bottom,
                                    right=x1,
                                    top=pg.height - top,
                                )
                                cells.append(
                                    {
                                        "row_index": r,
                                        "column_index": c,
                                        "bbox_pdfplumber_top_origin": list(bbox),
                                        **parse_cell(raw),
                                        "secondary_text": check,
                                        "text_verification": "TWO_PARSER_TEXT_AGREEMENT"
                                        if text_agreement(raw, check)
                                        else "PARSER_DISAGREEMENT_OR_EMPTY",
                                        "scientific_review_complete": False,
                                        "unit": None,
                                        "indicator_id": None,
                                        "denominator": None,
                                    }
                                )
                        tables.append(
                            {
                                "pdf_page": i + 1,
                                "candidate_table_number": j,
                                "bbox_pdfplumber_top_origin": list(table.bbox),
                                "rows": len(matrix),
                                "columns": max(map(len, matrix)),
                                "cells": cells,
                                "table_semantics_status": "HEADERS_POPULATION_FOOTNOTES_REQUIRE_REVIEW",
                            }
                        )
                pg.close()
        data = {
            "extraction_id": extraction_id,
            "report_id": report_code(report_url),
            "source": src,
            "extracted_utc": datetime.now(UTC).isoformat(),
            "strategy": strategy,
            "first_page": first_page,
            "page_count_requested": page_count,
            "page_checks": page_checks,
            "tables": tables,
            "parser_versions": {k: version(k) for k in ("pdfplumber", "pypdfium2")},
            "estimate_source_type": "REPORT_TABLE_CANDIDATE_NOT_API_OBSERVATION",
            "verification_status": "CANDIDATE_EXTRACTION_REQUIRES_SEMANTIC_AND_VISUAL_REVIEW",
            "scientific_review_complete": False,
            "warnings": [
                "Two parsers reading the same PDF are technical corroboration, not independent epidemiological evidence",
                "No inferred headers, denominators, units, confidence bounds, survey joins or API indicator mappings",
                "Locale-ambiguous values and suppressed cells are retained without imputation",
                "No grid detected is not evidence that the page contains no table",
            ],
        }
        atomic_json(path, data)
        return self._response(data, path)

    @staticmethod
    def _response(data, path):
        summary = {k: v for k, v in data.items() if k != "tables"}
        summary["known_source_findings"] = known_source_findings(
            data["source"]["sha256"], [p["pdf_page"] for p in data["page_checks"]]
        )
        summary["artifact_path"] = str(path)
        summary["table_count"] = len(data["tables"])
        cells = [
            dict(cell, pdf_page=t["pdf_page"], candidate_table_number=t["candidate_table_number"])
            for t in data["tables"]
            for cell in t["cells"]
        ]
        summary["cell_count"] = len(cells)
        summary["cells"] = cells[:200]
        return Result(
            data=summary,
            source=[data["source"]],
            warnings=data["warnings"]
            + [r["required_action"] for r in summary["known_source_findings"]],
            truncated=len(cells) > 200,
            pagination={"matched": len(cells), "returned": min(200, len(cells))},
        )
