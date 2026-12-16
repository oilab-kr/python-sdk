"""The two tests chapter 9 starts with: call a handler directly, and serve one run on the fake API.

The expected values are written out here, not read back from the example's output: the stand-in detection model gives
the same boxes for the same image, and the regression value is `8.5 + 0.15 * 20 - 4.0 * 0.1` for one row.
"""

import importlib
from types import SimpleNamespace

import pytest

from oilab import HandlerError, InputFile
from support import MODELS, PNG, load_worker, run_once, sha


def test_a_handler_runs_without_any_server_when_given_input_files_and_a_stub_context(monkeypatch, tmp_path):
    load_worker(monkeypatch, "detection", "app")
    app = importlib.import_module("app")
    leaf = MODELS / "detection" / "input" / "leaf.png"
    image = InputFile(leaf, sha(leaf), PNG, "leaf.png", True)
    ctx = SimpleNamespace(
        progress=lambda value: None,
        raise_if_cancelled=lambda: None,
        output_path=lambda item, suffix="", media_type=None: tmp_path / f"{item}{suffix}",
    )
    result = app.detect({"image": image, "min_score": 0.6}, ctx, app.load())
    assert result.pop("overlay") == tmp_path / "overlay.png"
    assert (tmp_path / "overlay.png").read_bytes() == leaf.read_bytes()
    assert result == {
        "objects": [
            {"label": "fruit", "x1": 0.16, "y1": 0.14, "x2": 0.46, "y2": 0.44},
            {"label": "spot", "x1": 0.27, "y1": 0.14, "x2": 0.57, "y2": 0.44},
        ],
        "labels": [
            {"label": "fruit", "score": 0.875},
            {"label": "spot", "score": 0.75},
            {"label": "leaf", "score": 0.5312},
        ],
        "count": 2,
    }
    # A score threshold above every score leaves no objects; a text file is not an image.
    assert app.detect({"image": image, "min_score": 0.9}, ctx, app.load())["count"] == 0
    notes = MODELS / "types" / "input" / "notes.txt"
    with pytest.raises(HandlerError) as caught:
        app.detect({"image": InputFile(notes, sha(notes), "text/plain", "notes.txt", True)}, ctx, app.load())
    assert caught.value.code == "input-unreadable"


def test_a_one_row_table_gives_the_hand_computed_value(monkeypatch):
    worker = load_worker(monkeypatch, "table-regression", "app")
    fake = run_once(worker, {"samples": [{"temperature": 20, "moisture": 0.1}]}, files={})
    assert fake.bodies("fail") == []
    [complete] = fake.bodies("complete")
    assert complete["output"] == {"brix": 11.1, "rows": 1}  # 8.5 + 0.15 * 20 - 4.0 * 0.1
