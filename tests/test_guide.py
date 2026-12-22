"""The developer guide (docs/guide) against the files it quotes and the code it runs.

A guide that quotes code or JSON that no longer matches the package fails here, so the PDF and the Markdown say what the
package does. The quoted files are checked by tests/test_examples.py.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from guide_snippets import GUIDE, PACKAGE, expected, parse_blocks, split_target

PAGES = sorted(GUIDE.glob("*.md"))
# The same words the manual template refuses in a PDF: a guide page must not carry a machine's own address or path.
FORBIDDEN = re.compile(r"/(?:home|Users)/|github\.com(?!/oilab-kr/python-sdk)|localhost|127\.0\.0\.1")


def slugs(path):
    out = set()
    for line in path.read_text(encoding="utf-8").split("\n"):
        match = re.match(r"^#{1,6}\s+(.*)$", line)
        if match:
            title = re.sub(r"[`*]", "", match[1]).strip().lower()
            out.add(re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", title)))
    return out


def blocks_of(page):
    return parse_blocks(page)


def test_the_guide_has_every_chapter_in_order():
    names = [page.name for page in PAGES]
    assert names == ["00-overview.md", "01-install.md", "02-handler.md", "03-io-spec.md", "04-inputs.md", "05-outputs.md", "06-non-python.md",
                     "07-failures.md", "08-fingerprint-spec.md", "09-local-test.md", "10-connect.md", "11-check-run.md", "README.md"]


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_quoted_blocks_hold_what_their_source_holds(page):
    quoted = [block for block in blocks_of(page) if "file" in block.attrs]
    for block in quoted:
        want, as_json = expected(block)
        label = f"{page.name}:{block.line} {block.attrs['file']}"
        if as_json:
            assert json.loads(block.text) == json.loads(want), label
        else:
            assert block.text == want, label + " (run: uv run python tests/guide_snippets.py)"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_every_json_block_parses_and_every_python_block_compiles(page):
    for block in blocks_of(page):
        label = f"{page.name}:{block.line}"
        if block.lang == "json":
            json.loads(block.text)
        elif block.lang == "python":
            compile(block.text, label, "exec")


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_runnable_blocks_print_the_value_the_guide_says(page):
    for block in blocks_of(page):
        if "exec" not in block.attrs:
            continue
        done = subprocess.run([sys.executable, "-I", "-c", block.text], cwd=PACKAGE / block.attrs["exec"],
                              capture_output=True, text=True, check=True)
        # `expect=` names the file relative to the folder the block runs in, as a reader at that folder would.
        name, _, pointer = block.attrs["expect"].partition("#")
        path = PACKAGE / block.attrs["exec"] / name
        value = json.loads(path.read_text(encoding="utf-8"))
        for key in pointer.split("."):
            value = value[key]
        assert done.stdout.strip() == value, f"{page.name}:{block.line}"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_links_and_example_paths_point_at_something(page):
    text = page.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"^[a-z]+:", target):
            continue
        name, _, anchor = target.partition("#")
        path = (page.parent / name).resolve() if name else page
        assert path.exists(), f"{page.name}: {target}"
        if anchor:
            assert anchor in slugs(path), f"{page.name}: {target}"
    for path in re.findall(r"`((?:examples|tests|src)/[\w./-]+)`", text):
        if "<" in path:
            continue
        assert (PACKAGE / path.rstrip("/")).exists(), f"{page.name}: {path}"


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_a_page_carries_no_machine_address_or_path(page):
    found = FORBIDDEN.search(page.read_text(encoding="utf-8"))
    assert found is None, f"{page.name}: {found and found[0]}"


def test_a_stale_quote_would_be_caught(tmp_path):
    # Negative contrast: the check compares text, so a changed source line shows up as a difference.
    block = next(b for b in blocks_of(GUIDE / "02-handler.md") if "file" in b.attrs)
    want, _ = expected(block)
    assert block.text == want
    assert block.text != want.replace("detect", "detected", 1)


AGENT_FILES = [PACKAGE / "AGENTS.md", PACKAGE / "llms.txt"]


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda path: path.name)
def test_agent_docs_link_only_to_files_that_exist(path):
    text = path.read_text(encoding="utf-8")
    targets = re.findall(r"\]\(([^)\s]+)\)", text)
    assert targets
    for target in targets:
        assert (path.parent / target.partition("#")[0]).exists(), f"{path.name}: {target}"
    assert FORBIDDEN.search(text) is None


def tracked_files() -> set[str]:
    """Files of the package a release carries: the git index when this is a checkout, else every file on disk."""
    listed = subprocess.run(["git", "ls-files", "-z", "--", "."], cwd=PACKAGE, capture_output=True, text=True)
    if listed.returncode == 0 and listed.stdout:
        return set(filter(None, listed.stdout.split("\0")))
    skipped = {".venv", "__pycache__", ".pytest_cache", "node_modules", "dist"}
    return {
        str(path.relative_to(PACKAGE))
        for path in PACKAGE.rglob("*")
        if path.is_file() and not skipped & set(path.relative_to(PACKAGE).parts)
    }


def listed_in_llms() -> set[str]:
    return set(re.findall(r"\]\(([^)\s#]+)", (PACKAGE / "llms.txt").read_text(encoding="utf-8")))


def test_llms_txt_lists_every_guide_chapter_the_agent_rules_and_every_example_file():
    listed = listed_in_llms()
    assert {f"docs/guide/{page.name}" for page in PAGES} <= listed
    assert {"AGENTS.md", "docs/handlers.md", "docs/cli.md", "docs/troubleshooting.md"} <= listed
    # An agent that follows only this index must reach every example file (apps, models, inputs, JSON) and the
    # test helpers the guide copies, not just the specs.
    carried = {path for path in tracked_files() if path.startswith("examples/")}
    assert carried - listed == set(), "examples missing from llms.txt"
    assert {"tests/support.py", "tests/fake_api.py", "tests/test_quickstart.py"} <= listed


def test_every_file_the_agent_docs_and_chapters_point_at_is_part_of_the_release():
    # A file that exists only in a working copy would be a dead link in what is published.
    carried = tracked_files()
    sources = [PACKAGE / "AGENTS.md", PACKAGE / "llms.txt", *PAGES]
    for source in sources:
        for target in re.findall(r"\]\(([^)\s]+)\)", source.read_text(encoding="utf-8")):
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                continue
            path = (source.parent / target.partition("#")[0]).resolve().relative_to(PACKAGE)
            assert str(path) in carried, f"{source.name}: {target}"


COMMAND_LINE = re.compile(r"^(?:#.*|oilab-worker .*)$")


def shell_commands(page: Path) -> list[str]:
    return [
        line.strip()
        for block in blocks_of(page)
        if block.lang == "sh"
        for line in block.body
        if COMMAND_LINE.match(line.strip()) and not line.strip().startswith("#")
    ]


REFERENCE = [*sorted((PACKAGE / "docs").glob("*.md")), PACKAGE / "README.md"]


@pytest.mark.parametrize("path", [*PAGES, *REFERENCE, PACKAGE / "AGENTS.md"], ids=lambda path: path.name)
def test_the_commands_name_files_that_exist(path):
    for command in shell_commands(path):
        # Paths in a command are written for the SDK folder.
        for word in command.split():
            word = word.lstrip("@")
            if word.startswith(("examples/", "tests/")) and "<" not in word:
                assert (PACKAGE / word).exists(), f"{path.name}: {command}"


def test_the_agent_rules_and_the_connect_chapter_name_both_key_variables():
    for text in ((PACKAGE / "AGENTS.md").read_text(encoding="utf-8"), (GUIDE / "10-connect.md").read_text(encoding="utf-8")):
        assert "`OILAB_SERVICE_KEY_FILE`" in text and "`OILAB_SERVICE_KEY`" in text
        assert "하나만" in text and "두 변수를 함께 설정하면 요청을 보내지 않습니다" in text


def test_the_agent_order_checks_the_final_spec_after_the_fingerprint_is_in_it():
    steps = re.findall(r"^(\d+)\. (.*)$", (PACKAGE / "AGENTS.md").read_text(encoding="utf-8").split("## 규칙")[0], re.M)
    names = {number: text for number, text in steps}
    fingerprint_step = next(int(n) for n, t in names.items() if "oilab-worker fingerprint" in t)
    final_check = next(int(n) for n, t in names.items() if "최종 명세를 검사" in t)
    handoff = next(int(n) for n, t in names.items() if "사람에게 넘깁니다" in t)
    assert fingerprint_step < final_check < handoff


def test_the_formats_and_runnable_combinations_are_written_down_where_the_spec_is_explained():
    text = (GUIDE / "03-io-spec.md").read_text(encoding="utf-8")
    for value in ("image/png", "image/jpeg", "image/webp", "text/csv", "text/plain", "application/pdf"):
        assert f"`{value}`" in text
    for value in ("image/tiff", "application/x-nifti"):
        assert value not in text.split("## 실행할 수 있는 파일 형식")[0]
    assert "summary-pending" in text and "RESEARCH_MODEL_NOT_RUNNABLE" in text
    # The scope gate answers 403 now; the old pre-gate reason must not be taught.
    assert "RESEARCH_MODEL_RUN_SCOPE_DENIED" in text and "scope-pending" not in text


def test_the_fingerprint_chapter_uses_the_sdk_function_not_a_hand_written_json_dump():
    text = (GUIDE / "08-fingerprint-spec.md").read_text(encoding="utf-8")
    assert "oilab.fingerprint import model_fingerprint" in text
    assert "json.dumps" not in "\n".join(block.text for block in blocks_of(GUIDE / "08-fingerprint-spec.md") if block.lang == "python")


def test_the_agent_rules_name_the_four_failure_codes_the_sdk_accepts():
    from oilab.values import WORKER_ERROR_CODES

    text = (PACKAGE / "AGENTS.md").read_text(encoding="utf-8")
    assert all(f"`{code}`" in text for code in WORKER_ERROR_CODES)
    assert len(WORKER_ERROR_CODES) == 4


RUNNABLE_TYPES = {"image/png", "image/jpeg", "image/webp", "text/csv", "text/plain", "application/pdf"}


@pytest.mark.parametrize("path", [*PAGES, *REFERENCE, PACKAGE / "AGENTS.md", PACKAGE / "llms.txt"], ids=lambda path: path.name)
def test_no_page_offers_a_file_format_the_run_upload_refuses(path):
    # A media type may be named only as a refused one (the sentence says it is rejected) or as a runnable one.
    for line in path.read_text(encoding="utf-8").split("\n"):
        for found in re.findall(r"(?<![\w/.])(?:image|application|text)/[a-z0-9.+-]+(?![\w/])", line):
            # Only the format chapter may name a refused type, in the sentence that says it is refused.
            refused = path.name == "03-io-spec.md" and any(word in line for word in ("받지 않", "FILE_TYPE_NOT_ALLOWED"))
            assert found in RUNNABLE_TYPES or refused, f"{path.name}: {line.strip()}"


# ---------- what the guide tells an institution: only what it can do, stated without reservation ----------

ALL_TEXT = [*PAGES, *REFERENCE, PACKAGE / "AGENTS.md", PACKAGE / "llms.txt"]
# The platform CLI has no distribution (apps/cli is private), so no page may name one of its commands.
PLATFORM_CLI = re.compile(
    r"oilab (?:research-model|login|guide|worker)\b|플랫폼 CLI|research-model worker|spec (?:check|schema|save|file add)\b"
    r"|version (?:show|create)\b|run (?:show|wait|create|file)\b|example run\b|oilab\.js|Node\.js 22"
)
# Owner's wording rule for the guide: no "not decided yet", "coming soon" or "may change" phrases.
TENTATIVE = re.compile(r"배포 준비|준비 중|미정|아직|정해지지 않|정해지는 대로|채울|채움|보낼 때|예정|추후|바뀔 수|지금")


def spec_outputs(model: str) -> dict[str, dict]:
    answers = json.loads((PACKAGE / "examples" / "json" / model / "spec.json").read_text(encoding="utf-8"))["answers"]
    return {item["name"]: item for item in answers["outputs"] if "." not in item["name"]}


@pytest.mark.parametrize("path", ALL_TEXT, ids=lambda path: path.name)
def test_no_page_names_a_platform_cli_command_or_a_tentative_phrase(path):
    for line in path.read_text(encoding="utf-8").split("\n"):
        assert not PLATFORM_CLI.search(line), f"{path.name}: {line.strip()}"
        assert not TENTATIVE.search(line), f"{path.name}: {line.strip()}"


def test_the_wording_check_catches_the_phrases_and_leaves_plain_facts():
    for line in ("oilab research-model spec check spec.json", "플랫폼 CLI는 배포 준비 중", "`run show`로 봅니다"):
        assert PLATFORM_CLI.search(line), line
    for line in ("이 기능은 준비 중입니다", "배포 방식은 정해지는 대로 알립니다", "모델은 바뀔 수 있습니다", "지금은 운영자가 합니다"):
        assert TENTATIVE.search(line), line
    for line in ("oilab-worker run app:worker", "실행 중계가 꺼져 있으면 503으로 응답합니다", "임시 폴더", "정해진 횟수만큼"):
        assert not PLATFORM_CLI.search(line) and not TENTATIVE.search(line), line


def test_the_connect_chapter_explains_service_key_permissions_and_interactive_login():
    text = (GUIDE / "10-connect.md").read_text(encoding="utf-8")
    assert "서비스 키로 할 수 있는 일은 OILAB의 권한 규칙이 정합니다" in text
    assert "모델 처리 권한" in text and "로그인이 필요" in text


def test_the_core_output_chapter_8_names_is_a_comparable_output_of_that_spec():
    text = (GUIDE / "08-fingerprint-spec.md").read_text(encoding="utf-8")
    name, rule = re.search(r"탐지 예시의 핵심 출력 `(\w+)`는 `compare`가 `(\w+)`", text).groups()
    assert rule != "none" and spec_outputs("detection")[name]["compare"] == rule
    # Negative contrast: an output with compare "none" could not make the version KPI eligible.
    assert spec_outputs("detection")["labels"].get("compare", "none") == "none"


def test_the_handoff_step_does_not_ask_for_a_file_that_exists_only_after_registration():
    text = (PACKAGE / "AGENTS.md").read_text(encoding="utf-8").split("## 규칙")[0]
    handoff = next(line for line in text.split("\n") if "사람에게 넘깁니다" in line)
    assert "명세 파일" in handoff and "예시 입력 파일" in handoff
    # The run version's jsonSchema exists only once the operator has made the version: it is what to compare with, not what to hand over.
    assert "jsonSchema" in handoff and "정본" in handoff and "초안" in handoff


def test_the_example_function_quotes_say_what_the_excerpt_leaves_out():
    for page in PAGES:
        lines = page.read_text(encoding="utf-8").split("\n")
        for block in blocks_of(page):
            target = block.attrs.get("file", "")
            if "::" in target and target.startswith("examples/"):
                before = "\n".join(lines[max(0, block.line - 5) : block.line - 1])
                assert "위쪽에 있습니다" in before, f"{page.name}:{block.line} quotes only {target.split('::')[1]}"


def test_the_failure_chapter_example_returns_every_required_output_of_the_regression_spec():
    import ast

    block = next(b for b in blocks_of(GUIDE / "07-failures.md") if "resource-exhausted" in b.text)
    returns = [node for node in ast.walk(ast.parse(block.text)) if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict)]
    keys = {key.value for node in returns for key in node.value.keys}
    required = {name for name, item in spec_outputs("table-regression").items() if item["required"]}
    assert keys == required


def test_the_handler_reference_agrees_with_the_platform_on_file_limits_and_failure_codes():
    text = (PACKAGE / "docs" / "handlers.md").read_text(encoding="utf-8")
    assert "고정한 파일 크기 상한은 없고" not in text and "50MiB" in text
    # A refused upload is a worker failure; only the values of the finished report are OUTPUT_INVALID.
    assert "WORKER_FAILED" in text and "points" in text and "준비 중입니다" not in text.split("결과를 미리 검사하는")[1].split("\n")[0]


def test_the_small_rules_the_review_asked_to_spell_out_are_spelled_out():
    chapters = {path.name: path.read_text(encoding="utf-8") for path in PAGES}
    assert "too-large" in chapters["03-io-spec.md"] and "CSV 파일로 올려야" in chapters["03-io-spec.md"]
    assert "CSV 파일로 올려야" in chapters["04-inputs.md"]
    assert "영문·숫자로 시작" in chapters["08-fingerprint-spec.md"]
    assert "파일 ID가 바뀌면" in chapters["11-check-run.md"]
    assert "size" in chapters["09-local-test.md"] and "kind" in chapters["09-local-test.md"]
    assert "목록에 없는 파일" in (PACKAGE / "AGENTS.md").read_text(encoding="utf-8")


def python_with_jsonschema() -> str | None:
    for candidate in (sys.executable, "/usr/bin/python3", "python3"):
        probe = subprocess.run([candidate, "-c", "import jsonschema"], capture_output=True)
        if probe.returncode == 0:
            return candidate
    return None


def test_the_schema_check_snippets_print_ok_for_the_examples_and_not_for_a_broken_spec(tmp_path):
    python = python_with_jsonschema()
    if python is None:
        pytest.skip("no interpreter with jsonschema (pip install jsonschema)")
    snippets = [
        block.text
        for page in (GUIDE / "03-io-spec.md", GUIDE / "05-outputs.md")
        for block in blocks_of(page)
        if block.lang == "python" and "jsonschema" in block.text
    ]
    assert len(snippets) == 2
    for snippet in snippets:
        done = subprocess.run([python, "-c", snippet], cwd=PACKAGE, capture_output=True, text=True, check=True)
        assert done.stdout.strip() == "ok"
    # Negative contrast: the spec snippet reports an error for a spec without its name.
    spec = json.loads((PACKAGE / "examples" / "json" / "detection" / "spec.json").read_text(encoding="utf-8"))
    del spec["answers"]["name"]
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(spec), encoding="utf-8")
    bad = snippets[0].replace("examples/json/detection/spec.json", str(broken))
    done = subprocess.run([python, "-c", bad], cwd=PACKAGE, capture_output=True, text=True, check=True)
    assert done.stdout.strip() != "ok"


# ---------- the overview, the agent box and the public API host ----------

OVERVIEW = GUIDE / "00-overview.md"
README = GUIDE / "README.md"
REPOSITORY = "https://github.com/oilab-kr/python-sdk"
API_HOST = "api.oilab.kr"
# What a page may carry as a real address: the public API host and nothing else of the platform's domain.
OILAB_HOST = re.compile(r"(?<![\w.-])(?:[\w-]+\.)*oilab\.kr(?![\w-]|\.\w)")


def test_the_overview_quotes_the_detection_pair_the_chapters_use():
    quoted = {block.attrs["file"] for block in blocks_of(OVERVIEW) if "file" in block.attrs}
    # The quoted-file test above compares each block with its file, so the pair cannot drift from examples/json.
    assert {"examples/json/detection/input.json", "examples/json/detection/output.json"} <= quoted
    text = OVERVIEW.read_text(encoding="utf-8")
    assert "{fileId, sha256}" in text


def test_the_overview_names_the_four_failure_codes_and_the_test_command_of_chapter_9():
    from oilab.values import WORKER_ERROR_CODES

    text = OVERVIEW.read_text(encoding="utf-8")
    assert all(f"`{code}`" in text for code in WORKER_ERROR_CODES)
    assert "pytest tests/test_quickstart.py" in (GUIDE / "09-local-test.md").read_text(encoding="utf-8")
    assert "pytest tests/test_quickstart.py" in text
    for chapter in ("02-handler", "03-io-spec", "04-inputs", "05-outputs", "07-failures", "09-local-test", "10-connect"):
        assert f"]({chapter}.md" in text, chapter


def test_the_overview_handler_is_short_and_uses_only_the_chapter_2_api():
    handler = next(block for block in blocks_of(OVERVIEW) if block.lang == "python")
    code = [line for line in handler.body if line.strip()]
    assert len(code) <= 14
    two = (GUIDE / "02-handler.md").read_text(encoding="utf-8")
    for name in ("Worker(model_files=", "@worker.handler()", "ctx.output_path(", "worker.run()"):
        assert name in handler.text and name in two, name


def test_the_guide_readme_and_the_agent_files_carry_the_same_repository_note():
    text = README.read_text(encoding="utf-8")
    assert "AI 에이전트·개발자용 원문" in text and REPOSITORY in text
    assert "AGENTS.md" in text and "llms.txt" in text and "AI 에이전트에게는 이 저장소를 주면 됩니다" in text
    assert text.index("AI 에이전트·개발자용 원문") < text.index("## 읽는 순서")
    assert REPOSITORY in (PACKAGE / "llms.txt").read_text(encoding="utf-8")


def package_text_files():
    skipped = {".venv", "__pycache__", ".pytest_cache", "node_modules", "dist"}
    for path in sorted(PACKAGE.rglob("*")):
        if path.is_file() and path.suffix in {".md", ".txt", ".py", ".json", ".toml"} and not skipped & set(path.relative_to(PACKAGE).parts):
            yield path


def test_only_the_public_api_host_appears_as_a_platform_address_in_the_package():
    # The platform's other hosts (portal, back office) and any account or infrastructure address stay out of a published copy.
    for path in package_text_files():
        for found in OILAB_HOST.findall(path.read_text(encoding="utf-8")):
            assert found == API_HOST, f"{path.relative_to(PACKAGE)}: {found}"


def test_the_host_check_catches_the_other_platform_hosts():
    # Negative contrast: the exception is exactly one host.
    domain = "oilab" + ".kr"  # not written whole, so this file passes its own scan
    others = [f"portal.{domain}", f"admin.{domain}", domain, f"api2.{domain}"]
    found = OILAB_HOST.findall(" ".join([*others[:3], f"{API_HOST}/v1", f"{API_HOST}.example.org", others[3]]))
    assert found == [*others[:3], API_HOST, others[3]]
    assert [host for host in found if host != API_HOST] == others


def test_the_connect_chapter_gives_the_api_host_and_keeps_the_file_storage_blank():
    text = (GUIDE / "10-connect.md").read_text(encoding="utf-8")
    assert f"| OILAB API   | `{API_HOST}`" in text
    assert f"export OILAB_API_URL=https://{API_HOST}" in text
    assert "{API 주소}" not in "".join(path.read_text(encoding="utf-8") for path in package_text_files() if path.suffix == ".md")
    assert "{파일 저장소 주소}" in text  # the file storage host is still told with the guide
    for path in (PACKAGE / "AGENTS.md", PACKAGE / "llms.txt", PACKAGE / "README.md", PACKAGE / "docs" / "configuration.md"):
        assert API_HOST in path.read_text(encoding="utf-8"), path.name
