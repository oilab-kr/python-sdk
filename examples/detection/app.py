"""Stand-in detection model: PNG image in → boxes, label scores, a count and an overlay image out.

There is no real network here; boxes come from the image's SHA-256 so the same image always gives the same result.
Swap `detect` for a real model and keep the item names that the model's spec registers:

    inputs:  image (image, image/png), min_score (number, optional)
    outputs: objects (box, xyxy ratio), labels (label-score), count (number), overlay (image, image/png)

Run from this folder:  OILAB_API_URL=https://api.oilab.kr OILAB_SERVICE_KEY_FILE=… oilab-worker run app:worker
"""

import json
import struct
from pathlib import Path

from oilab import HandlerError, Worker

worker = Worker(model_files=["model/detector.json"])


@worker.setup
def load() -> dict:
    return json.loads(Path("model/detector.json").read_text(encoding="utf-8"))


def png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise HandlerError("input-unreadable", "not a PNG image")
    return struct.unpack(">II", head[16:24])


@worker.handler()
def detect(inputs: dict, ctx, model: dict) -> dict:
    image = inputs["image"]
    width, height = png_size(image.path)
    if width < 2 or height < 2:
        raise HandlerError("unsupported-input", "image too small")
    min_score = inputs.get("min_score", model["minScore"])
    seed = int(image.sha256[:16], 16)
    objects, labels = [], []
    for index, label in enumerate(model["labels"]):
        score = round(0.5 + ((seed >> (index * 4)) & 0xF) / 32, 4)
        labels.append({"label": label, "score": score})
        if score < min_score:
            continue
        x1 = ((seed >> (index * 3)) % 40) / 100
        y1 = ((seed >> (index * 5)) % 40) / 100
        objects.append({"label": label, "x1": x1, "y1": y1, "x2": round(x1 + 0.3, 2), "y2": round(y1 + 0.3, 2)})
    ctx.progress(0.8)
    ctx.raise_if_cancelled()
    overlay = ctx.output_path("overlay", ".png")
    # A real model would draw the boxes; the stand-in returns the image unchanged.
    overlay.write_bytes(image.path.read_bytes())
    labels.sort(key=lambda entry: entry["score"], reverse=True)
    return {"objects": objects, "labels": labels, "count": len(objects), "overlay": overlay}


if __name__ == "__main__":
    worker.run()
