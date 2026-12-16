"""The example apps and the JSON bundle the developer guide quotes (examples/json/).

Expected values are the bundle's own files: the registration spec's rules decide what a run's input and output look like, and the worker must turn that input into that
output. The worker is run on the fake API, the same way test_worker.py runs it.
"""

import hashlib
import importlib
import json
import sys
from pathlib import Path

import pytest

from oilab import Worker, fingerprint
from oilab.canonical import canonical_sha256
from oilab.cli import main as cli_main
from support import MODELS as EXAMPLES
from support import PNG, load_worker, run_once, sha

BUNDLE = EXAMPLES / "json"
KOREAN_NAME_FINGERPRINT = "b688a791798bd2be829af5c64d291c62139ed0de10df5b66ef77e46b913d2053"
LEAF = "../detection/input/leaf.png"


def bundle(name: str, file: str):
    return json.loads((BUNDLE / name / file).read_text(encoding="utf-8"))


CASES = [
    # (id, folder, module, bundle, input files, output files the run uploads)
    ("detection", "detection", "app", "detection", {"image": ("input/leaf.png", PNG)}, {"overlay": "leaf.png"}),
    ("table-regression", "table-regression", "app", "table-regression", {}, {}),
    ("table-regression-command", "table-regression", "command_app", "table-regression", {}, {}),
    (
        "types",
        "types",
        "app",
        "types",
        {"photo": (LEAF, PNG), "attachment": ("input/notes.txt", "text/plain")},
        {"picture": "leaf.png", "report": None},
    ),
]


@pytest.mark.parametrize(("folder", "module", "name", "inputs", "uploads"), [case[1:] for case in CASES], ids=[c[0] for c in CASES])
def test_the_example_turns_the_documented_input_into_the_documented_output(monkeypatch, folder, module, name, inputs, uploads):
    worker = load_worker(monkeypatch, folder, module)
    files = {item: (EXAMPLES / folder / path, media) for item, (path, media) in inputs.items()}
    fake = run_once(worker, bundle(name, "input.json"), files)
    assert fake.bodies("fail") == []
    [complete] = fake.bodies("complete")
    assert complete["output"] == bundle(name, "output.json")
    # A result file is uploaded as written, and the report names it by SHA-256 only.
    for item, sample in uploads.items():
        reported = complete["output"][item]
        assert set(reported) == {"fileId", "sha256"}
        assert hashlib.sha256(fake.uploads[reported["fileId"]]).hexdigest() == reported["sha256"]
        if sample:
            assert reported["sha256"] == sha(EXAMPLES / "detection" / "input" / sample)
    assert sorted(fake.uploads) == sorted(f"out-{item}" for item in uploads)


def test_the_reported_hashes_match_the_documented_run_view(monkeypatch):
    worker = load_worker(monkeypatch, "detection", "app")
    leaf = EXAMPLES / "detection" / "input" / "leaf.png"
    fake = run_once(worker, bundle("detection", "input.json"), {"image": (leaf, PNG)})
    [complete] = fake.bodies("complete")
    run = bundle("detection", "run.json")
    assert complete["inputSha256"] == run["inputSha256"]
    assert complete["modelFingerprint"] == run["reportedModelFingerprint"] == run["pinnedModelFingerprint"]
    assert canonical_sha256(complete["output"]) == run["outputSha256"]


def test_a_spectrum_sent_as_a_file_gives_the_same_output_as_the_number_list(monkeypatch):
    worker = load_worker(monkeypatch, "types", "app")
    csv = EXAMPLES / "types" / "input" / "spectrum.csv"
    values = {**bundle("types", "input.json"), "spectrum": {"fileId": "file-spectrum", "sha256": sha(csv)}}
    files = {
        "photo": (EXAMPLES / "detection" / "input" / "leaf.png", PNG),
        "attachment": (EXAMPLES / "types" / "input" / "notes.txt", "text/plain"),
        "spectrum": (csv, "text/csv"),
    }
    fake = run_once(worker, values, files)
    assert fake.bodies("fail") == []
    assert fake.bodies("complete")[0]["output"] == bundle("types", "output.json")


@pytest.mark.parametrize("name", ["detection", "table-regression"])
def test_the_fingerprint_command_prints_the_documented_json_and_the_run_reports_it(monkeypatch, capsys, name):
    load_worker(monkeypatch, name, "app")
    assert cli_main(["fingerprint", "app:worker"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed == bundle(name, "fingerprint.json")
    # The command and the platform spec list the same files, and a run reports this fingerprint.
    spec = bundle(name, "spec.json")
    assert printed["weightFingerprints"] == spec["answers"]["weightFingerprints"]
    worker = importlib.import_module("app").worker
    files = {"image": (EXAMPLES / name / "input" / "leaf.png", PNG)} if name == "detection" else {}
    fake = run_once(worker, bundle(name, "input.json"), files, fingerprint=printed["fingerprint"])
    assert fake.bodies("complete")[0]["modelFingerprint"] == printed["fingerprint"]


def test_a_changed_model_file_changes_the_fingerprint(monkeypatch, tmp_path):
    # Negative contrast: the documented fingerprint belongs to exactly these bytes.
    folder = tmp_path / "copy"
    (folder / "model").mkdir(parents=True)
    source = EXAMPLES / "table-regression" / "model" / "coefficients.json"
    (folder / "model" / "coefficients.json").write_bytes(source.read_bytes())
    worker = Worker(model_files=["model/coefficients.json"], base_dir=folder)
    assert worker.fingerprint() == bundle("table-regression", "fingerprint.json")["fingerprint"]
    (folder / "model" / "coefficients.json").write_text('{"intercept": 8.6}', encoding="utf-8")
    assert worker.fingerprint() != bundle("table-regression", "fingerprint.json")["fingerprint"]


def test_the_command_receives_the_documented_json_for_a_csv_table(monkeypatch, tmp_path, capsys):
    worker = load_worker(monkeypatch, "table-regression", "command_app")
    copy = tmp_path / "received.json"
    # The documented program is wrapped so the test can see what the worker handed it.
    worker._registry.commands[None] = [  # noqa: SLF001
        sys.executable,
        "-c",
        "import os, shutil, runpy; shutil.copy(os.environ['OILAB_INPUT_JSON'], os.environ['RECEIVED']); runpy.run_path('predict.py')",
    ]
    monkeypatch.setenv("RECEIVED", str(copy))
    csv = EXAMPLES / "table-regression" / "input" / "samples.csv"
    documented = bundle("table-regression", "oilab-input-csv.json")
    values = {"samples": {"fileId": "file-samples", "sha256": documented["samples"]["sha256"]}}
    fake = run_once(worker, values, {"samples": (csv, "text/csv")})
    received = json.loads(copy.read_text(encoding="utf-8"))
    assert received["samples"]["path"].endswith("samples/samples.csv")
    received["samples"]["path"] = documented["samples"]["path"]
    assert received == documented
    assert fake.bodies("complete")[0]["output"] == bundle("table-regression", "output.json")


def test_a_command_gets_files_as_paths_and_writes_result_files_into_the_output_folder(monkeypatch, tmp_path):
    # Any program does: this one only copies the image to the output folder and writes the documented answer.
    stub = tmp_path / "stub.py"
    stub.write_text(
        "import json, os, shutil\n"
        "inputs = json.load(open(os.environ['OILAB_INPUT_JSON']))\n"
        "json.dump(inputs, open(os.environ['RECEIVED'], 'w'))\n"
        "shutil.copy(inputs['image']['path'], os.path.join(os.environ['OILAB_OUTPUT_DIR'], 'overlay.png'))\n"
        "shutil.copy(os.environ['ANSWER'], os.environ['OILAB_OUTPUT_JSON'])\n",
        encoding="utf-8",
    )
    (tmp_path / "weights.bin").write_bytes(b"w")
    monkeypatch.setenv("RECEIVED", str(tmp_path / "received.json"))
    monkeypatch.setenv("ANSWER", str(BUNDLE / "detection" / "oilab-output.json"))
    worker = Worker(model_files=["weights.bin"], base_dir=tmp_path, work_dir=tmp_path)
    worker.command(None, [sys.executable, str(stub)])
    leaf = EXAMPLES / "detection" / "input" / "leaf.png"
    fake = run_once(worker, bundle("detection", "input.json"), {"image": (leaf, PNG)})
    received = json.loads((tmp_path / "received.json").read_text(encoding="utf-8"))
    documented = bundle("detection", "oilab-input.json")
    assert received["image"]["path"].endswith("image/leaf.png")
    received["image"]["path"] = documented["image"]["path"]
    assert received == documented
    assert fake.bodies("fail") == []
    assert fake.bodies("complete")[0]["output"] == bundle("detection", "output.json")


def test_the_documented_command_output_fails_the_run_when_the_program_exits_with_an_error(monkeypatch, tmp_path):
    # Negative contrast: exit code is the success signal; an answer file alone does not count.
    stub = tmp_path / "stub.py"
    stub.write_text("import os, sys\nopen(os.environ['OILAB_OUTPUT_JSON'], 'w').write('{}')\nsys.exit(3)\n", encoding="utf-8")
    (tmp_path / "weights.bin").write_bytes(b"w")
    worker = Worker(model_files=["weights.bin"], base_dir=tmp_path, work_dir=tmp_path)
    worker.command(None, [sys.executable, str(stub)])
    fake = run_once(worker, {"a": 1}, {})
    assert fake.bodies("complete") == []
    assert [body["code"] for body in fake.bodies("fail")] == ["model-error"]


def test_the_documented_specs_name_the_same_items_the_handlers_read_and_return():
    # The example handlers use these item names; a renamed item in the spec must fail here.
    reads = {
        "detection": ({"image", "min_score"}, {"objects", "labels", "count", "overlay"}),
        "table-regression": ({"samples"}, {"brix", "rows"}),
    }
    for name, (inputs, outputs) in reads.items():
        answers = bundle(name, "spec.json")["answers"]
        assert {i["name"] for i in answers["inputs"] if "." not in i["name"]} == inputs
        assert {o["name"] for o in answers["outputs"] if "." not in o["name"]} == outputs
    types = bundle("types", "io.json")
    assert {i["name"] for i in types if i["direction"] == "input" and "." not in i["name"]} == set(bundle("types", "input.json"))
    assert {i["name"] for i in types if i["direction"] == "output" and "." not in i["name"]} == set(bundle("types", "output.json"))


def test_a_korean_file_name_gives_the_fingerprint_the_platform_computes(tmp_path):
    # The platform hashes JavaScript's JSON.stringify text, which keeps 가중치 as it is; Python's default json.dumps
    # escapes it and gives 762c119f….
    folder = tmp_path / "korean"
    folder.mkdir()
    (folder / "가중치.bin").write_bytes(b"\0")
    worker = Worker(model_files=["가중치.bin"], base_dir=folder)
    [row] = worker.file_rows()
    assert row["name"] == "가중치.bin"
    assert fingerprint.model_fingerprint(None, [{**row, "sha256": "0" * 64}]) == KOREAN_NAME_FINGERPRINT
    assert KOREAN_NAME_FINGERPRINT != "762c119f5a44ef920d9ee2a146a5a21c8c4bc49092bf8d39c8f7957eb19f800b"


def test_the_documented_fingerprint_snippet_equals_the_command_for_a_detection_spec():
    answers = bundle("detection", "spec.json")["answers"]["weightFingerprints"]
    assert fingerprint.model_fingerprint(answers["image"], answers["files"]) == bundle("detection", "fingerprint.json")["fingerprint"]


def test_the_example_json_names_a_file_item_the_upload_command_can_take():
    # `spec file add … @image-item.json`: the item is one entry of the spec's inputs, unchanged.
    spec = bundle("detection", "spec.json")
    assert bundle("detection", "image-item.json") == spec["answers"]["inputs"][0]
    assert bundle("detection", "image-item.json")["type"] == "image"


def test_the_reference_and_example_files_in_the_spec_are_the_bytes_the_folders_hold():
    # A wrong hash or size in a reference set must fail here, not only in a text comparison of the guide.
    leaf = EXAMPLES / "detection" / "input" / "leaf.png"
    answers = bundle("detection", "spec.json")["answers"]
    for set_name in ("examples", "referenceInputs"):
        image = answers[set_name][0]["files"]["image"]
        assert (image["sha256"], image["size"]) == (sha(leaf), leaf.stat().st_size), set_name
    for set_name in ("examples", "referenceOutputs"):
        overlay = answers[set_name][0]["files"]["overlay"]
        # The stand-in model copies the image: the overlay is the same bytes.
        assert (overlay["sha256"], overlay["size"]) == (sha(leaf), leaf.stat().st_size), set_name
    for name in ("detection", "table-regression"):
        for row in bundle(name, "spec.json")["answers"]["weightFingerprints"]["files"]:
            path = EXAMPLES / name / row["name"]
            assert (row["sha256"], row["size"]) == (sha(path), path.stat().st_size), row["name"]


def test_the_run_view_names_each_file_by_the_id_the_input_and_output_report():
    run = bundle("detection", "run.json")
    by_item = {(row["direction"], row["item"]): row for row in run["files"]}
    for direction, values in (("input", run["input"]), ("output", run["output"])):
        for item, value in values.items():
            if isinstance(value, dict):
                row = by_item[(direction, item)]
                assert (row["fileId"], row["sha256"]) == (value["fileId"], value["sha256"]), item
    assert {key[1] for key in by_item} == {"image", "overlay"}


def test_the_types_schema_asks_for_as_many_spectrum_bands_as_the_item_defines():
    items = bundle("types", "io.json")
    bands = next(item for item in items if item["name"] == "spectrum")["shape"]["bands"]
    numbers = bundle("types", "json-schema.json")["input"]["properties"]["spectrum"]["oneOf"][0]
    assert (numbers["minItems"], numbers["maxItems"]) == (bands, bands)
    assert len(bundle("types", "input.json")["spectrum"]) == bands


def test_the_command_example_names_a_result_file_the_stub_really_writes():
    # oilab-output.json says where the program wrote the overlay; the stub in the command test writes overlay.png.
    assert bundle("detection", "oilab-output.json")["overlay"]["file"] == "overlay.png"


def csv_file(tmp_path, text: str):
    path = tmp_path / "samples.csv"
    path.write_text(text, encoding="utf-8")
    return path


def run_samples_csv(monkeypatch, tmp_path, text: str, module: str = "app"):
    worker = load_worker(monkeypatch, "table-regression", module)
    path = csv_file(tmp_path, text)
    values = {"samples": {"fileId": "file-samples", "sha256": sha(path)}}
    return run_once(worker, values, {"samples": (path, "text/csv")})


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("temperature,moisture\n20\n", "input-unreadable"),  # a missing cell is None, float(None) is a TypeError
        ("temperature\n20\n", "input-unreadable"),  # a missing column
        ("temperature,moisture\n20,abc\n", "input-unreadable"),
        ("temperature,moisture\nNaN,0.1\n", "input-unreadable"),
        ("temperature,moisture\ninf,0.1\n", "input-unreadable"),
        ("temperature,moisture\n80,0.1\n", "unsupported-input"),  # above the temperature limit of 60
        ("temperature,moisture\n20,1.5\n", "unsupported-input"),
        ("temperature,moisture\n", "unsupported-input"),  # no rows
        ("temperature,moisture\n" + "20,0.1\n" * 101, "unsupported-input"),  # above maxRows of 100
    ],
    ids=["missing-cell", "missing-column", "not-a-number", "nan", "inf", "too-hot", "too-wet", "empty", "too-long"],
)
def test_a_csv_with_a_bad_cell_ends_the_run_with_the_documented_code(monkeypatch, tmp_path, text, code):
    fake = run_samples_csv(monkeypatch, tmp_path, text)
    assert fake.bodies("complete") == []
    assert [body["code"] for body in fake.bodies("fail")] == [code]


def test_a_csv_inside_the_limits_gives_the_same_value_as_the_inline_rows(monkeypatch, tmp_path):
    # Positive contrast for the rows above: the limits themselves (60 °C, 1.0, 100 rows) are accepted.
    fake = run_samples_csv(monkeypatch, tmp_path, "temperature,moisture\n20,0.1\n24,0.2\n")
    assert fake.bodies("complete")[0]["output"] == {"brix": 11.2, "rows": 2}
    edge = run_samples_csv(monkeypatch, tmp_path, "temperature,moisture\n60,1\n" + "-20,0\n" * 99)
    assert edge.bodies("fail") == [] and edge.bodies("complete")[0]["output"]["rows"] == 100


def test_the_command_program_refuses_the_same_bad_csv_cells(monkeypatch, tmp_path):
    for text in ("temperature,moisture\n20\n", "temperature,moisture\nNaN,0.1\n", "temperature,moisture\n80,0.1\n"):
        fake = run_samples_csv(monkeypatch, tmp_path, text, module="command_app")
        assert fake.bodies("complete") == []
        assert [body["code"] for body in fake.bodies("fail")] == ["model-error"]


@pytest.mark.parametrize("text", ["0.2,0.4,0.6", "0.2,0.4,0.6,0.8,1.0", "0.2,0.4,0.6,NaN", "0.2,abc,0.6,0.8", ""])
def test_a_spectrum_file_with_the_wrong_band_count_or_a_bad_number_is_unreadable(monkeypatch, tmp_path, text):
    worker = load_worker(monkeypatch, "types", "app")
    spectrum = tmp_path / "spectrum.csv"
    spectrum.write_text(text, encoding="utf-8")
    values = {**bundle("types", "input.json"), "spectrum": {"fileId": "file-spectrum", "sha256": sha(spectrum)}}
    files = {
        "photo": (EXAMPLES / "detection" / "input" / "leaf.png", PNG),
        "attachment": (EXAMPLES / "types" / "input" / "notes.txt", "text/plain"),
        "spectrum": (spectrum, "text/csv"),
    }
    fake = run_once(worker, values, files)
    assert fake.bodies("complete") == []
    assert [body["code"] for body in fake.bodies("fail")] == ["input-unreadable"]


def run_sheet_csv(monkeypatch, tmp_path, text: str):
    worker = load_worker(monkeypatch, "types", "app")
    sheet = tmp_path / "sheet.csv"
    sheet.write_text(text, encoding="utf-8")
    values = {**bundle("types", "input.json"), "sheet": {"fileId": "file-sheet", "sha256": sha(sheet)}}
    files = {
        "photo": (EXAMPLES / "detection" / "input" / "leaf.png", PNG),
        "attachment": (EXAMPLES / "types" / "input" / "notes.txt", "text/plain"),
        "sheet": (sheet, "text/csv"),
    }
    return run_once(worker, values, files)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("weight\n1001\n", "unsupported-input"),  # above allowed.max of sheet.weight (1000)
        ("weight\n-1\n", "unsupported-input"),
        ("weight\n" + "1\n" * 101, "unsupported-input"),  # above shape.maxRows (100)
        ("weight\nbad\n", "input-unreadable"),
        ("weight\nnan\n", "input-unreadable"),  # float("nan") is still NaN
        ("weight\ninf\n", "input-unreadable"),
        ("name,weight\na\n", "input-unreadable"),  # the weight cell is missing: None
        ("name\na\n", "input-unreadable"),  # the weight column is missing
    ],
    ids=["too-heavy", "negative", "too-long", "not-a-number", "nan", "inf", "missing-cell", "missing-column"],
)
def test_a_sheet_csv_outside_the_definition_ends_the_all_types_run_with_the_documented_code(monkeypatch, tmp_path, text, code):
    fake = run_sheet_csv(monkeypatch, tmp_path, text)
    assert fake.bodies("complete") == []
    assert [body["code"] for body in fake.bodies("fail")] == [code]


def test_a_sheet_csv_on_the_limits_is_accepted_by_the_all_types_example(monkeypatch, tmp_path):
    # Positive contrast: 0, 1000 and exactly 100 rows are inside the definition.
    fake = run_sheet_csv(monkeypatch, tmp_path, "weight\n0\n1000\n" + "1\n" * 98)
    assert fake.bodies("fail") == []
    assert len(fake.bodies("complete")[0]["output"]["result_table"]) == 100


def test_only_the_files_the_fingerprint_lists_change_it(tmp_path):
    rows = [{"kind": "weight", "name": "a.bin", "sha256": "1" * 64, "size": 5}]
    same = [{"kind": "other", "name": "a.bin", "sha256": "1" * 64, "size": 99, "note": "n"}]
    assert fingerprint.model_fingerprint(None, rows) == fingerprint.model_fingerprint(None, same)
    changed = [{**rows[0], "sha256": "2" * 64}]
    assert fingerprint.model_fingerprint(None, rows) != fingerprint.model_fingerprint(None, changed)
    # A file outside model_files can change without moving the fingerprint.
    (tmp_path / "w.bin").write_bytes(b"w")
    (tmp_path / "other.py").write_bytes(b"1")
    worker = Worker(model_files=["w.bin"], base_dir=tmp_path)
    before = worker.fingerprint()
    (tmp_path / "other.py").write_bytes(b"2")
    assert worker.fingerprint() == before
