# 7. 실패와 코드

핸들러가 실패를 알리는 방법은 `HandlerError` 하나입니다. 코드는 아래 네 개로 닫혀 있고 다른 코드를 넣으면 `ValueError`입니다.

| 코드                 | 쓰는 때                                                                         |
| -------------------- | ------------------------------------------------------------------------------- |
| `input-unreadable`   | 입력을 읽을 수 없음: 깨진 파일, 표에 빠진 칼럼, 숫자가 아닌 셀                  |
| `unsupported-input`  | 읽을 수는 있지만 이 모델이 다루지 않음: 너무 작은 이미지, 빈 표, 범위 밖의 조건 |
| `resource-exhausted` | 메모리·GPU·디스크가 모자람                                                      |
| `model-error`        | 그 밖의 모델 오류. `HandlerError`가 아닌 예외도 이 코드가 됨                    |

## 쓰는 법

아래는 표 회귀 예시의 셀 읽기 함수 `cell`만 인용한 것입니다(`examples/table-regression/app.py`). `import math`와 상수 `RANGES`는 같은 파일의 위쪽에 있습니다. 빠진 셀(CSV에서는 `None`), 숫자가 아닌 값, `NaN`·무한대는 `input-unreadable`, 범위 밖 값은 `unsupported-input`입니다.

```python file=examples/table-regression/app.py::cell
def cell(row: dict, column: str) -> float:
    """One cell as a finite number inside its range. A missing cell is None in a CSV row; float(None) is a TypeError."""
    try:
        value = float(row[column])
    except (KeyError, TypeError, ValueError) as error:
        raise HandlerError("input-unreadable", "a sample is missing a column or is not a number") from error
    if not math.isfinite(value):
        raise HandlerError("input-unreadable", "a sample is not a finite number")
    low, high = RANGES[column]
    if not low <= value <= high:
        raise HandlerError("unsupported-input", "a sample is outside the range the model was made for")
    return value
```

메모리가 모자란 모델은 이렇게 알립니다.

```python
from oilab import HandlerError

@worker.handler()
def predict(inputs, ctx):
    try:
        rows = inputs["samples"].rows
        return {"brix": run_model(rows), "rows": len(rows)}  # 필수 출력을 모두 돌려줍니다
    except MemoryError as error:
        raise HandlerError("resource-exhausted", "out of memory", summary="메모리 부족") from error
```

- 첫 번째 글(`message`)은 기관 서버의 워커 노드 로그에만 남습니다. 플랫폼으로 가지는 않지만 로그에는 남으므로 입력 값·파일 경로·개인정보를 적지 마세요. 처리하지 못한 예외의 traceback도 같은 로그에 남습니다. 로그 보관은 명세의 `institutionDeletion`에 적은 약속과 맞게 정하세요.
- `summary`는 플랫폼에 보내는 유일한 글입니다. 500자까지이고 고정 문구로 쓰세요. 입력 값, 경로, 파일 내용을 넣지 마세요. 생략하면 코드만 갑니다.
- 처리하지 못한 예외는 로그에 traceback을 남기고 `model-error`로 보고합니다. 요약은 가지 않습니다.
- `@worker.setup`이 실패하면 그 자리의 모든 실행이 `model-error`로 끝납니다. 로그의 traceback을 보세요.

## SDK가 알아서 실패시키는 경우

| 경우                                                                          | 코드               |
| ----------------------------------------------------------------------------- | ------------------ |
| 내려받은 파일의 SHA-256이 요청과 다름, 기관 보관 입력이 `local_inputs`에 없음 | `input-unreadable` |
| 핸들러가 딕셔너리가 아닌 값을 돌려줌                                          | `model-error`      |
| 결과에 `NaN`·무한대, JSON으로 바꿀 수 없는 값                                 | `model-error`      |
| 결과 파일이 출력 폴더 밖이거나 비어 있음                                      | `model-error`      |
| API가 결과 파일의 형식·크기를 거부함                                          | `model-error`      |
| 프로그램(명령)이 0이 아닌 코드로 끝남                                         | `model-error`      |

## 플랫폼에서 보이는 모습

핸들러 실패는 실행 상세의 `failureCode`가 `WORKER_FAILED`이고 `failureDetail`에 위 코드가 실립니다. 워커 노드가 낸 결과가 입력·출력 정의에 맞지 않으면 `OUTPUT_INVALID`, 모델 지문이 다르면 `FINGERPRINT_MISMATCH`입니다. 실패 코드 전체와 대처는 [오류와 문제 해결](../troubleshooting.md)에 있습니다.

```json
{
  "status": "failed",
  "failureCode": "WORKER_FAILED",
  "failureDetail": [{ "path": null, "code": "unsupported-input" }]
}
```

다음 장은 [8. 모델 지문과 등록명세](08-fingerprint-spec.md)입니다.
