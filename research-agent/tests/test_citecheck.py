import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research_agent.citecheck import SCHEMA, verify, citations


@pytest.fixture
def run(tmp_path):
    note = {"source_id": 1, "claim": "Pressure rose", "quote": "Pressure rose by 2.5 kPa.",
            "quote_verified": True}
    (tmp_path / "notes.json").write_text(json.dumps({
        "kept": [note], "dropped": [dict(note, source_id=2)]}))
    (tmp_path / "report.md").write_text(
        "Pressure rose by 2.5 kPa [1, 2].\n\n## References\n[1] Study\n[2] Other")
    return tmp_path


def test_fast_path_and_missing(run):
    model = Mock()
    entries = verify(run, model)
    model.chat.assert_not_called()
    assert [e["label"] for e in entries] == ["supported", "no source text"]
    assert json.loads((run / "verification.json").read_text()) == entries


@pytest.mark.parametrize("label", ["partly supported", "not supported"])
def test_model_and_page(run, label):
    (run / "pages").mkdir()
    (run / "pages/1.txt").write_text("Pressure fell by 1 kPa.")
    model = Mock()
    model.chat.return_value = dict(label=label, evidence=[1], reason="Different value")
    entry = verify(run, model)[0]
    assert entry["label"] == label
    assert entry["quote"] == "Pressure fell by 1 kPa."
    assert "Pressure rose by 2.5 kPa." not in model.chat.call_args.args[3].split('"evidence":')[1]


def test_incomplete(tmp_path):
    assert verify(tmp_path, Mock()) == []


def test_multiple():
    assert list(citations("First [1]. Next [2] and [3, 5].")) == [
        ("First [1].", 1), ("Next [2] and [3, 5].", 2),
        ("Next [2] and [3, 5].", 3), ("Next [2] and [3, 5].", 5)]


def test_heading():
    assert list(citations("## Findings\nWater froze [1].")) == [("Water froze [1].", 1)]


def test_table():
    row = "| Trial | A cooled. B heated. | [4][7] |"
    assert list(citations(row)) == [(row, 4), (row, 7)]
    bullet = "- Temperature rose. | [4] |"
    assert list(citations(bullet)) == [(bullet, 4)]


def test_invalid_evidence(run):
    (run / "report.md").write_text("Pressure climbed by 2.5 kPa [1].")
    model = Mock()
    model.chat.return_value = dict(label="supported", evidence=[999], reason="wrong")
    assert verify(run, model)[0]["label"] == "no source text"


def test_multiple_quotes_and_numbers(run):
    notes = [{"source_id": 1, "claim": "", "quote": q} for q in
             ("Pressure rose.", "The final reading was 8 kPa.")]
    (run / "notes.json").write_text(json.dumps({"kept": notes}))
    model = Mock()
    model.chat.return_value = dict(label="supported", evidence=[1, 2], reason="Both findings")
    for value, label in [(8, "supported"), (80, "partly supported")]:
        (run / "report.md").write_text(f"Pressure rose to {value} kPa [1].")
        entry = verify(run, model)[0]
        assert entry["label"] == label
        assert all(note["quote"] in entry["quote"] for note in notes)


def test_partial_run_without_notes(tmp_path):
    (tmp_path / "report.md").write_text("Water froze [42].")
    assert verify(tmp_path, Mock())[0]["label"] == "no source text"


def test_long_page(run):
    (run / "pages").mkdir()
    (run / "pages/1.txt").write_text("Other topic. " * 5000 + "Pressure rose quickly.")
    model = Mock()
    model.chat.return_value = dict(label="partly supported", evidence=[1], reason="No number")
    entry = verify(run, model)[0]
    assert "Pressure rose quickly" in entry["quote"]
    assert len(model.chat.call_args.args[3].encode()) < 14500

@pytest.mark.parametrize("assertion, source", [
    ("Pressure rose by 3.5 kPa", 1),
    ("Pressure rose by 2.5 kPa", 404),
    ("The pump was not active", 1),
])
def test_bad_citation(run, assertion, source):
    (run / "sources.json").write_text('[{"id": 1}]')
    (run / "report.md").write_text(f"{assertion} [{source}].")
    if "pump" in assertion:
        (run / "pages").mkdir()
        (run / "pages/1.txt").write_text("The pump was active.")
    model = Mock()
    entry = verify(run, model)[0]
    assert entry["label"] == "not supported"
    assert bool(entry["quote"]) == (source == 1)
    model.chat.assert_not_called()


def test_table_evidence_is_separate_per_source(run):
    (run / "report.md").write_text("| Trial | Pressure rose; temperature fell | [1, 2] |")
    (run / "pages").mkdir()
    (run / "pages/2.txt").write_text("The temperature dropped.")
    model = Mock()
    model.chat.return_value = dict(label="partly supported", evidence=[1], reason="One result")
    entries = verify(run, model)
    assert [entry["quote"] for entry in entries] == ["Pressure rose by 2.5 kPa.", "The temperature dropped."]
    for call in model.chat.call_args_list:
        assert json.loads(call.args[3])["assertion"]["facts"] == ["Pressure rose", "temperature fell"]


def test_extra_capability_in_table(run):
    (run / "report.md").write_text("| Meter | Measures pressure and flow | [1] |")
    model = Mock()
    model.chat.return_value = dict(label="supported", evidence=[1], reason="Pressure recorded")
    entry = verify(run, model)[0]
    assert entry["label"] == "partly supported"
    assert "flow" in entry["reason"]


def test_known_source_lacks_text(run):
    (run / "sources.json").write_text('[{"id": 1}, {"id": 2}]')
    model = Mock()
    assert verify(run, model)[1]["label"] == "no source text"
    model.chat.assert_not_called()


def test_numeric_difference_with_other_subject_is_not_direct_conflict(run):
    (run / "report.md").write_text("Temperature rose by 4.5 K [1].")
    model = Mock()
    model.chat.return_value = dict(label="no source text", evidence=[], reason="No temperature data")
    assert verify(run, model)[0]["label"] == "no source text"
    model.chat.assert_called_once()


def test_rejection_without_a_quote_is_kept(run):
    (run / "report.md").write_text("Pressure climbed quickly [1].")
    model = Mock()
    model.chat.return_value = dict(label="not supported", evidence=[], reason="Nothing about speed")
    entry = verify(run, model)[0]
    assert entry["label"] == "not supported"
    assert entry["reason"].startswith("Check by hand")


def test_label_comes_last():
    assert list(SCHEMA["properties"]) == ["evidence", "reason", "label"]
