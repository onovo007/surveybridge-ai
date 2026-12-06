"""Private, source-hashed two-model OCR recovery. Recognition is never scientific acceptance."""

import csv
import io
import json
import math
import os
from datetime import UTC, datetime
from importlib.metadata import version

from surveybridge.models import Result
from surveybridge.services.report_tables import ReportTableService, normalized, parse_cell
from surveybridge.utils.cache import atomic_json, canonical, digest


def tsv_words(tsv, dpi):
    if dpi <= 0:
        raise ValueError("Positive render DPI is required")
    words = []
    fields = [
        "level",
        "page_num",
        "block_num",
        "par_num",
        "line_num",
        "word_num",
        "left",
        "top",
        "width",
        "height",
        "conf",
        "text",
    ]
    # TessBaseAPI returns headerless TSV; the CLI renderer normally adds a header.
    rows = csv.DictReader(
        io.StringIO(tsv),
        delimiter="\t",
        quoting=csv.QUOTE_NONE,
        fieldnames=None if tsv.startswith("level\t") else fields,
    )
    for row in rows:
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        left, top, width, height = (int(row[k]) for k in ("left", "top", "width", "height"))
        if min(left, top, width, height) < 0:
            raise ValueError("OCR returned invalid pixel coordinates")
        score = float(row["conf"])
        score = score if math.isfinite(score) and 0 <= score <= 100 else None
        words.append(
            {
                "raw_text": row["text"],
                "bbox_render_points": [
                    v * 72 / dpi for v in (left, top, left + width, top + height)
                ],
                "ocr_engine_word_score": score,
                "score_meaning": "uncalibrated_OCR_score_not_a_survey_confidence_interval",
            }
        )
    return words


def match_ocr_words(primary, secondary):
    buckets = {}
    for word in secondary:
        x0, y0, x1, y1 = word["bbox_render_points"]
        buckets.setdefault((int((x0 + x1) / 12), int((y0 + y1) / 12)), []).append(word)
    results = []
    for word in primary:
        x0, y0, x1, y1 = word["bbox_render_points"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        bx, by = int(cx / 6), int(cy / 6)
        candidates = [
            w for dx in (-1, 0, 1) for dy in (-1, 0, 1) for w in buckets.get((bx + dx, by + dy), [])
        ]
        matches = []
        for other in candidates:
            a, b, c, d = other["bbox_render_points"]
            distance = ((a + c) / 2 - cx) ** 2 + ((b + d) / 2 - cy) ** 2
            if distance <= 16:
                matches.append((distance, other))
        other = min(matches, key=lambda v: v[0])[1] if matches else None
        same = other is not None and normalized(word["raw_text"]) == normalized(other["raw_text"])
        results.append(
            {
                **word,
                **parse_cell(word["raw_text"]),
                "second_model_text": other["raw_text"] if other else None,
                "second_model_score": other["ocr_engine_word_score"] if other else None,
                "ocr_agreement": "TWO_MODEL_TEXT_AGREEMENT_SAME_ENGINE"
                if same
                else "OCR_DISAGREEMENT_OR_UNMATCHED",
                "scientific_review_complete": False,
                "unit": None,
                "denominator": None,
                "indicator_id": None,
            }
        )
    return results


class ReportOCRService:
    def __init__(self, settings, source_service=None):
        self.settings = settings
        self.source_service = source_service or ReportTableService(settings)
        self.root = settings.workspace / "report-ocr"
        self.model_root = settings.ocr_models_root or settings.workspace / "ocr-models"

    def close(self):
        self.source_service.close()

    def recover(self, report_url, first_page=1, page_count=1, language="fra"):
        if type(first_page) is not int or first_page < 1:
            raise ValueError("first_page must be a positive one-based integer")
        if type(page_count) is not int or not 1 <= page_count <= 3:
            raise ValueError("OCR page_count must be between 1 and 3")
        if language not in {"fra", "eng", "por"}:
            raise ValueError("OCR languages currently supported: fra, eng, por")
        os.environ.setdefault("OMP_THREAD_LIMIT", "1")
        try:
            import pypdfium2 as pdfium
            import tesserocr
        except ImportError as exc:
            raise ValueError(
                "Install the ocr extra and official language models before OCR recovery"
            ) from exc
        models = {}
        for mode in ["fast", "best"]:
            path = self.model_root / mode / (language + ".traineddata")
            if not path.is_file():
                raise ValueError(
                    f"Missing operator-installed {mode} OCR language model: {language}"
                )
            models[mode] = {
                "sha256": digest(path.read_bytes()),
                "language": language,
                "model_family": mode,
            }
        body, source = self.source_service._document(report_url)
        key = digest(
            canonical(
                {
                    "pdf": source["sha256"],
                    "first": first_page,
                    "count": page_count,
                    "models": models,
                    "engine": version("tesserocr"),
                    "schema": 2,
                }
            )
        )
        artifact = self.root / "recoveries" / (key + ".json")
        if artifact.exists():
            return self.response(json.loads(artifact.read_text(encoding="utf-8")), artifact)
        pages = []
        with pdfium.PdfDocument(body) as document:
            if len(document) > 1500 or first_page > len(document):
                raise ValueError("OCR page request is outside the bounded source report")
            for number in range(first_page, min(first_page + page_count, len(document) + 1)):
                page = document[number - 1]
                try:
                    passes = []
                    for mode, dpi, psm in [
                        ("fast", 300, tesserocr.PSM.AUTO),
                        ("best", 350, tesserocr.PSM.AUTO),
                    ]:
                        if page.get_width() * page.get_height() * (dpi / 72) ** 2 > 35_000_000:
                            raise ValueError("OCR render exceeds 35 million pixel budget")
                        bitmap = page.render(scale=dpi / 72)
                        image = bitmap.to_pil().convert("L")
                        payload = io.BytesIO()
                        image.save(payload, format="PNG")
                        raw_image = payload.getvalue()
                        image_path = (
                            self.root / "private-renders" / source["sha256"] / f"{number}-{dpi}.png"
                        )
                        image_path.parent.mkdir(parents=True, exist_ok=True)
                        if image_path.exists():
                            if digest(image_path.read_bytes()) != digest(raw_image):
                                raise ValueError("Stored OCR render checksum mismatch")
                        else:
                            image_path.write_bytes(raw_image)
                        with tesserocr.PyTessBaseAPI(
                            path=str(self.model_root / mode),
                            lang=language,
                            oem=tesserocr.OEM.LSTM_ONLY,
                            psm=psm,
                        ) as api:
                            api.SetImage(image)
                            api.SetSourceResolution(dpi)
                            api.Recognize()
                            tsv = api.GetTSVText(0)
                        passes.append(
                            {
                                "model": models[mode],
                                "dpi": dpi,
                                "page_segmentation_mode": int(psm),
                                "render_sha256": digest(raw_image),
                                "words": tsv_words(tsv, dpi),
                            }
                        )
                        image.close()
                        bitmap.close()
                    words = match_ocr_words(passes[0]["words"], passes[1]["words"])
                    pages.append(
                        {
                            "pdf_page": number,
                            "coordinate_space": "rendered_page_top_left_points",
                            "words": words,
                            "passes": passes,
                            "scientific_review_complete": False,
                        }
                    )
                finally:
                    page.close()
        data = {
            "recovery_id": key,
            "source": source,
            "recovered_utc": datetime.now(UTC).isoformat(),
            "engine": tesserocr.tesseract_version(),
            "wrapper_version": version("tesserocr"),
            "pages": pages,
            "scientific_review_complete": False,
            "status": "OCR_RECOVERED_CANDIDATES_REQUIRE_VISUAL_SEMANTIC_REVIEW",
            "warnings": [
                "Two language models use the same Tesseract engine; their agreement is not independent scientific validation",
                "OCR word scores are not survey confidence intervals or calibrated probabilities",
                "No O/0, I/1, decimal, header, sample-size or indicator correction is performed",
                "All recognized words, numbers and disagreements remain candidates until checked against page images",
            ],
        }
        atomic_json(artifact, data)
        return self.response(data, artifact)

    @staticmethod
    def response(data, path):
        words = [dict(w, pdf_page=p["pdf_page"]) for p in data["pages"] for w in p["words"]]
        preview = {k: v for k, v in data.items() if k != "pages"}
        preview.update(
            artifact_path=str(path),
            pdf_pages=[p["pdf_page"] for p in data["pages"]],
            recognized_words=len(words),
            words=words[:200],
        )
        return Result(
            data=preview,
            warnings=data["warnings"],
            source=[data["source"]],
            truncated=len(words) > 200,
            pagination={"matched": len(words), "returned": min(200, len(words))},
        )
