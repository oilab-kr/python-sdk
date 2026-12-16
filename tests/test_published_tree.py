"""The folder the SDK guide is published as: every link of llms.txt, AGENTS.md and the chapters must open there.

A reader follows relative links such as `docs/guide/01-install.md` and `examples/json/detection/spec.json` from the
published address. They open only when the published folder keeps the package's own layout, so these tests lay the
package out, serve it, and follow the links the way a reader's tool does. The tool lives in the repository's `tools/`
and is absent from a published copy of the package, where these tests are skipped.
"""

import importlib.util
import shutil
import tarfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools" / "manual" / "sdk-guide" / "published_tree.py"
pytestmark = pytest.mark.skipif(not TOOL.is_file(), reason="the publishing tool is part of the repository only")


@pytest.fixture(scope="module")
def tree():
    spec = importlib.util.spec_from_file_location("published_tree", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def published(tree, tmp_path):
    out = tmp_path / "published"
    tree.assemble(ROOT, out)
    return out


def serve(folder: Path):
    handler = partial(SimpleHTTPRequestHandler, directory=str(folder))
    handler.log_message = lambda *args: None
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_a_folder_with_the_package_layout_opens_every_link(tree, published):
    assert tree.check(ROOT, str(published)) == []
    followed = {target for _, target in tree.linked_paths(ROOT)}
    # The links the review found dead: chapters, specs, apps, the input image and the test helpers.
    assert {
        "docs/guide/01-install.md",
        "examples/json/detection/spec.json",
        "examples/detection/app.py",
        "examples/detection/input/leaf.png",
        "tests/support.py",
        "tests/fake_api.py",
    } <= followed


def test_the_same_links_open_over_http_with_status_200(tree, published):
    server, base = serve(published)
    try:
        assert tree.check(ROOT, base) == []
        (published / "examples" / "json" / "detection" / "spec.json").unlink()
        problems = tree.check(ROOT, base)
    finally:
        server.shutdown()
    assert problems and all(line.startswith("404 examples/json/detection/spec.json") for line in problems)


def test_a_folder_that_renames_the_directories_answers_404_for_the_links(tree, published, tmp_path):
    # The first preview put the chapters in guide-md/ and the JSON in json/: llms.txt linked to docs/ and examples/.
    renamed = tmp_path / "renamed"
    (renamed / "guide-md").mkdir(parents=True)
    for page in (published / "docs" / "guide").glob("*.md"):
        shutil.copy(page, renamed / "guide-md" / page.name)
    shutil.copytree(published / "examples" / "json", renamed / "json")
    for name in ("llms.txt", "AGENTS.md"):
        shutil.copy(published / name, renamed / name)
    problems = tree.check(ROOT, str(renamed))
    assert any(line.startswith("404 docs/guide/01-install.md") for line in problems)
    assert any(line.startswith("404 examples/json/detection/spec.json") for line in problems)


def test_a_changed_file_is_reported_as_different(tree, published):
    (published / "docs" / "guide" / "01-install.md").write_text("stale", encoding="utf-8")
    assert any(line.startswith("differs docs/guide/01-install.md") for line in tree.check(ROOT, str(published)))


def test_the_source_archive_carries_what_the_guide_tells_a_reader_to_use(tree, published):
    with tarfile.open(published / "oilab-sdk-python-src.tar.gz") as archive:
        names = set(archive.getnames())
    for path in ("pyproject.toml", "src/oilab/worker.py", "docs/guide/01-install.md", "tests/support.py",
                 "tests/fake_api.py", "examples/detection/input/leaf.png", "AGENTS.md", "llms.txt"):
        assert f"oilab-sdk/{path}" in names, path


def test_the_published_folder_offers_no_platform_cli_file(tree, published):
    # The platform CLI has no distribution yet: nothing in the folder may promise or carry it.
    assert not (published / "oilab.js").exists()
    with tarfile.open(published / "oilab-sdk-python-src.tar.gz") as archive:
        assert not any(name.endswith("oilab.js") for name in archive.getnames())
