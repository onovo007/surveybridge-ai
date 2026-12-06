import copy
import json
from importlib.resources import files

import pytest

from surveybridge.services.report_tables import known_source_findings
from surveybridge.services.reviewed_reports import ReviewedReportService


class SyntheticSources:
    """Only routing/guard fixtures, not real survey observations."""

    def __init__(self, changed=False):
        self.changed = changed
        self.calls = []

    def close(self):
        pass

    def _document(self, url, refresh=False):
        self.calls.append(url)
        sha = "preliminary-fixture" if "PR166" in url else "final-fixture"
        return b"synthetic", {
            "url": url,
            "sha256": "changed" if self.changed else sha,
            "retrieved_utc": "fixture",
        }


def registry():
    return {
        "resolutions": [
            {
                "finding_id": "synthetic-routing-case",
                "preliminary_report_id": "PR166",
                "preferred_report_id": "FR404",
                "preferred_source_url": "https://dhsprogram.com/pubs/pdf/FR404/FR404.pdf",
                "preliminary_source_sha256": "preliminary-fixture",
                "preferred_source_sha256": "final-fixture",
                "survey_id": "SYNTHETIC",
                "resolution_status": "fixture",
                "current_research_action": "fixture",
                "publisher_erratum_observed": False,
                "estimates": [
                    {
                        "report_id": "FR404",
                        "source_sha256": "final-fixture",
                        "source_transcription_verified": True,
                        "definition_reviewed": True,
                        "indicator_label": "synthetic test metric",
                        "value": 1.0,
                    }
                ],
            }
        ]
    }


def test_preliminary_request_returns_final_identity_without_rewriting_source(settings):
    sources = SyntheticSources()
    service = ReviewedReportService(settings, sources, registry())
    result = service.get("https://dhsprogram.com/pubs/pdf/PR166/PR166.pdf")
    assert result.data["requested_report_id"] == "PR166"
    assert result.data["preferred_report_id"] == "FR404"
    assert result.data["reviewed_estimates"][0]["report_id"] == "FR404"
    assert not result.data["publisher_erratum_observed"]
    assert not result.data["independent_researcher_acceptance"]
    assert len(sources.calls) == 2


def test_changed_source_and_inconsistent_registry_fail_closed(settings):
    service = ReviewedReportService(settings, SyntheticSources(True), registry())
    with pytest.raises(ValueError, match="changed"):
        service.get("https://dhsprogram.com/pubs/pdf/FR404/FR404.pdf")
    data = copy.deepcopy(registry())
    data["resolutions"][0]["estimates"][0]["report_id"] = "PR166"
    service = ReviewedReportService(settings, SyntheticSources(), data)
    with pytest.raises(ValueError, match="inconsistent"):
        service.get("https://dhsprogram.com/pubs/pdf/FR404/FR404.pdf")


def test_unreviewed_reports_are_not_promoted_or_downloaded(settings):
    sources = SyntheticSources()
    service = ReviewedReportService(settings, sources, registry())
    result = service.get("https://dhsprogram.com/pubs/pdf/FR3/FR3.pdf")
    assert result.data["reviewed_estimates"] == [] and sources.calls == []


def test_real_resolution_keeps_caption_history_and_exact_final_values():
    data = json.loads(
        files("surveybridge.data")
        .joinpath("report_review_resolutions_v1.json")
        .read_text(encoding="utf-8")
    )
    resolution = data["resolutions"][0]
    assert (
        resolution["preferred_report_id"] == "FR404" and resolution["official_survey_number"] == 636
    )
    assert [(r["value"], r["displayed_denominator"]) for r in resolution["estimates"]] == [
        (47.3, 6786),
        (34.2, 1840),
        (17.9, 4347),
        (52.9, 4347),
        (31.8, 4347),
    ]
    assert all(
        r["api_indicator_id"] is None and r["lower_ci"] is None and r["upper_ci"] is None
        for r in resolution["estimates"]
    )
    finding = known_source_findings(resolution["preliminary_source_sha256"], [31])[0]
    assert finding["historical_status"] == finding["status"]
    assert finding["current_status"] == resolution["resolution_status"]
    assert all(not r["independent_researcher_acceptance"] for r in resolution["estimates"])
    finding = known_source_findings(resolution["preliminary_source_sha256"], [31])[0]
    assert finding["historical_required_action"]
    assert finding["resolution"]["preferred_report_id"] == "FR404"
    assert not finding["resolution"]["publisher_erratum_observed"]
