# 연동 전에 먼저 볼 것

모델을 OILAB에 연결하기 전에 모델이 받고 내는 값, 핸들러의 꼴, 지킬 규칙, 준비할 것을 한 번에 봅니다. 연동하지 않고 읽어도 됩니다. 이 글은 3·4·5·7·9·10장을 줄인 것이고, 자세한 내용과 이유는 각 장에 있습니다.

## 모델이 받고 내는 값

입력은 실행 요청이 모델에 주는 값, 출력은 모델이 돌려주는 값입니다. 항목마다 이름과 타입을 등록명세의 정의 JSON에 적습니다([3장](03-io-spec.md#타입)).

| 입력 타입      | 실행 입력의 값          | 핸들러가 받는 값           |
| -------------- | ----------------------- | -------------------------- |
| `image`·`file` | 파일 `{fileId, sha256}` | `InputFile`                |
| `table`        | 행 목록 또는 CSV 파일   | `Table` 또는 `InputFile`   |
| `spectrum`     | 숫자 목록 또는 파일     | 숫자 목록 또는 `InputFile` |
| `number`       | 숫자                    | `int`·`float`              |
| `boolean`      | 참·거짓                 | `bool`                     |
| `category`     | 라벨 한 개              | `str`                      |
| `text`         | 글                      | `str`                      |

| 출력 타입                 | 돌려줄 값                                                  |
| ------------------------- | ---------------------------------------------------------- |
| `number`·`boolean`·`text` | `int`·`float`, `bool`, `str` 하나                          |
| `label-score`             | `{"label", "score"}` 목록                                  |
| `box`                     | `label`과 좌표를 가진 상자 목록                            |
| `mask`                    | `{"label", "points"}` 목록 또는 파일                       |
| `table`                   | 행 딕셔너리 목록 또는 CSV 파일                             |
| `image`·`file`            | `ctx.output_path()`가 준 경로(보고에는 `{fileId, sha256}`) |

입력은 [4장](04-inputs.md#타입별로-받는-값), 출력은 [5장](05-outputs.md#타입별로-돌려줄-값)에 타입별 코드가 있습니다.

## 탐지 예시의 입력과 출력

이미지 하나와 숫자 하나를 받아 상자, 점수, 개수, 겹친 이미지를 내는 예시 모델입니다. 아래는 실행 입력과 워커 노드가 보고하는 출력입니다(`examples/json/detection/`). 파일은 내용 대신 `{fileId, sha256}`로 오갑니다.

```json file=examples/json/detection/input.json
{
  "image": {
    "fileId": "file-image",
    "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e"
  },
  "min_score": 0.6
}
```

```json file=examples/json/detection/output.json
{
  "objects": [
    { "label": "fruit", "x1": 0.16, "y1": 0.14, "x2": 0.46, "y2": 0.44 },
    { "label": "spot", "x1": 0.27, "y1": 0.14, "x2": 0.57, "y2": 0.44 }
  ],
  "labels": [
    { "label": "fruit", "score": 0.875 },
    { "label": "spot", "score": 0.75 },
    { "label": "leaf", "score": 0.5312 }
  ],
  "count": 2,
  "overlay": {
    "fileId": "out-overlay",
    "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e"
  }
}
```

## 핸들러의 꼴

모델을 부르는 함수 하나가 입력 딕셔너리를 받아 출력 딕셔너리를 돌려줍니다. `run_model`과 `draw`는 모델 쪽 함수입니다. 일 받기, 파일 내려받기·올리기, 보고는 SDK가 합니다. 전체 예시는 [2장](02-handler.md)에 있습니다.

```python
from oilab import Worker

worker = Worker(model_files=["model/detector.json"])  # 지문에 들어갈 모델 파일


@worker.handler()
def detect(inputs, ctx):
    image = inputs["image"]  # 파일 입력은 InputFile: image.path
    objects, labels = run_model(image.path, inputs.get("min_score", 0.5))  # 선택 입력은 .get
    overlay = ctx.output_path("overlay", ".png")  # 결과 파일은 이 경로에만 씁니다
    draw(image.path, objects, overlay)
    return {"objects": objects, "labels": labels, "count": len(objects), "overlay": overlay}


if __name__ == "__main__":
    worker.run()
```

## 지킬 규칙

- 파일은 내용이 아니라 `{fileId, sha256}`로 오갑니다. 핸들러는 내려받은 `InputFile.path`를 읽고, 결과 파일은 `ctx.output_path()`가 준 경로에만 씁니다([4장](04-inputs.md#파일-imagefile), [5장](05-outputs.md#파일-결과)).
- `inputs`의 키와 돌려주는 키는 정의 JSON의 `name`과 같아야 하고, 필수 출력은 모두 돌려줍니다([2장](02-handler.md#지켜야-할-것)).
- 돌려줄 값은 JSON으로 바꿀 수 있는 값과 파일 경로뿐입니다. `NaN`과 무한대는 `model-error`가 됩니다.
- 핸들러는 모듈 맨 위의 함수이고, 모델 읽기 같은 무거운 일은 `@worker.setup`에 둡니다.
- 실패는 `HandlerError(code, message)`로 알리고, 코드는 아래 넷뿐입니다([7장](07-failures.md)).

| 실패 코드            | 쓰는 때                                   |
| -------------------- | ----------------------------------------- |
| `input-unreadable`   | 입력을 읽을 수 없음(깨진 파일, 빠진 칼럼) |
| `unsupported-input`  | 읽을 수는 있지만 이 모델이 다루지 않음    |
| `resource-exhausted` | 메모리·GPU·디스크가 모자람                |
| `model-error`        | 그 밖의 모델 오류                         |

## 서버 없이 시험하기

서버와 키 없이 핸들러부터 전체 흐름까지 시험합니다. SDK 폴더에서 한 줄입니다([9장](09-local-test.md)).

```sh
pytest tests/test_quickstart.py
```

## 준비할 것

| 준비물                  | 누가·어디서                                                                                    | 자세히                        |
| ----------------------- | ---------------------------------------------------------------------------------------------- | ----------------------------- |
| Python 3.10 이상의 서버 | 기관. 설치는 SDK 폴더에서 `pip install .`                                                      | [1장](01-install.md)          |
| 등록명세                | 입력·출력 정의, 예시, 모델 지문. 포털 「모델 등록」에 적거나 OILAB 운영자에게 넘김             | [8장](08-fingerprint-spec.md) |
| 서비스 키               | 연구모델 편집 권한이 있는 기관 계정이 포털에서 발급(운영자도 가능). 발급 때 JSON 파일 다운로드 | [10장](10-connect.md)         |

워커 노드는 밖으로 나가는 HTTPS(443)만 씁니다. 들어오는 포트는 열지 않습니다. 나가는 접속을 막는 망에서만 OILAB API(`api.oilab.kr`)와 파일 저장소, 두 주소를 허용하도록 요청하세요([10장](10-connect.md)).

[1장](01-install.md)부터 순서대로 따라가세요.
