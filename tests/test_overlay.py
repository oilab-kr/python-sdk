"""The annotated variant keeps detection/spec.json's values and draws its ratio boxes."""

import importlib
import io
import json
import sys
from unittest.mock import Mock

import pytest
from PIL import Image

from oilab import InputFile
from support import MODELS, PNG, load_worker, run_once, sha

LEAF = MODELS / "detection/input/leaf.png"
SPEC = json.loads((MODELS / "json/detection/spec.json").read_text())["answers"]


@pytest.fixture
def overlay(monkeypatch):
    monkeypatch.delitem(sys.modules, "overlay", raising=False)
    load_worker(monkeypatch, "detection", "overlay")
    return importlib.import_module("overlay")


def test_threshold_includes_equal_scores_and_only_filters_boxes(overlay, tmp_path):
    image = InputFile(LEAF, sha(LEAF), PNG, LEAF.name, True)
    ctx = Mock()
    ctx.output_path.return_value = tmp_path / "overlay.png"
    for threshold, count in [(0.75, 2), (0.7501, 1), (1, 0)]:
        result = overlay.annotate({"image": image, "min_score": threshold}, ctx, overlay.load())
        assert result["labels"] == SPEC["examples"][0]["values"]["labels"]
        assert result["count"] == len(result["objects"]) == count


def test_two_runs_match_the_spec_and_draw_both_boxes(overlay):
    expected = SPEC["examples"][0]["values"]
    values = {"image": {"fileId": "file-image", "sha256": sha(LEAF)}, "min_score": expected["min_score"]}
    images = []
    for _ in range(2):
        fake = run_once(overlay.worker, values, {"image": (LEAF, PNG)})
        assert fake.bodies("fail") == []
        [report] = fake.bodies("complete")
        result = report["output"]
        assert set(result) == {item["name"] for item in SPEC["outputs"]}
        for key in ("labels", "count", "objects"):
            assert result[key] == expected[key]
        images.append(fake.uploads[result["overlay"]["fileId"]])
    assert images[0] == images[1] != LEAF.read_bytes()
    with Image.open(io.BytesIO(images[0])) as image:
        assert (image.format, image.mode, image.size) == ("PNG", "RGB", (320, 320))
        # Left edges at x = 0.16 and 0.27 halfway down the boxes (ratio coordinates).
        assert image.getpixel((51, 92)) == (255, 87, 34)
        assert image.getpixel((86, 92)) == (0, 220, 255)
        assert image.getpixel((50, 92)) != (255, 87, 34)


@pytest.mark.parametrize("width,code", [(1, "unsupported-input"), (4097, "unsupported-input"), (None, "input-unreadable")])
def test_invalid_images_never_produce_a_result(overlay, tmp_path, width, code):
    path = tmp_path / "image.png"
    if width is None:
        path.write_bytes(LEAF.read_bytes()[:24])
    else:
        Image.new("RGB", (width, 2)).save(path)
    values = {"image": {"fileId": "file-image", "sha256": sha(path)}}
    fake = run_once(overlay.worker, values, {"image": (path, PNG)})
    assert [failure["code"] for failure in fake.bodies("fail")] == [code]
    assert fake.bodies("complete") == []
    assert not fake.uploads
