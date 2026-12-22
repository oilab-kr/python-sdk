# 3. 입력·출력 정의 JSON

모델이 받는 값과 내는 값은 JSON 항목 목록으로 정의합니다. 이 목록은 등록명세의 `answers.inputs`와 `answers.outputs`에 들어가고, 핸들러의 `inputs` 키와 돌려주는 키가 이 항목의 `name`입니다.

한 줄이 항목 하나입니다. 표의 칼럼도 한 줄이며 이름에 점을 씁니다(`samples.temperature`는 `samples` 표의 `temperature` 칼럼).

## 표 회귀 예시

입력은 표 하나(칼럼 둘), 출력은 숫자 둘입니다.

```json file=examples/json/table-regression/spec.json#answers.inputs
[
  {
    "direction": "input",
    "name": "samples",
    "label": "시료 표",
    "type": "table",
    "shape": {
      "maxRows": 100
    },
    "formats": ["text/csv"],
    "maxBytes": 1048576,
    "required": true
  },
  {
    "direction": "input",
    "name": "samples.temperature",
    "label": "온도",
    "type": "number",
    "unit": "°C",
    "allowed": {
      "min": -20,
      "max": 60
    },
    "required": true
  },
  {
    "direction": "input",
    "name": "samples.moisture",
    "label": "수분 비율",
    "type": "number",
    "allowed": {
      "min": 0,
      "max": 1
    },
    "required": true
  }
]
```

```json file=examples/json/table-regression/spec.json#answers.outputs
[
  {
    "direction": "output",
    "name": "brix",
    "label": "당도",
    "type": "number",
    "unit": "°Bx",
    "required": true,
    "compare": "abs<=0.3"
  },
  {
    "direction": "output",
    "name": "rows",
    "label": "처리한 행 수",
    "type": "number",
    "shape": {
      "integer": true
    },
    "required": true,
    "compare": "equal"
  }
]
```

## 항목의 칸

| 칸                   | 필수      | 뜻                                                                                                     |
| -------------------- | --------- | ------------------------------------------------------------------------------------------------------ |
| `direction`          | 예        | `input` 또는 `output`. `inputs` 목록은 `input`, `outputs` 목록은 `output`만 둠                         |
| `name`               | 예        | 영문 소문자로 시작하는 `[a-z][a-z0-9_]*`, 64자까지. 칼럼은 `표.칼럼`. 입력과 출력을 통틀어 겹치지 않음 |
| `label`              | 예        | 화면에 보이는 이름(100자까지)                                                                          |
| `type`               | 예        | 아래 타입                                                                                              |
| `required`           | 예        | `false`면 입력이 오지 않을 수 있음. 결과는 `true`인 항목을 모두 돌려줘야 함                            |
| `shape`              | 타입별    | 타입마다 정해진 모양(이미지의 `channels`, 스펙트럼의 `bands`, 상자의 `format`·`unit` 등)               |
| `allowed`            | 타입별    | 숫자는 `{"min", "max"}`, 범주·라벨 점수는 라벨 목록(필수), 상자·마스크는 라벨 목록                     |
| `formats`·`maxBytes` | 파일 타입 | 파일을 싣는 타입은 둘 다 필수(MIME 형식 목록과 바이트 상한). 그 밖의 타입은 쓰지 않음                  |
| `unit`               | 아니요    | 숫자·스펙트럼의 단위(`°C`)                                                                             |
| `compare`            | 아니요    | 최상위 출력만. 같은 입력으로 다시 돌렸을 때 결과를 견주는 규칙                                         |
| `description`        | 아니요    | 설명(1000자까지)                                                                                       |

- 파일을 싣는 타입은 입력의 `image`·`spectrum`·`table`·`file`, 출력의 `image`·`table`·`mask`·`file`입니다.
- 파일 하나는 `maxBytes`와 별개로 50MiB를 넘지 못합니다.
- `formats`에는 아래 [실행할 수 있는 파일 형식](#실행할-수-있는-파일-형식)의 값만 쓰세요. 형식 검사는 이 목록을 보지 않아 다른 형식도 통과시키지만, 그 모델의 실행 입력·결과 파일은 업로드에서 거부됩니다.
- 표는 칼럼 줄이 하나 이상 있어야 하고 칼럼 타입은 `number`·`boolean`·`category`·`text`입니다. 행 목록으로 보낼 수 있는 행은 1000행과 `shape.maxRows` 가운데 작은 수까지이고, 넘으면 호출자가 CSV 파일로 올려야 합니다. 플랫폼은 초과한 행 목록을 `too-large`로 거부합니다.
- `compare`는 `equal`, `none`, `abs<=0.3`, `rel<=0.05`(숫자), `overlap>=0.5`(상자·마스크) 가운데 하나입니다. `abs<=`·`rel<=`는 `number` 출력에, `overlap>=`는 `box`·`mask` 출력에만 쓰고 입력과 표의 칼럼 항목에는 쓰지 않습니다. 문턱값 `0.3`·`0.05`·`0.5`는 예시이고 모델에 맞게 정합니다.

## 타입

| 방향 | 타입                      | 값                    | 꼭 필요한 칸                                              |
| ---- | ------------------------- | --------------------- | --------------------------------------------------------- |
| 입력 | `image`                   | 파일                  | `formats`, `maxBytes`                                     |
| 입력 | `spectrum`                | 숫자 목록 또는 파일   | `shape.bands`, `formats`, `maxBytes`                      |
| 입력 | `table`                   | 행 목록 또는 CSV 파일 | 칼럼 줄, `formats`, `maxBytes`                            |
| 입력 | `file`                    | 파일                  | `formats`, `maxBytes`                                     |
| 입력 | `number`                  | 숫자                  | 없음(`allowed`로 범위)                                    |
| 입력 | `boolean`                 | 참·거짓               | 없음                                                      |
| 입력 | `category`                | 라벨 한 개            | `allowed`(라벨 목록)                                      |
| 입력 | `text`                    | 글                    | 없음(`shape.maxLength`로 길이)                            |
| 출력 | `label-score`             | `{label, score}` 목록 | `allowed`(라벨 목록)                                      |
| 출력 | `number`·`boolean`·`text` | 값 하나               | 없음                                                      |
| 출력 | `table`                   | 행 목록 또는 CSV 파일 | 칼럼 줄, `formats`, `maxBytes`                            |
| 출력 | `image`·`file`            | 파일                  | `formats`, `maxBytes`                                     |
| 출력 | `box`                     | 상자 목록             | `shape.format`(`xyxy`·`xywh`), `shape.unit`(`px`·`ratio`) |
| 출력 | `mask`                    | 다각형 목록 또는 파일 | `formats`, `maxBytes`                                     |

타입마다 핸들러가 받고 돌려주는 코드는 [4장](04-inputs.md)과 [5장](05-outputs.md)에, 모든 타입의 정의는 `examples/json/types/io.json`에 있습니다.

## 실행할 수 있는 파일 형식

예시·기준 자료·실행 입력·실행 결과 파일은 같은 목록의 형식만 받습니다. 정본은 플랫폼의 업로드 규칙이고 아래는 그 목록입니다.

| `formats`에 쓸 수 있는 값             | 종류          |
| ------------------------------------- | ------------- |
| `image/png`·`image/jpeg`·`image/webp` | 이미지        |
| `text/csv`·`text/plain`               | 표·글·숫자 줄 |
| `application/pdf`                     | 문서          |

- TIFF, NIfTI(`application/x-nifti`), 압축 묶음(ZIP)과 Office·한글 문서는 받지 않습니다. 이런 형식이 필요한 모델은 운영자와 먼저 의논하세요.
- 목록에 없는 값을 `formats`에 적고 형식 검사를 통과시켜도 그 형식의 파일은 올릴 수 없습니다(`FILE_TYPE_NOT_ALLOWED`).

## 등록할 수 있는 값과 실행되는 조합

형식 검사를 통과해도 실행할 수 없는 조합이 있습니다. `resultStorage`의 `summary`는 실행·업로드가 닫혀 있고, 실행을 요청하면 HTTP 409 `RESEARCH_MODEL_NOT_RUNNABLE`이 옵니다. `runScope.kind`는 세 값 모두 실행되지만 실행하는 사람이 대상 안이어야 합니다.

| 칸              | 쓸 수 있는 값                        | 실행되는 값 | 닫히는 값과 이유                                            |
| --------------- | ------------------------------------ | ----------- | ----------------------------------------------------------- |
| `runScope.kind` | `program`·`organizations`·`projects` | 세 값 모두  | 대상 밖의 실행 요청은 403 `RESEARCH_MODEL_RUN_SCOPE_DENIED` |
| `resultStorage` | `all`·`summary`                      | `all`       | `summary`는 `summary-pending`                               |

`organizations`는 대상 기관의 소속원만, `projects`는 대상 과제에 참여하는 사람만 실행할 수 있고, 과제 한정 모델의 실행 요청에는 그 과제의 `projectId`가 있어야 합니다. 대상 밖이면 모델 상세의 실행 가능 까닭이 `no-permission`(기관) 또는 `no-project`(과제)로 나옵니다. 대상 범위나 보관 조건을 좁혀야 하는 모델은 임의로 값을 바꾸지 말고 OILAB 운영자와 먼저 정하세요. `institutionRef`는 기관이 보관한 입력에만 쓰는 값이고, 모델이 돌려주는 파일은 그 시도에 업로드한 파일과 일치해야 합니다.

## 파생 JSON Schema

플랫폼은 항목 목록에서 검사용 JSON Schema를 만들어 실행 버전에 붙입니다(`ioSchemaFormat` 1, JSON Schema의 부분집합: `type`·`properties`·`items`·`enum`·`minimum`·`maximum`·`maxLength`·`minItems`·`maxItems`·`required`·`additionalProperties`·`oneOf`). 요청의 입력과 워커 노드가 보고한 결과가 모두 이 Schema로 검사됩니다. 표 회귀 예시에서 파생한 값입니다.

```json file=examples/json/table-regression/json-schema.json
{
  "input": {
    "type": "object",
    "additionalProperties": false,
    "required": ["samples"],
    "properties": {
      "samples": {
        "oneOf": [
          {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": ["temperature", "moisture"],
              "properties": {
                "temperature": {
                  "type": "number",
                  "minimum": -20,
                  "maximum": 60
                },
                "moisture": { "type": "number", "minimum": 0, "maximum": 1 }
              }
            },
            "maxItems": 100
          },
          {
            "type": "object",
            "additionalProperties": false,
            "required": ["fileId", "sha256"],
            "properties": {
              "fileId": { "type": "string" },
              "sha256": { "type": "string" }
            }
          },
          {
            "type": "object",
            "additionalProperties": false,
            "required": ["institutionRef", "sha256"],
            "properties": {
              "institutionRef": { "type": "string" },
              "sha256": { "type": "string" }
            }
          }
        ]
      }
    }
  },
  "output": {
    "type": "object",
    "additionalProperties": false,
    "required": ["brix", "rows"],
    "properties": {
      "brix": { "type": "number" },
      "rows": { "type": "integer" }
    }
  }
}
```

- 정의에 없는 항목은 `additionalProperties: false`로 거부됩니다.
- 파일 값은 `oneOf`의 `{fileId, sha256}` 또는 `{institutionRef, sha256}`입니다.
- 이 파일은 실행 버전의 `jsonSchema`와 같은 꼴입니다.

### 등록하기 전에 내 모델의 파생 Schema 얻기

편집기용 Schema(`src/oilab/research-model-spec.schema.json`)는 명세 검사용이고 이 Schema를 만들지 않습니다. 내 모델의 입력·출력 Schema는 아래 중 하나로 얻습니다.

1. OILAB 운영자가 명세를 저장하고 실행 버전을 만든 뒤 그 실행 버전의 `jsonSchema`를 받아 `json-schema.json`으로 저장합니다. 가장 확실한 방법이고 정본입니다.
2. 운영자에게 받기 전에는 위 표 값의 규칙을 항목에 적용해 이 장의 예시 파일 셋(`examples/json/*/json-schema.json`)을 견본으로 직접 만듭니다. 이 방법으로 만든 파일은 시험용 초안이므로 1번의 값과 달라지면 1번을 따릅니다.

이 저장소의 테스트는 예시 셋의 `json-schema.json`이 플랫폼이 명세 항목에서 만든 값과 같은지 확인합니다.

## 등록하기 전에 규칙 검사

명세 본문은 서버에 연결하지 않고 미리 검사합니다. SDK에 든 편집기용 JSON Schema(`src/oilab/research-model-spec.schema.json`)로 명세의 키와 값 형식을 봅니다. 플랫폼의 저장 검사(필수 칸, 항목 정의 규칙)를 모두 대신하지는 못하므로 통과해도 저장 검사에서 걸릴 수 있습니다. [실행할 수 있는 파일 형식](#실행할-수-있는-파일-형식)과 [실행되는 조합](#등록할-수-있는-값과-실행되는-조합)은 보지 않고, 예시 값(`examples[].values`)이 항목의 범위 안인지도 따지지 않습니다. 예시 값과 실행 결과는 따로 확인하세요.

```python
# SDK 폴더에서 실행합니다. 내 모델이면 내 명세 파일의 경로를 줍니다
import json
from pathlib import Path

from jsonschema import Draft202012Validator  # pip install jsonschema

schema = json.loads(Path("src/oilab/research-model-spec.schema.json").read_text(encoding="utf-8"))
spec = json.loads(Path("examples/json/detection/spec.json").read_text(encoding="utf-8"))
errors = list(Draft202012Validator(schema).iter_errors(spec))
print("ok" if not errors else errors[0].message)
```

다음 장은 [4. 입력 받기](04-inputs.md)입니다.
