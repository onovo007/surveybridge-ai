"""Explicit, checkpointed local OCR of selected public reports. No estimate auto-acceptance."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from surveybridge.config import Settings
from surveybridge.services.report_ocr import ReportOCRService
from surveybridge.utils.cache import atomic_json


def recover_one(task, workspace, models):
    service = ReportOCRService(Settings(workspace=workspace, offline=True, ocr_models_root=models))
    try:
        result = service.recover(task["source_url"], task["pdf_page"], language="fra")
        artifact = Path(result.data["artifact_path"])
        data = json.loads(artifact.read_text(encoding="utf-8"))
        words = data["pages"][0]["words"]
        return {
            **task,
            "status": "ocr_recovered_unverified",
            "artifact_path": str(artifact),
            "words": len(words),
            "digit_bearing_words": sum(any(c.isdigit() for c in w["raw_text"]) for w in words),
            "agreement_counts": dict(Counter(w["ocr_agreement"] for w in words)),
            "scientific_review_complete": False,
        }
    finally:
        service.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-pages", type=int)
    args = parser.parse_args()
    if not 1 <= args.workers <= 4:
        raise SystemExit("Choose 1–4 local OCR workers")
    manifest = json.loads(args.archive.read_text(encoding="utf-8"))
    checkpoint = args.output / "ocr_checkpoint.json"
    state = (
        json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() else {"pages": {}}
    )
    tasks = []
    for report in manifest["reports"]:
        if report["report_id"] not in {"FR166", "FR101", "FR02"}:
            continue
        for number in range(1, report["page_count"] + 1):
            key = f"{report['report_id']}:{number}"
            if (
                key in state["pages"]
                and state["pages"][key]["status"] == "ocr_recovered_unverified"
            ):
                continue
            tasks.append(
                {
                    "key": key,
                    "report_id": report["report_id"],
                    "pdf_page": number,
                    "source_url": report["source_url"],
                    "source_sha256": report["source"]["sha256"],
                }
            )
    if args.max_pages is not None:
        tasks = tasks[: args.max_pages]
    args.output.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(recover_one, task, args.workspace, args.models): task for task in tasks
        }
        for future in as_completed(futures):
            task = futures[future]
            try:
                result = future.result()
            except Exception as exc:
                result = {
                    **task,
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "scientific_review_complete": False,
                }
            state["pages"][task["key"]] = result
            atomic_json(checkpoint, state)
            if len(state["pages"]) % 10 == 0 or result["status"] == "failed":
                print(len(state["pages"]), task["key"], result["status"], flush=True)
    print(json.dumps(dict(Counter(p["status"] for p in state["pages"].values())), indent=2))


if __name__ == "__main__":
    main()
