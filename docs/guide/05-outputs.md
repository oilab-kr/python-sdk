# 5. 결과 돌려주기

핸들러는 출력 항목 이름 → 값 딕셔너리를 돌려줍니다. SDK가 파일을 업로드하고 JSON 값과 함께 완료 보고로 보냅니다. 플랫폼은 보고된 출력을 [3장](03-io-spec.md)의 파생 JSON Schema로 검사합니다.

## 타입별로 돌려줄 값

| 타입                                      | 돌려줄 값                                                                                                 | 예                                                                |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| `number`                                  | `int`·`float` (`NaN`·무한대는 안 됨)                                                                      | `1.0`                                                             |
| `boolean`                                 | `bool`                                                                                                    | `True`                                                            |
| `text`                                    | `str`                                                                                                     | `"첫 번째 측정"`                                                  |
| `label-score`                             | `{"label", "score"}` 목록. 라벨은 `allowed` 가운데 하나, 개수는 `shape.top` 이하                          | `[{"label": "ripe", "score": 0.9}]`                               |
| `box`                                     | 상자 목록. `xyxy`는 `x1`·`y1`·`x2`·`y2`, `xywh`는 `x`·`y`·`w`·`h`, 거기에 `label`. `unit`이 `ratio`면 0~1 | `[{"label": "leaf", "x1": 0.1, "y1": 0.1, "x2": 0.4, "y2": 0.4}]` |
| `mask`                                    | `{"label", "points"}` 목록(점은 `[x, y]` 셋 이상) 또는 파일                                               | `[{"label": "leaf", "points": [[0, 0], [10, 0], [10, 10]]}]`      |
| `table`                                   | 행 딕셔너리 목록(칼럼 이름이 키) 또는 CSV 파일                                                            | `[{"name": "row1", "score": 1.5}]`                                |
| `image`·`file`·(파일로 낸) `mask`·`table` | `ctx.output_path()`로 만든 경로                                                                           | `ctx.output_path("picture", ".png")`                              |

상자와 점수·마스크의 키는 이 이름 그대로여야 하고 다른 키가 끼면 `shape` 위반입니다.

## 예시: 모든 출력 타입

아래는 `examples/types/app.py`에서 핸들러 함수 `tour`만 인용한 것입니다. `import math`, 상수 `BANDS`, 표를 읽는 `read_weights`는 같은 파일의 위쪽에 있습니다.

```python file=examples/types/app.py::tour
@worker.handler()
def tour(inputs: dict, ctx) -> dict:
    photo = inputs["photo"]  # image: InputFile (path, sha256, media_type, name)
    weights = read_weights(inputs["sheet"].rows)  # table: rows, inline or CSV
    bands = inputs["spectrum"]  # spectrum: a list of numbers, one per band, or a file (InputFile)
    if isinstance(bands, InputFile):  # sent as a CSV file with one row of numbers: only this code checks its content
        try:
            bands = [float(cell) for cell in bands.path.read_text(encoding="utf-8").split(",")]
        except (UnicodeDecodeError, ValueError) as error:
            raise HandlerError("input-unreadable", "the spectrum file is not a row of numbers") from error
        if len(bands) != BANDS or not all(math.isfinite(band) for band in bands):
            raise HandlerError("input-unreadable", "the spectrum file has the wrong number of bands or a non-finite value")
    threshold = inputs.get("threshold", 0.5)  # optional number: missing key means "not sent"
    enabled = inputs["enabled"]  # boolean
    mode = inputs["mode"]  # category: one of the allowed labels
    memo = inputs["memo"]  # text
    attachment = inputs["attachment"]  # file: InputFile
    if not weights:
        raise HandlerError("unsupported-input", "empty table")

    average = sum(bands) / len(bands)
    picture = ctx.output_path("picture", ".png")
    picture.write_bytes(photo.path.read_bytes())
    report = ctx.output_path("report", ".txt", media_type="text/plain")
    report.write_text(f"{mode} {len(memo)} {attachment.name}\n", encoding="utf-8")
    return {
        "label": [{"label": "ripe", "score": 0.9}, {"label": "unripe", "score": 0.1}],
        "value": round(average * (2 if enabled else 1), 4),
        "ok": average >= threshold,
        "note": memo.strip()[:200],
        "result_table": [{"name": f"row{n}", "score": weight} for n, weight in enumerate(weights, 1)],
        "boxes": [{"label": "leaf", "x": 10, "y": 20, "w": 30, "h": 40}],
        "region": [{"label": "leaf", "points": [[0, 0], [10, 0], [10, 10]]}],
        "picture": picture,
        "report": report,
    }
```

돌려준 값이 보고될 때는 이렇게 바뀝니다. 숫자와 목록은 그대로이고 파일 경로만 `{fileId, sha256}`가 됩니다.

```json file=examples/json/types/output.json
{
  "label": [
    { "label": "ripe", "score": 0.9 },
    { "label": "unripe", "score": 0.1 }
  ],
  "value": 1.0,
  "ok": true,
  "note": "첫 번째 측정",
  "result_table": [
    { "name": "row1", "score": 1.5 },
    { "name": "row2", "score": 2.5 }
  ],
  "boxes": [{ "label": "leaf", "x": 10, "y": 20, "w": 30, "h": 40 }],
  "region": [{ "label": "leaf", "points": [[0, 0], [10, 0], [10, 10]] }],
  "picture": {
    "fileId": "out-picture",
    "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e"
  },
  "report": {
    "fileId": "out-report",
    "sha256": "39e3fdd663768f0a59a42f90d05ba9b4437c411e883f0259a7f37e90e5e6635c"
  }
}
```

## 파일 결과

```python
@worker.handler()
def draw(inputs, ctx):
    picture = ctx.output_path("picture", ".png")  # <출력 폴더>/picture.png
    picture.write_bytes(render(inputs))
    report = ctx.output_path("report", ".txt", media_type="text/plain")
    report.write_text("...", encoding="utf-8")
    return {"picture": picture, "report": report}
```

- `ctx.output_path(항목 이름, 확장자, media_type=...)`가 준 경로만 쓸 수 있습니다. 다른 경로나 심볼릭 링크, 빈 파일은 `model-error`입니다.
- 파일 형식은 확장자로 짐작합니다. 확장자로 알 수 없으면 `media_type`을 주세요. 항목의 `formats`에 없는 형식이나 `maxBytes`를 넘는 크기는 API가 거부하고 그 실행은 `model-error`로 끝납니다.
- 항목 하나에 파일 하나입니다. 파일 이름은 `<항목 이름><확장자>`입니다.
- `formats`에는 [지금 실행할 수 있는 형식](03-io-spec.md#지금-실행할-수-있는-파일-형식)만 쓸 수 있습니다. 결과 파일은 이번 시도에 `ctx.output_path()`로 만들어 업로드한 파일이어야 하고, 기관이 보관한 입력을 가리키는 `institutionRef`는 입력에만 씁니다.

## 돌려줄 값을 같은 파일로 시험

같은 입력에서 이 핸들러가 이 출력을 내는지는 [9장](09-local-test.md)의 시험이 확인합니다. 출력이 정의에 맞는지는 서버 없이도 확인할 수 있습니다. 실행 버전의 `jsonSchema.output`으로 검사하세요.

```python
# SDK 폴더에서 실행합니다. 내 모델이면 내 모델의 jsonSchema와 출력 파일 경로를 줍니다
import json
from pathlib import Path

from jsonschema import Draft202012Validator  # pip install jsonschema

schema = json.loads(Path("examples/json/detection/json-schema.json").read_text(encoding="utf-8"))
output = json.loads(Path("examples/json/detection/output.json").read_text(encoding="utf-8"))
errors = list(Draft202012Validator(schema["output"]).iter_errors(output))
print("ok" if not errors else errors[0].message)
```

## 진행률과 취소

```python
ctx.progress(0.5)         # 0~1. 다음 임대 연장 때 플랫폼으로 감
ctx.raise_if_cancelled()  # 취소·기한 초과·임대 상실이면 여기서 멈춤
if ctx.cancelled:         # 직접 확인하려면
    ...
```

- 취소가 오면 SDK가 10초 동안 핸들러가 끝나기를 기다린 뒤 프로세스를 끝내고 그 실행은 보고하지 않습니다.
- 긴 반복문 안에서 가끔 `ctx.raise_if_cancelled()`를 부르세요.
- 서버 없이 핸들러를 부르는 시험에서는 가짜 `ctx`의 `progress`와 `raise_if_cancelled`를 아무 일도 하지 않는 함수로 두면 됩니다([9장](09-local-test.md#1-핸들러를-직접-부르기)).

다음 장은 [6. Python이 아닌 모델](06-non-python.md)입니다.
