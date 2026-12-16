# 9. 로컬에서 시험하기

서버와 키가 없어도 핸들러를 시험할 수 있습니다. 위에서 아래로 단계가 깊어집니다. 이 안내의 예시 모델은 모두 이 순서로 시험합니다(`tests/test_examples.py`).

| 단계                    | 확인하는 것                                       | 필요한 것                                      |
| ----------------------- | ------------------------------------------------- | ---------------------------------------------- |
| 1. 핸들러 직접 호출     | 모델 코드가 입력 값에서 출력 값을 냄              | `pytest`, `tests/support.py`                   |
| 2. 가짜 API로 전체 흐름 | 받기, 파일 다운로드·업로드, 보고, 실패 코드, 지문 | `tests/fake_api.py`, `tests/support.py`        |
| 3. 정의와 값 검사       | 명세·입력·출력이 규칙에 맞음                      | `spec check`(CLI는 배포 준비 중), `jsonschema` |
| 4. 지문                 | 명세의 파일 줄과 명령의 출력이 같음               | `oilab-worker fingerprint`                     |

## 시험 파일 두 개

시험은 아래 두 파일로 시작합니다. 둘 다 이 SDK 소스의 `tests/`에 있고 필요한 `import`와 도우미가 모두 들어 있습니다. 내 프로젝트의 `tests/`로 복사하고(Apache License 2.0) `fake_api.py`도 같이 복사하세요. `MODELS`는 모델 폴더들이 든 폴더입니다. 시험은 SDK 폴더에서 `pytest tests/test_quickstart.py`로 돌립니다.

`tests/support.py`는 모델 폴더의 `app.py`를 불러오는 `load_worker`와, 입력 값을 실어 실행 하나를 받고 보고까지 돌리는 `run_once`를 줍니다. `run_once`는 SDK가 시험에서 쓰는 비공개 연결 부품(`worker._api`)을 가짜로 바꿉니다. 시험 안에서만 쓰세요.

```python file=tests/support.py
"""Helpers for testing a model without a server: load the model folder's worker and serve one run on the fake API.

Copy this file and `fake_api.py` into your project's `tests/` folder and point MODELS at the folder that holds your
model folders (the folders `oilab-worker` is run in). Chapter 9 of the developer guide quotes this file.
"""

import hashlib
import importlib
import sys
from pathlib import Path

import httpx

from fake_api import FakeApi
from oilab import Worker
from oilab._api import WorkerApi
from oilab.canonical import canonical_sha256

MODELS = Path(__file__).resolve().parent.parent / "examples"
PNG = "image/png"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_worker(monkeypatch, folder: str, module: str) -> Worker:
    """Import the model's own module from its own folder, the way `oilab-worker run <module>:worker` does."""
    monkeypatch.chdir(MODELS / folder)
    monkeypatch.syspath_prepend(str(MODELS / folder))
    for name in ("app", "command_app"):  # forget a module of the same name loaded by an earlier test
        sys.modules.pop(name, None)
    return importlib.import_module(module).worker


def run_once(worker: Worker, values: dict, files: dict[str, tuple[Path, str]], fingerprint: str | None = None) -> FakeApi:
    """Serve one run with these input values; `files` maps an input item to (path, media type)."""
    served = {
        item: {"name": path.name, "mediaType": media, "content": path.read_bytes(), "sha256": sha(path)}
        for item, (path, media) in files.items()
    }
    fingerprint = fingerprint or worker.fingerprint()
    attempt = {
        "id": "att-1",
        "attemptNo": 1,
        "runId": "run-1",
        "modelId": "model-1",
        "versionId": "ver-1",
        "purpose": "try",
        "input": values,
        "inputSha256": canonical_sha256(values),
        "modelFingerprint": fingerprint,
        "leaseToken": "t" * 43,
        "leaseSeconds": 60,
        "leaseExpiresAt": "2099-01-01T00:00:00Z",
        "runDeadlineAt": "2099-01-01T00:00:00Z",
    }
    model = {
        "id": "model-1",
        "name": "m",
        "status": "published",
        "currentVersionId": "ver-1",
        "concurrency": 1,
        "modelFingerprint": fingerprint,
    }
    fake = FakeApi(models=[model], attempts=[attempt], files=served)
    worker._api = lambda: WorkerApi(  # noqa: SLF001 - tests swap the network for the fake API
        "https://api.test",
        fake.key,
        transport=httpx.MockTransport(fake.api),
        storage_transport=httpx.MockTransport(fake.storage),
        retries=2,
        backoff=0,
    )
    assert worker.once() == "run-1"
    return fake
```

## 1. 핸들러를 직접 부르기

핸들러는 보통 함수이므로 입력 딕셔너리와 가짜 `ctx`만 주면 서버 없이 부를 수 있습니다. 파일은 `InputFile`로 만들어 줍니다. 실패 코드는 `HandlerError`를 받아 확인합니다. 아래가 `tests/test_quickstart.py` 전체이고 두 시험(핸들러 직접 호출, 가짜 API 전체 흐름)이 들어 있습니다.

```python file=tests/test_quickstart.py
"""The two tests chapter 9 starts with: call a handler directly, and serve one run on the fake API.

The expected values are written out here, not read back from the example's output: the stand-in detection model gives
the same boxes for the same image, and the regression value is `8.5 + 0.15 * 20 - 4.0 * 0.1` for one row.
"""

import importlib
from types import SimpleNamespace

import pytest

from oilab import HandlerError, InputFile
from support import MODELS, PNG, load_worker, run_once, sha


def test_a_handler_runs_without_any_server_when_given_input_files_and_a_stub_context(monkeypatch, tmp_path):
    load_worker(monkeypatch, "detection", "app")
    app = importlib.import_module("app")
    leaf = MODELS / "detection" / "input" / "leaf.png"
    image = InputFile(leaf, sha(leaf), PNG, "leaf.png", True)
    ctx = SimpleNamespace(
        progress=lambda value: None,
        raise_if_cancelled=lambda: None,
        output_path=lambda item, suffix="", media_type=None: tmp_path / f"{item}{suffix}",
    )
    result = app.detect({"image": image, "min_score": 0.6}, ctx, app.load())
    assert result.pop("overlay") == tmp_path / "overlay.png"
    assert (tmp_path / "overlay.png").read_bytes() == leaf.read_bytes()
    assert result == {
        "objects": [
            {"label": "fruit", "x1": 0.16, "y1": 0.14, "x2": 0.46, "y2": 0.44},
            {"label": "spot", "x1": 0.27, "y1": 0.14, "x2": 0.57, "y2": 0.44},
        ],
        "labels": [
            {"label": "fruit", "score": 0.875},
            {"label": "spot", "score": 0.75},
            {"label": "leaf", "score": 0.5312},
        ],
        "count": 2,
    }
    # A score threshold above every score leaves no objects; a text file is not an image.
    assert app.detect({"image": image, "min_score": 0.9}, ctx, app.load())["count"] == 0
    notes = MODELS / "types" / "input" / "notes.txt"
    with pytest.raises(HandlerError) as caught:
        app.detect({"image": InputFile(notes, sha(notes), "text/plain", "notes.txt", True)}, ctx, app.load())
    assert caught.value.code == "input-unreadable"


def test_a_one_row_table_gives_the_hand_computed_value(monkeypatch):
    worker = load_worker(monkeypatch, "table-regression", "app")
    fake = run_once(worker, {"samples": [{"temperature": 20, "moisture": 0.1}]}, files={})
    assert fake.bodies("fail") == []
    [complete] = fake.bodies("complete")
    assert complete["output"] == {"brix": 11.1, "rows": 1}  # 8.5 + 0.15 * 20 - 4.0 * 0.1
```

- 기대값은 모델이 낸 값을 그대로 베끼지 말고 계획에서 정한 값(손으로 계산한 값)을 쓰세요. 표 회귀 예시의 `11.1`은 `8.5 + 0.15×온도 − 4.0×수분`입니다(두 행이면 평균 `11.2`). 탐지 예시는 이미지의 SHA-256으로 값을 정하는 가짜 모델이라, 이 값은 같은 이미지가 같은 결과를 내는지만 확인합니다.
- 부정 대조를 함께 두세요. 범위 밖 값, 잘못된 파일, 빈 표, CSV의 빠진 셀·`NaN`에서 `HandlerError`가 나는지 확인합니다. 예시 앱의 시험은 `tests/test_examples.py`에 있습니다.

## 2. 가짜 API로 전체 흐름 시험

SDK 소스의 `tests/fake_api.py`는 워커 노드 쪽 API와 파일 저장소를 메모리에서 흉내 냅니다. 요청 본문을 실제 API처럼 엄격히 검사하므로 필드가 하나 틀려도 시험이 실패합니다. 위 `test_a_one_row_table_gives_the_hand_computed_value`가 `run_once`로 한 행을 넣고 보고한 출력을 손으로 계산한 값과 비교합니다.

- `fake.bodies("complete")`가 완료 보고, `fake.bodies("fail")`이 실패 보고, `fake.uploads`가 올라간 결과 파일입니다.
- 가짜 API는 출력이 딕셔너리인지만 확인하고 값이 정의에 맞는지는 보지 않습니다. 값은 3단계로 따로 검사하세요.
- 가짜 API는 입력의 지문(`inputSha256`)과 모델 지문을 요청에 싣습니다. 일부러 파일을 바꾸면 보고한 `modelFingerprint`가 달라지는지도 확인할 수 있습니다.
- 실패 시험은 핸들러가 `HandlerError`를 내게 하고 `fake.bodies("fail")`의 `code`를 봅니다.

## 3. 정의와 값 검사

명세 JSON은 로컬에서 검사합니다. 지금은 SDK에 든 편집기용 Schema로 형식을 보고, 플랫폼 CLI의 `spec check`는 배포 준비 중입니다([3장](03-io-spec.md#등록하기-전에-규칙-검사)).

```sh
# 플랫폼 CLI(배포 준비 중): 지금은 OILAB 운영자가 실행합니다. SDK 폴더에서, 내 명세 파일의 경로를 줍니다
oilab research-model spec check examples/json/detection/spec.json --json
```

입력·출력 값이 정의에 맞는지는 실행 버전의 `jsonSchema`로 검사합니다. 등록 전에는 이 저장소의 `examples/json/<모델>/json-schema.json`처럼 항목 목록에서 파생한 파일을 씁니다. 내 모델의 파일을 얻는 방법은 [3장](03-io-spec.md#등록하기-전에-내-모델의-파생-schema-얻기)에, 검사하는 코드는 [5장](05-outputs.md#돌려줄-값을-같은-파일로-시험)에 있습니다.

## 4. 지문 확인

모델 폴더에서 낸 `oilab-worker fingerprint`의 `weightFingerprints`가 등록명세의 `answers.weightFingerprints`와 같아야 합니다. 지문은 파일의 이름·SHA-256과 이미지 다이제스트로만 계산하므로, 파일 내용이나 이름이 다르거나 파일이 빠지면 값이 달라지고 그 실행은 `FINGERPRINT_MISMATCH`로 끝납니다. `size`·`kind`·`note`만 다른 것은 지문을 바꾸지 않습니다([8장](08-fingerprint-spec.md#지문-명령)). 지문 목록에 없는 파일은 바꿔도 지문이 그대로입니다.

다음 장은 [10. 운영에 연결하기](10-connect.md)입니다.
