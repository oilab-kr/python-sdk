"""Model fingerprint, the same text the API pins from the spec's `weightFingerprints`.

The fingerprint covers the files outside the container image (weights, code bundles, settings) and the image digest.
It is recomputed for every run without a cache, so a changed weight file fails the run with FINGERPRINT_MISMATCH.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from .canonical import canonical_json, sha256_text

IMAGE_DIGEST_ENV = "OILAB_IMAGE_DIGEST"
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_rows(entries: Iterable[str], base: Path) -> list[dict]:
    """Rows for the spec's `weightFingerprints.files`: a file entry is one row, a folder gives one row per file inside.

    Names are the entry as written (a folder's files get `folder/relative/path`), always with `/`.
    """
    rows: list[dict] = []
    for entry in entries:
        path = base / entry
        if path.is_dir():
            for root, dirs, files in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                for name in sorted(files):
                    if name.endswith(".pyc"):
                        continue
                    found = Path(root) / name
                    relative = PurePosixPath(*found.relative_to(path).parts)
                    rows.append(_row("code-bundle", str(PurePosixPath(entry) / relative), found))
        elif path.is_file():
            rows.append(_row("weight", str(PurePosixPath(entry)), path))
        else:
            raise FileNotFoundError(f"model file not found: {entry}")
    return rows


def _row(kind: str, name: str, path: Path) -> dict:
    return {"kind": kind, "name": name, "sha256": file_sha256(path), "size": path.stat().st_size}


def image_digest(env: dict[str, str] | None = None) -> str | None:
    value = (env if env is not None else os.environ).get(IMAGE_DIGEST_ENV) or None
    if value is not None and not _DIGEST.match(value):
        raise ValueError(f"{IMAGE_DIGEST_ENV} must look like sha256:<64 hex>")
    return value


def _utf16(text: str) -> bytes:
    return text.encode("utf-16-be", "surrogatepass")


def fingerprint_text(image: str | None, rows: list[dict]) -> str | None:
    """None when there is neither an image nor a file (the API then refuses to run the model)."""
    if image is None and not rows:
        return None
    files = sorted(([row["name"], row["sha256"]] for row in rows), key=lambda pair: (_utf16(pair[0]), pair[1]))
    return canonical_json({"image": image, "files": files})


def model_fingerprint(image: str | None, rows: list[dict]) -> str | None:
    text = fingerprint_text(image, rows)
    return None if text is None else sha256_text(text)
