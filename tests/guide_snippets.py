"""Fenced code blocks of the developer guide that quote a file of this package.

A block opened with ```lang file=<path>[#a.b.0][::name]``` must hold exactly that file (or that part of it):

  file=examples/detection/app.py                 the whole file
  file=examples/json/detection/spec.json#answers.inputs   the JSON value found by following these keys
  file=tests/test_examples.py::run_once          one top-level function or class, decorators included

`uv run python tests/guide_snippets.py` rewrites every such block from its file; test_guide.py checks them.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent
GUIDE = PACKAGE / "docs" / "guide"
OPEN = re.compile(r"^(?P<indent> {0,3})(?P<fence>`{3,})(?P<lang>[\w+-]*)[ \t]*(?P<attrs>.*)$")


@dataclass
class Block:
    path: Path
    line: int  # 1-based line of the opening fence
    lang: str
    attrs: dict[str, str]
    body: list[str]
    end: int  # index of the closing fence line

    @property
    def text(self) -> str:
        return "\n".join(self.body)


def parse_blocks(path: Path) -> list[Block]:
    lines = path.read_text(encoding="utf-8").split("\n")
    found: list[Block] = []
    index = 0
    while index < len(lines):
        match = OPEN.match(lines[index])
        if not match:
            index += 1
            continue
        fence = match["fence"]
        end = index + 1
        while end < len(lines) and not re.match(rf"^ {{0,3}}{fence}[ \t]*$", lines[end]):
            end += 1
        attrs = dict(part.split("=", 1) for part in match["attrs"].split() if "=" in part)
        found.append(Block(path, index + 1, match["lang"], attrs, lines[index + 1 : end], end))
        index = end + 1
    return found


def split_target(target: str) -> tuple[Path, str | None, str | None]:
    pointer = name = None
    if "::" in target:
        target, name = target.split("::", 1)
    if "#" in target:
        target, pointer = target.split("#", 1)
    return PACKAGE / target, pointer, name


def follow(value, pointer: str):
    for key in pointer.split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def top_level_source(source: str, name: str) -> str:
    lines = source.split("\n")
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            return "\n".join(lines[first - 1 : node.end_lineno])
    raise KeyError(name)


def expected(block: Block) -> tuple[str, bool]:
    """The text the block must hold and whether it is compared as JSON (formatting free)."""
    path, pointer, name = split_target(block.attrs["file"])
    text = path.read_text(encoding="utf-8")
    if name:
        return top_level_source(text, name), False
    if pointer:
        return json.dumps(follow(json.loads(text), pointer), ensure_ascii=False, indent=2), True
    return text.rstrip("\n"), block.lang == "json"


def sync(path: Path, force: bool = False) -> bool:
    """Rewrite the blocks of one guide file from their sources. True when the file changed."""
    lines = path.read_text(encoding="utf-8").split("\n")
    changed = False
    for block in reversed(parse_blocks(path)):
        if "file" not in block.attrs:
            continue
        text, as_json = expected(block)
        new = text.split("\n")
        # The formatter may lay JSON out differently from the source file; equal values are left as they are.
        if not force and as_json and block.body and json.loads(block.text) == json.loads(text):
            continue
        if new != block.body:
            lines[block.line : block.end] = new
            changed = True
    if changed:
        path.write_text("\n".join(lines), encoding="utf-8")
    return changed


if __name__ == "__main__":
    force = "--force" in sys.argv  # also lay JSON out as the source file does (the formatter may undo this)
    for guide in sorted(GUIDE.glob("*.md")):
        if sync(guide, force):
            print(f"updated {guide.relative_to(PACKAGE)}", file=sys.stderr)
