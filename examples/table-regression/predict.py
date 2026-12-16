"""The same regression as app.py, as a program the worker starts: any language works, only the files below matter.

The worker sets OILAB_INPUT_JSON (read), OILAB_OUTPUT_JSON (write) and OILAB_OUTPUT_DIR (result files). Exit 0 on success.
"""

import csv
import json
import math
import os
import sys
from pathlib import Path

model = json.loads(Path("model/coefficients.json").read_text(encoding="utf-8"))
inputs = json.loads(Path(os.environ["OILAB_INPUT_JSON"]).read_text(encoding="utf-8"))
samples = inputs["samples"]
if isinstance(samples, dict):
    # A table sent as a CSV file arrives as {"path", "sha256", "mediaType", "name"}; its cells are text.
    with open(samples["path"], newline="", encoding="utf-8-sig") as handle:
        samples = list(csv.DictReader(handle))
if not samples:
    sys.exit("empty table")
RANGES = {"temperature": (-20.0, 60.0), "moisture": (0.0, 1.0)}  # allowed.min and allowed.max of the columns


def cell(row, column):
    # A CSV cell may be missing (None) or not a number; any exit other than 0 reaches the platform as model-error.
    try:
        value = float(row[column])
    except (KeyError, TypeError, ValueError):
        sys.exit("a sample is missing a column or is not a number")
    low, high = RANGES[column]
    if not (math.isfinite(value) and low <= value <= high):
        sys.exit("a sample is not a finite number inside its range")
    return value


if len(samples) > 100:
    sys.exit("too many rows")
predictions = [
    model["intercept"] + sum(weight * cell(row, column) for column, weight in model["weights"].items())
    for row in samples
]
result = {"brix": round(sum(predictions) / len(predictions), 4), "rows": len(samples)}
Path(os.environ["OILAB_OUTPUT_JSON"]).write_text(json.dumps(result), encoding="utf-8")
