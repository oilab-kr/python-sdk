"""What a handler receives and raises. Values follow the model's input items; nothing here is tied to a model kind."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# The closed worker failure codes the API accepts.
WORKER_ERROR_CODES = ("input-unreadable", "model-error", "resource-exhausted", "unsupported-input")


class HandlerError(Exception):
    """Fail the run with one of the closed codes. The message stays in the institution's log.

    `summary` is the only text that leaves: a fixed line written for the platform (500 characters at most). Never put
    input values, paths or file contents in it.
    """

    def __init__(self, code: str, message: str = "", *, summary: str | None = None):
        if code not in WORKER_ERROR_CODES:
            raise ValueError(f"unknown worker error code: {code}")
        super().__init__(message or code)
        self.code = code
        self.summary = summary[:500] if summary else None


class Cancelled(Exception):
    """Raised by `ctx.raise_if_cancelled()` after the run was cancelled, timed out or the lease was lost."""


@dataclass(frozen=True)
class InputFile:
    """A file input (image, file, or a spectrum/table sent as a file), downloaded and checked against its SHA-256.

    `scanned` is False for a file the platform could not virus-scan (too large), None for an institution-held input.
    """

    path: Path
    sha256: str
    media_type: str
    name: str
    scanned: bool | None

    @property
    def rows(self) -> list[dict[str, str]]:
        """CSV rows as dicts of text (for a table item sent as a CSV file)."""
        with self.path.open(newline="", encoding="utf-8-sig") as handle:
            return list(csv.DictReader(handle))


@dataclass(frozen=True)
class Table:
    """A table item sent inline as rows (column name → value)."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    path: None = None


def handler_inputs(values: dict[str, Any], files: dict[str, InputFile]) -> dict[str, Any]:
    """Turn the run input into handler values: file references → InputFile, inline table rows → Table."""
    out: dict[str, Any] = {}
    for name, value in values.items():
        if name in files:
            out[name] = files[name]
        # Among input items only a table is a list of objects, and an empty list is an empty table (a spectrum has bands).
        elif isinstance(value, list) and all(isinstance(row, dict) for row in value):
            out[name] = Table(rows=value)
        else:
            out[name] = value
    return out


def file_ref(value: Any) -> dict | None:
    """The input value is a file reference: exactly {fileId, sha256} or {institutionRef, sha256}."""
    if not isinstance(value, dict) or not isinstance(value.get("sha256"), str) or len(value) != 2:
        return None
    if isinstance(value.get("fileId"), str) or isinstance(value.get("institutionRef"), str):
        return value
    return None
