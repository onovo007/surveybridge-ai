import importlib.util
from pathlib import Path


def load_script():
    path = Path(__file__).resolve().parents[1] / "scripts/extract_report_archive_native.py"
    spec = importlib.util.spec_from_file_location("native_archive_review_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_invalid_layout_controls_are_marked_and_original_preserved(tmp_path):
    module = load_script()
    source = tmp_path / "layout.xml"
    raw = b"<page><word>12\x0313</word></page>"
    source.write_bytes(raw)
    target, provenance = module.safe_layout_xml(source)
    assert source.read_bytes() == raw
    assert target != source
    assert "12\ufffd13" in target.read_text(encoding="utf-8")
    assert provenance["invalid_xml_controls"] == 1
    assert "1213" not in target.read_text(encoding="utf-8")


def test_numeric_candidate_rows_do_not_invent_suppressed_values():
    module = load_script()
    words = [
        {"text": "Total", "top": 10, "x0": 0},
        {"text": "0.0", "top": 10, "x0": 20},
        {"text": "(12.3)", "top": 10, "x0": 40},
        {"text": "*", "top": 10, "x0": 60},
        {"text": "All-suppressed", "top": 20, "x0": 0},
        {"text": "*", "top": 20, "x0": 20},
    ]
    rows = module.numeric_rows(words)
    assert len(rows) == 1
    assert rows[0][-1]["text"] == "*"
    # Method coverage is intentionally explicit: all-suppressed rows need another method.
    assert not any(w["text"] == "All-suppressed" for row in rows for w in row)
