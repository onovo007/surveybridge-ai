import pytest

from surveybridge.config import Settings
from surveybridge.services.report_ocr import ReportOCRService, match_ocr_words, tsv_words

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
WORD = "5\t1\t1\t1\t1\t1\t100\t200\t30\t20\t95.5\t0,0\n"


@pytest.mark.parametrize("header", [True, False])
def test_api_headerless_and_cli_tsv_formats(header):
    words = tsv_words((HEADER if header else "") + WORD, 300)
    assert len(words) == 1 and words[0]["raw_text"] == "0,0"
    assert words[0]["bbox_render_points"] == [24, 48, 31.2, 52.8]
    assert words[0]["ocr_engine_word_score"] == 95.5
    assert "not_a_survey_confidence_interval" in words[0]["score_meaning"]


def test_ocr_disagreement_does_not_correct_O_to_zero_or_guess_decimal():
    a = tsv_words(WORD, 300)
    b = tsv_words(WORD.replace("0,0", "O,0"), 300)
    result = match_ocr_words(a, b)[0]
    assert result["value"] is None
    assert result["ocr_agreement"] == "OCR_DISAGREEMENT_OR_UNMATCHED"
    assert not result["scientific_review_complete"]
    assert result["raw_text"] == "0,0" and result["second_model_text"] == "O,0"
    assert result["unit"] is None and result["indicator_id"] is None


def test_two_ocr_models_agreement_does_not_become_scientific_acceptance():
    words = tsv_words(WORD.replace("0,0", "0.0"), 300)
    result = match_ocr_words(words, words)[0]
    assert result["value"] == 0
    assert result["ocr_agreement"] == "TWO_MODEL_TEXT_AGREEMENT_SAME_ENGINE"
    assert not result["scientific_review_complete"]


@pytest.mark.parametrize(
    "kwargs",
    [{"first_page": 0}, {"first_page": True}, {"page_count": 4}, {"language": "../../anything"}],
)
def test_ocr_scope_validation_precedes_download_or_engine(settings, kwargs):
    service = ReportOCRService(Settings(workspace=settings.workspace, offline=True))
    try:
        with pytest.raises(ValueError):
            service.recover("https://dhsprogram.com/pubs/pdf/FR101/FR101.pdf", **kwargs)
    finally:
        service.close()
