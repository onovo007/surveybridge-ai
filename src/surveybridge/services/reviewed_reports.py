"""Serve only explicitly reviewed, hash-matched report estimates; never merge API data."""

import json
from importlib.resources import files

from surveybridge.clients.official_web import official_url
from surveybridge.models import Result
from surveybridge.services.publication_html import report_code
from surveybridge.services.report_tables import ReportTableService


class ReviewedReportService:
    def __init__(self, settings, source_service=None, registry=None):
        self.source = source_service or ReportTableService(settings)
        self.registry = (
            registry
            if registry is not None
            else json.loads(
                files("surveybridge.data")
                .joinpath("report_review_resolutions_v1.json")
                .read_text(encoding="utf-8")
            )
        )

    def close(self):
        self.source.close()

    def get(self, report_url, refresh=False):
        official_url(report_url)
        code = report_code(report_url)
        if code is None:
            raise ValueError("Supply an official report URL containing a report identifier")
        candidates = [
            r
            for r in self.registry["resolutions"]
            if code in {r.get("preferred_report_id"), r.get("preliminary_report_id")}
        ]
        if len(candidates) != 1:
            return Result(
                data={
                    "requested_report_id": code,
                    "reviewed_estimates": [],
                    "status": "NO_REVIEWED_REPORT_ESTIMATES_REGISTERED",
                    "independent_researcher_acceptance": False,
                },
                warnings=[
                    "No reviewed estimate is registered for this report; do not promote raw or OCR candidates"
                ],
            )
        resolution = candidates[0]
        sources = []
        if code != resolution["preferred_report_id"]:
            _, preliminary = self.source._document(report_url, refresh)
            sources.append(preliminary)
            if preliminary["sha256"] != resolution["preliminary_source_sha256"]:
                raise ValueError(
                    "Preliminary source changed; the recorded resolution does not apply"
                )
        _, final = self.source._document(resolution["preferred_source_url"], refresh)
        sources.append(final)
        if final["sha256"] != resolution["preferred_source_sha256"]:
            raise ValueError("Final source changed; reviewed estimates require source revalidation")
        estimates = resolution["estimates"]
        if any(
            r["report_id"] != resolution["preferred_report_id"]
            or r["source_sha256"] != final["sha256"]
            or not r["source_transcription_verified"]
            or not r["definition_reviewed"]
            for r in estimates
        ):
            raise ValueError(
                "Reviewed estimate registry has inconsistent provenance or review flags"
            )
        return Result(
            data={
                "requested_report_id": code,
                "preferred_report_id": resolution["preferred_report_id"],
                "survey_id": resolution["survey_id"],
                "reviewed_estimates": estimates,
                "resolution_status": resolution["resolution_status"],
                "research_action": resolution["current_research_action"],
                "publisher_erratum_observed": resolution["publisher_erratum_observed"],
                "historical_caption_issue_retained": True,
                "independent_researcher_acceptance": False,
                "scope": "Source transcription and definitions checked; no general comparability or causal certification",
            },
            source=sources,
            warnings=[
                "Estimates come from the explicitly identified final report, not a corrected preliminary PDF or API observation",
                "Displayed denominators are not relabelled as unweighted sample sizes; no confidence intervals are invented",
                "Independent researcher acceptance remains outstanding",
            ],
        )
