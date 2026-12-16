# 4. 입력 받기

핸들러의 `inputs`는 입력 항목 이름 → 값 딕셔너리입니다. 값의 꼴은 항목의 `type`이 정합니다. 모든 입력 타입을 한 핸들러에서 받는 예시(`examples/types`)로 보겠습니다. 항목 정의는 `examples/json/types/io.json`에, 아래 입력 값은 `examples/json/types/input.json`에 있습니다.

## 타입별로 받는 값

| 타입           | 핸들러가 받는 값           | 읽는 법                                                                    |
| -------------- | -------------------------- | -------------------------------------------------------------------------- |
| `image`·`file` | `InputFile`                | `.path`(내려받은 파일 경로), `.sha256`, `.media_type`, `.name`, `.scanned` |
| `table`        | `Table` 또는 `InputFile`   | `.rows`(행의 딕셔너리 목록). 칼럼 이름이 키                                |
| `spectrum`     | 숫자 목록 또는 `InputFile` | 목록이면 밴드 수만큼의 숫자. 파일이면 `.path`를 읽음                       |
| `number`       | `int`·`float`              | 그대로                                                                     |
| `boolean`      | `bool`                     | 그대로                                                                     |
| `category`     | `str`                      | 정의한 라벨 가운데 하나                                                    |
| `text`         | `str`                      | 그대로                                                                     |

선택 항목(`required: false`)을 보내지 않으면 `inputs`에 그 키가 없습니다. 값이 `null`로 오지 않으므로 `inputs.get("이름", 기본값)`으로 읽습니다.

## 예시 핸들러의 받는 쪽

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

주석이 붙은 앞쪽 줄이 입력을 받는 부분입니다. 입력 JSON은 이렇게 들어옵니다. 파일은 `{fileId, sha256}`로 오고 SDK가 내려받아 `InputFile`로 바꿔 줍니다.

```json file=examples/json/types/input.json
{
  "photo": {
    "fileId": "file-photo",
    "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e"
  },
  "sheet": [{ "weight": 1.5, "name": "a" }, { "weight": 2.5, "name": "b" }],
  "spectrum": [0.2, 0.4, 0.6, 0.8],
  "threshold": 0.3,
  "enabled": true,
  "mode": "exact",
  "memo": "첫 번째 측정",
  "attachment": {
    "fileId": "file-attachment",
    "sha256": "f7da0c14af09b973aae124e4fa734cbddf459119dec6e370f5a381e27f2af4ed"
  }
}
```

## 파일: `image`·`file`

- SDK가 `fileId`로 파일을 내려받고 `sha256`을 다시 계산해 요청과 같은지 확인합니다. 다르면 핸들러를 부르지 않고 `input-unreadable`로 실패 보고합니다.
- 내려받은 파일은 실행이 끝나면 지워집니다. 입력을 복사해 남기는 것은 명세의 `institutionDeletion`(기관 서버의 입력 삭제 방식)에 적은 약속을 바꾸는 일이므로, 운영자와 정한 경우에만 하세요. 기관 보관 입력은 SDK가 지우지 않습니다.
- `.scanned`가 `False`이면 플랫폼이 바이러스 검사를 하지 못한 파일(너무 큰 파일)입니다. 기관 보관 입력(`institutionRef`)은 `None`입니다.
- 기관이 보관한 입력은 `Worker(local_inputs={"<참조>": "경로"})`로 알려 줍니다([핸들러와 입력·출력](../handlers.md)).

## 표: `table`

표는 행이 많지 않으면 JSON 행으로 바로 오고(`Table`), 많으면 CSV 파일로 옵니다(`InputFile`). 행 목록으로 보낼 수 있는 행은 1000행과 `maxRows` 가운데 작은 수까지이고 넘으면 호출자가 CSV 파일로 올려야 합니다(플랫폼은 초과한 행 목록을 거부합니다). 두 경우를 한 코드로 받으려면 `.rows`를 쓰세요.

| 보낸 방식 | 핸들러가 받는 값      | 셀의 타입                                             |
| --------- | --------------------- | ----------------------------------------------------- |
| 행 목록   | `Table(rows=[{...}])` | 정의한 칼럼 타입(숫자는 `int`·`float`)                |
| CSV 파일  | `InputFile`           | 모두 글(`str`). 맨 위 줄이 칼럼 이름, UTF-8(BOM 허용) |

```python
rows = inputs["sheet"].rows              # 두 방식 모두 행의 딕셔너리 목록
weights = [float(row["weight"]) for row in rows]  # 글이든 숫자든 float()로 통일
```

- 행 목록으로 온 표는 플랫폼이 칼럼의 타입·범위·행 수를 이미 검사했지만, **CSV 파일의 내용은 플랫폼이 읽지 않습니다.** 파일로 올 수 있는 표(`formats`에 `text/csv`)는 모델이 직접 확인하세요. 빠진 셀은 `None`이고 `float(None)`은 `TypeError`라 처리하지 않으면 `model-error`가 됩니다.
- 확인할 것: 필수 칼럼과 셀이 있는지, 숫자 칼럼은 `float()` 뒤에 `math.isfinite()`인지(`NaN`·`inf`는 숫자 변환을 통과합니다), 정의의 `allowed` 범위 안인지, 행 수가 `maxRows` 이하인지.
- 읽을 수 없는 값(빠진 칼럼·셀, 숫자가 아님, `NaN`)은 `HandlerError("input-unreadable")`, 읽을 수는 있지만 모델이 다루지 않는 값(범위 밖, 행 수 초과, 빈 표)은 `unsupported-input`으로 끝내세요([7장](07-failures.md)). 표 회귀 예시 모델이 이렇게 합니다(`examples/table-regression/app.py`).
- 행이 하나도 없는 표는 빈 `Table`입니다. 모델이 다루지 않는다면 `unsupported-input`을 내세요.

## 스펙트럼: `spectrum`

숫자 목록으로 오는 것이 기본이고, 항목의 `formats`로 정한 파일로 올 수도 있습니다. 숫자 목록은 플랫폼이 밴드 수(`shape.bands`)를 검사하지만 파일의 내용은 읽지 않으므로 밴드 수와 숫자인지는 모델이 확인합니다. 예시는 한 줄 CSV입니다.

```python
bands = inputs["spectrum"]
if isinstance(bands, InputFile):
    try:
        bands = [float(cell) for cell in bands.path.read_text(encoding="utf-8").split(",")]
    except (UnicodeDecodeError, ValueError) as error:
        raise HandlerError("input-unreadable", "the spectrum file is not a row of numbers") from error
    if len(bands) != 4 or not all(math.isfinite(band) for band in bands):  # 4는 정의의 shape.bands
        raise HandlerError("input-unreadable", "the spectrum file has the wrong number of bands")
```

## 숫자·참거짓·범주·글

JSON 값이 그대로 파이썬 값이 됩니다. 범위(`allowed`의 `min`·`max`), 라벨, `maxLength`는 요청이 들어올 때 플랫폼이 이미 검사하므로 핸들러에서 같은 검사를 되풀이하지 않아도 됩니다. 모델이 더 좁은 가정을 두었다면 `unsupported-input`으로 거절하세요.

## 실행 정보

`ctx`로 이번 실행을 알 수 있습니다.

| 필드                           | 뜻                                                      |
| ------------------------------ | ------------------------------------------------------- |
| `ctx.run_id`, `ctx.attempt_no` | 실행 ID, 몇 번째 시도인지                               |
| `ctx.purpose`                  | `try`(체험), `general`(일반), `reproduction`(재현 확인) |
| `ctx.model_id`                 | 이 실행의 모델 ID                                       |

다음 장은 [5. 결과 돌려주기](05-outputs.md)입니다.
