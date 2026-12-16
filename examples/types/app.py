"""One handler that receives every input type and returns every output type.

Names and types match examples/json/types/io.json. The numbers are made up: only the shape of each value matters.
Run from this folder:  OILAB_API_URL=https://api.oilab.kr OILAB_SERVICE_KEY_FILE=… oilab-worker run app:worker
"""

import math

from oilab import HandlerError, InputFile, Worker

worker = Worker(model_files=["app.py"])

BANDS = 4  # shape.bands of the spectrum item
MAX_ROWS = 100  # shape.maxRows of the sheet item
WEIGHT_RANGE = (0.0, 1000.0)  # allowed.min and allowed.max of the sheet.weight column


def read_weights(rows: list[dict]) -> list[float]:
    """The sheet's weight column. The platform checks a table sent as rows, but a CSV file's content only here."""
    if len(rows) > MAX_ROWS:
        raise HandlerError("unsupported-input", "too many rows")
    weights = []
    for row in rows:
        try:
            weight = float(row["weight"])  # a missing cell is None in a CSV row: float(None) is a TypeError
        except (KeyError, TypeError, ValueError) as error:
            raise HandlerError("input-unreadable", "a row has no readable weight") from error
        if not math.isfinite(weight):  # float("nan") is still NaN
            raise HandlerError("input-unreadable", "a weight is not a finite number")
        if not WEIGHT_RANGE[0] <= weight <= WEIGHT_RANGE[1]:
            raise HandlerError("unsupported-input", "a weight is outside the range the model was made for")
        weights.append(weight)
    return weights


@worker.handler()
def tour(inputs: dict, ctx) -> dict:
    photo = inputs["photo"]  # image: InputFile (path, sha256, media_type, name)
    weights = read_weights(inputs["sheet"].rows)  # table: rows, inline or CSV
    bands = inputs["spectrum"]  # spectrum: a list of numbers, one per band, or a file (InputFile)
    if isinstance(bands, InputFile):  # sent as a CSV file with one row of numbers: only this code checks its content
        try:
            bands = [float(cell) for cell in bands.path.read_text(encoding="utf-8").split(",")]
        except (UnicodeDecodeError, ValueError) as error:
            raise HandlerError("input-unreadable", "the spectrum file is not a row of numbers") from error
        if len(bands) != BANDS or not all(math.isfinite(band) for band in bands):
            raise HandlerError("input-unreadable", "the spectrum file has the wrong number of bands or a non-finite value")
    threshold = inputs.get("threshold", 0.5)  # optional number: missing key means "not sent"
    enabled = inputs["enabled"]  # boolean
    mode = inputs["mode"]  # category: one of the allowed labels
    memo = inputs["memo"]  # text
    attachment = inputs["attachment"]  # file: InputFile
    if not weights:
        raise HandlerError("unsupported-input", "empty table")

    average = sum(bands) / len(bands)
    picture = ctx.output_path("picture", ".png")
    picture.write_bytes(photo.path.read_bytes())
    report = ctx.output_path("report", ".txt", media_type="text/plain")
    report.write_text(f"{mode} {len(memo)} {attachment.name}\n", encoding="utf-8")
    return {
        "label": [{"label": "ripe", "score": 0.9}, {"label": "unripe", "score": 0.1}],
        "value": round(average * (2 if enabled else 1), 4),
        "ok": average >= threshold,
        "note": memo.strip()[:200],
        "result_table": [{"name": f"row{n}", "score": weight} for n, weight in enumerate(weights, 1)],
        "boxes": [{"label": "leaf", "x": 10, "y": 20, "w": 30, "h": 40}],
        "region": [{"label": "leaf", "points": [[0, 0], [10, 0], [10, 10]]}],
        "picture": picture,
        "report": report,
    }


if __name__ == "__main__":
    worker.run()
