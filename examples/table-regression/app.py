"""Stand-in tabular regression: a table of samples in → one predicted number out (a fixed linear model).

    inputs:  samples (table; columns samples.temperature, samples.moisture as numbers)
    outputs: brix (number), rows (number)

The table may arrive inline (`Table.rows`, numbers) or as a CSV file (`InputFile.rows`, text); both read the same.
The platform checks the values of an inline table against the item definitions, but a CSV file's content is only
checked here: every cell must be there, a finite number, inside the range the definition allows, and the table may not
be longer than the definition's maxRows.

Run from this folder:  OILAB_API_URL=https://api.oilab.kr OILAB_SERVICE_KEY_FILE=… oilab-worker run app:worker
"""

import json
import math
from pathlib import Path

from oilab import HandlerError, Worker

worker = Worker(model_files=["model/coefficients.json"])

MAX_ROWS = 100  # shape.maxRows of the samples item
RANGES = {"temperature": (-20.0, 60.0), "moisture": (0.0, 1.0)}  # allowed.min and allowed.max of the columns


def cell(row: dict, column: str) -> float:
    """One cell as a finite number inside its range. A missing cell is None in a CSV row; float(None) is a TypeError."""
    try:
        value = float(row[column])
    except (KeyError, TypeError, ValueError) as error:
        raise HandlerError("input-unreadable", "a sample is missing a column or is not a number") from error
    if not math.isfinite(value):
        raise HandlerError("input-unreadable", "a sample is not a finite number")
    low, high = RANGES[column]
    if not low <= value <= high:
        raise HandlerError("unsupported-input", "a sample is outside the range the model was made for")
    return value


@worker.setup
def load() -> dict:
    return json.loads(Path("model/coefficients.json").read_text(encoding="utf-8"))


@worker.handler()
def predict(inputs: dict, ctx, model: dict) -> dict:
    rows = inputs["samples"].rows
    if not rows:
        raise HandlerError("unsupported-input", "empty table")
    if len(rows) > MAX_ROWS:
        raise HandlerError("unsupported-input", "too many rows")
    predictions = [
        model["intercept"] + sum(weight * cell(row, column) for column, weight in model["weights"].items())
        for row in rows
    ]
    ctx.progress(1)
    return {"brix": round(sum(predictions) / len(predictions), 4), "rows": len(rows)}


if __name__ == "__main__":
    worker.run()
