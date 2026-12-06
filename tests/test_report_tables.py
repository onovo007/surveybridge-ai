import asyncio
import io
import json
import os
import sys

import httpx
import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from reportlab.pdfgen import canvas

from surveybridge.clients.official_web import OfficialWebClient
from surveybridge.services.report_tables import (
    ReportTableService,
    known_source_findings,
    page_inventory,
    parse_cell,
    text_agreement,
)

URL = "https://dhsprogram.com/pubs/pdf/PR166/PR166.pdf"


def pdf_fixture():
    """Synthetic geometry fixture, never a DHS survey observation."""
    stream = io.BytesIO()
    page = canvas.Canvas(stream, pagesize=(600, 800))
    page.drawString(50, 760, "Table 1 Synthetic parser test")
    for x in (50, 250, 350, 450):
        page.line(x, 500, x, 700)
    for y in (500, 550, 600, 650, 700):
        page.line(50, y, 450, y)
    for y, row in [
        (675, ("Label", "Value", "Count")),
        (625, ("Synthetic A", "0.0", "100")),
        (575, ("Synthetic B", "*", "(12.3)")),
        (525, ("Synthetic C", "na", "-")),
    ]:
        for x, value in zip((60, 260, 360), row, strict=True):
            page.drawString(x, y, value)
    page.showPage()
    page.drawString(50, 700, "Blank fixture page without a statistical grid")
    page.save()
    return stream.getvalue()


@pytest.fixture
def table_service(settings):
    body = pdf_fixture()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, content=body)

    web = OfficialWebClient(settings, transport=httpx.MockTransport(handler))
    service = ReportTableService(settings, web)
    yield service, calls
    service.close()


@pytest.mark.parametrize(
    "raw,status,value",
    [
        ("0.0", "numeric", 0),
        ("", "empty_cell", None),
        (None, "empty_cell", None),
        ("*", "suppressed", None),
        ("na", "not_applicable", None),
        ("-", "source_marker_unresolved", None),
        ("12,3", "text_or_locale_unresolved", None),
        ("1,234", "text_or_locale_unresolved", None),
        ("(12.3)", "parenthesized_requires_footnote_review", 12.3),
        ("12.3a", "text_or_locale_unresolved", None),
    ],
)
def test_cell_states_preserve_zero_and_source_markers(raw, status, value):
    result = parse_cell(raw)
    assert result["raw_text"] == raw
    assert result["value_status"] == status
    assert result["value"] == value


def test_two_parser_agreement_is_exact_not_fuzzy():
    assert text_agreement("12.3\nTotal", "Total 12.3")
    assert not text_agreement("12.3", "12.8")
    assert not text_agreement("12.3", "12,3")
    assert not text_agreement("0 0", "0")
    assert not text_agreement("", "")
    assert not text_agreement("12\ufffd23", "12\ufffd23")


def test_known_source_issue_is_exact_hash_and_page_scoped():
    sha = "6917a48ddb5ff5054818e8089d7a5b77e0d2e41f0869fe81e0c7a2ae6e1bee87"
    finding = known_source_findings(sha, [31])
    assert len(finding) == 1 and finding[0]["table_label"] == "13"
    assert finding[0]["status"] == "requires_authoritative_clarification"
    assert known_source_findings(sha, [30]) == []
    assert known_source_findings("different_updated_source", [31]) == []


def test_multilingual_inventory_and_continuation_uncertainty():
    result = page_inventory("Tableau 9 Vaccinations\n 12.3 45.6 67.8 90.1", 12, "9")
    assert result["table_candidate"]
    assert result["domain_keyword_hints"] == ["immunization"]
    assert result["pdf_page"] == 12 and result["pdf_page_label"] == "9"
    assert not page_inventory("Table 9 Vaccination .... 123", 1, "i")["table_heading_candidates"]
    assert page_inventory("", 2, "ii")["ocr_status"] == "ocr_or_blank_review"


def test_real_table_geometry_crosscheck_persistence_and_no_auto_acceptance(table_service):
    service, calls = table_service
    index = service.index(URL)
    assert index.data["page_count"] == 2
    assert not index.data["scientific_review_complete"]
    result = service.extract(URL, first_page=1)
    assert result.data["table_count"] == 1
    assert result.data["cell_count"] == 12
    cells = result.data["cells"]
    zero = next(c for c in cells if c["raw_text"] == "0.0")
    assert zero["value"] == 0 and zero["text_verification"] == "TWO_PARSER_TEXT_AGREEMENT"
    assert zero["bbox_pdfplumber_top_origin"] and zero["pdf_page"] == 1
    assert zero["denominator"] is None and zero["indicator_id"] is None
    assert all(not c["scientific_review_complete"] for c in cells)
    artifact = json.loads(open(result.data["artifact_path"], encoding="utf-8").read())
    assert artifact["source"]["sha256"] == index.data["source"]["sha256"]
    assert service.extract(URL).data["extraction_id"] == result.data["extraction_id"]
    assert len(calls) == 1
    no_table = service.extract(URL, first_page=2)
    assert no_table.data["table_count"] == 0
    assert no_table.data["page_checks"][0]["table_detection_status"].startswith("no_grid_detected")


def test_checksum_tampering_refused(table_service):
    service, _ = table_service
    index = service.index(URL)
    path = service.root / "private-sources" / (index.data["source"]["sha256"] + ".pdf")
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        service.extract(URL)


def test_word_rows_preserve_cells_without_inventing_headers(table_service):
    service, _ = table_service
    result = service.extract(URL, strategy="words")
    assert result.data["table_count"] == 1
    zero = next(c for c in result.data["cells"] if c["raw_text"] == "0.0")
    assert zero["value"] == 0
    assert "Synthetic A" in zero["row_context"]
    assert zero["text_verification"] == "TWO_PARSER_TEXT_AGREEMENT"
    assert zero["unit"] is None and zero["denominator"] is None
    assert not result.data["scientific_review_complete"]


@pytest.mark.parametrize(
    "kwargs", [{"first_page": 0}, {"first_page": True}, {"page_count": 6}, {"strategy": "guess"}]
)
def test_invalid_page_scope_rejected_before_network(table_service, kwargs):
    service, calls = table_service
    with pytest.raises(ValueError):
        service.extract(URL, **kwargs)
    assert calls == []


def test_unofficial_pdf_refused_before_network(table_service):
    service, calls = table_service
    with pytest.raises(ValueError):
        service.index("https://example.org/PR166.pdf")
    assert not calls


def test_malformed_pdf_is_a_controlled_error(settings):
    web = OfficialWebClient(
        settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"%PDF-1.4 invalid fixture")
        ),
    )
    service = ReportTableService(settings, web)
    try:
        with pytest.raises(ValueError, match="rejected"):
            service.index(URL)
        with pytest.raises(ValueError, match="rejected"):
            service.extract(URL)
    finally:
        service.close()


def test_table_tools_real_stdio_offline(table_service):
    service, _ = table_service
    service.index(URL)

    async def run():
        env = {
            **os.environ,
            "SURVEYBRIDGE_WORKSPACE": str(service.settings.workspace),
            "SURVEYBRIDGE_OFFLINE": "1",
        }
        params = StdioServerParameters(
            command=os.getenv("SURVEYBRIDGE_TEST_PYTHON", sys.executable),
            args=["-m", "surveybridge.mcp_server"],
            env=env,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            indexed = await session.call_tool(
                "surveybridge_index_report_tables", {"report_url": URL}
            )
            assert indexed.structured_content["status"] == "ok"
            assert indexed.structured_content["data"]["page_count"] == 2
            result = await session.call_tool(
                "surveybridge_extract_report_tables", {"report_url": URL}
            )
            assert result.structured_content["status"] == "ok"
            assert result.structured_content["data"]["cell_count"] == 12
            assert not result.structured_content["data"]["scientific_review_complete"]
            invalid = await session.call_tool(
                "surveybridge_extract_report_tables", {"report_url": URL, "page_count": 6}
            )
            assert invalid.structured_content["status"] == "error"

    asyncio.run(asyncio.wait_for(run(), timeout=30))
