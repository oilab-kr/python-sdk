# 8. 모델 지문과 등록명세

OILAB는 모델을 등록할 때 모델 파일의 지문을 고정하고, 워커 노드가 실행마다 같은 지문을 다시 계산해 보고하게 합니다. 가중치나 코드가 모르는 사이에 바뀐 채 결과가 나가는 것을 막는 장치입니다. 이 장은 지문 명령의 출력과 등록명세에 들어가는 값을 다룹니다.

## 지문 명령

모델 폴더(`examples/detection`)에서 실행합니다. 서버에 연결하지 않고, `model_files`에 적은 파일을 읽어 JSON을 냅니다.

```sh
# SDK 폴더에서 모델 폴더로 들어간 뒤
cd examples/detection
oilab-worker fingerprint app:worker
cd ../..
```

```json file=examples/json/detection/fingerprint.json
{
  "fingerprint": "dad3290278f135ba4ac319de844c4706dcf25a0ce67f620da5aeddf66fb5d050",
  "weightFingerprints": {
    "image": null,
    "files": [
      {
        "kind": "weight",
        "name": "model/detector.json",
        "sha256": "169035df274160221bf2df9c6c8230b0c5744b5089f359a8f7ede4f10c72f897",
        "size": 61
      }
    ]
  }
}
```

| 칸                      | 뜻                                                                                |
| ----------------------- | --------------------------------------------------------------------------------- |
| `fingerprint`           | 모델 지문. 플랫폼이 명세에서 계산한 값과 비교하는 값                              |
| `weightFingerprints`    | 등록명세의 `answers.weightFingerprints`에 그대로 붙여 넣는 값                     |
| `image`                 | 컨테이너 이미지 다이제스트(`OILAB_IMAGE_DIGEST`). 컨테이너로 돌리지 않으면 `null` |
| `files[].kind`          | 파일은 `weight`, 폴더 안의 파일은 `code-bundle`                                   |
| `files[].name`          | `model_files`에 적은 경로 그대로(`/` 구분). 폴더는 `폴더/안쪽/경로`               |
| `files[].sha256`·`size` | 파일 내용의 SHA-256과 바이트 수                                                   |

- `model_files`에는 가중치, 모델 설정, 그리고 결과에 영향을 주는 코드 파일을 넣으세요. 넣은 파일이 바뀌면 지문이 바뀌고 그 모델은 새 실행 버전으로 다시 등록해야 합니다.
- 컨테이너로 돌린다면 이미지 다이제스트를 `OILAB_IMAGE_DIGEST=sha256:<64자리>`로 주세요. 지문에 들어갑니다.
- 파일도 이미지도 없으면 지문을 낼 수 없어 워커 노드가 시작하지 않습니다.
- 지문은 실행마다 새로 계산합니다. 가중치 파일이 크면 실행 시작이 그만큼 늦습니다.

### 지문의 계산

지문은 `{"files": [[이름, SHA-256], ...이름순], "image": 다이제스트 또는 null}`을 키 정렬·공백 없는 JSON으로 만든 글의 SHA-256입니다. 플랫폼은 명세의 `weightFingerprints`로 같은 값을 계산해 워커 노드가 보고한 값과 견줍니다. 아래 코드는 명세 파일의 `weightFingerprints`만으로 SDK와 같은 값을 계산합니다.

```python exec=. expect=examples/json/detection/fingerprint.json#fingerprint
# SDK 폴더에서 실행합니다
import json

from oilab.fingerprint import model_fingerprint

spec = json.load(open("examples/json/detection/spec.json", encoding="utf-8"))["answers"]["weightFingerprints"]
print(model_fingerprint(spec["image"], spec["files"]))
```

- 이 계산을 `json.dumps`와 `sorted`로 직접 만들지 마세요. 정렬은 이름의 UTF-16 코드 단위 순서이고 글은 JavaScript의 `JSON.stringify`처럼 한글을 이스케이프하지 않으므로, `가중치.bin` 같은 한글 경로에서 `json.dumps` 기본값으로 만든 값은 플랫폼과 달라집니다.
- 지문에 들어가는 것은 `files`의 이름·SHA-256과 `image`뿐입니다. `kind`·`size`·`note`만 달라서는 지문이 바뀌지 않고, `model_files`에 적지 않은 파일(예시의 `app.py`)은 바꿔도 지문이 그대로입니다. 결과에 영향을 주는 코드는 `model_files`에 적으세요.

## 등록명세

등록명세는 `formVersion`, `stage`, `answers` 셋으로 된 JSON입니다. 단계(`stage`)는 `draft`(초안) → `confirmed`(확정) → `delivered`(인도) 순이고, 그 단계까지의 필수 칸이 차야 그 단계로 저장됩니다. 아래는 표 회귀 예시의 인도 단계 전체입니다.

```json file=examples/json/table-regression/spec.json
{
  "formVersion": "0.2",
  "stage": "delivered",
  "answers": {
    "owner": { "organizationId": "org-example" },
    "executionLocation": "기관 서버(예시연구원)",
    "inputLocation": "OILAB",
    "environment": { "runtime": "Python 3.12", "sdk": "oilab" },
    "gpu": "해당 없음",
    "secondsPerItem": 5,
    "concurrency": 1,
    "operatingHours": { "always": true },
    "compareAggregation": { "method": "all" },
    "seed": { "deterministic": true },
    "runScope": { "kind": "program", "ids": [] },
    "institutionDeletion": "실행이 끝나면 기관 서버의 입력 사본을 지움",
    "sensitiveContent": false,
    "resultVisibility": "requester",
    "resultStorage": "all",
    "externalLlm": { "used": false },
    "rightsHolder": "예시연구원",
    "license": "예시 사용 허락(문서 설명용)",
    "thirdPartyData": "없음",
    "references": [],
    "openLevel": "try",
    "codeVersion": "example-0.1.0",
    "versionLabel": "v1",
    "name": "당도 예측 예시",
    "limitations": "예시 문서용 선형 모델: 온도와 수분 비율 두 값만 씀",
    "summary": "시료 표(온도·수분)에서 당도 평균을 예측함",
    "taskTag": "table-regression",
    "inputLimits": "표 한 개, 100행 이하",
    "preprocessing": "없음",
    "inputs": [
      {
        "direction": "input",
        "name": "samples",
        "label": "시료 표",
        "type": "table",
        "shape": { "maxRows": 100 },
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
        "allowed": { "min": -20, "max": 60 },
        "required": true
      },
      {
        "direction": "input",
        "name": "samples.moisture",
        "label": "수분 비율",
        "type": "number",
        "allowed": { "min": 0, "max": 1 },
        "required": true
      }
    ],
    "outputs": [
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
        "shape": { "integer": true },
        "required": true,
        "compare": "equal"
      }
    ],
    "weightFingerprints": {
      "image": null,
      "files": [
        {
          "kind": "weight",
          "name": "model/coefficients.json",
          "sha256": "eae47d1b94bb346c0969307e7386b034f8e38b9e5030e4a174a51445a7418bbc",
          "size": 79
        }
      ]
    },
    "examples": [
      {
        "id": "samples-1",
        "values": {
          "samples": [
            { "temperature": 20, "moisture": 0.1 },
            { "temperature": 24, "moisture": 0.2 }
          ],
          "brix": 11.2,
          "rows": 2
        },
        "files": {}
      }
    ],
    "referenceInputs": [
      {
        "id": "ref-1",
        "values": {
          "samples": [
            { "temperature": 20, "moisture": 0.1 },
            { "temperature": 24, "moisture": 0.2 }
          ]
        },
        "files": {}
      }
    ],
    "referenceOutputs": [
      { "id": "ref-1", "values": { "brix": 11.2, "rows": 2 }, "files": {} }
    ],
    "trainingData": "예시 문서용 고정 계수(학습하지 않음)",
    "splitRule": "해당 없음",
    "evaluation": "해당 없음: 손으로 계산한 값과 같은지만 확인함"
  }
}
```

- 파일을 싣는 항목의 예시(`examples[].files`)에는 파일의 이름·SHA-256·크기를 적습니다. 파일 자체는 `oilab research-model spec file add`로 업로드하고, 업로드한 파일의 ID(`fileId`)가 있어야 그 예시로 실행할 수 있습니다([탐지 예시](#탐지-예시-파일-입력이-있는-모델)).
- 값이 파일이 아닌 항목은 `values`에 [4장](04-inputs.md)·[5장](05-outputs.md)의 JSON 값 그대로 적습니다.
- 예시·기준 입력·기준 결과의 `values`·`files` 이름은 입력·출력 항목의 최상위 이름이어야 하고, 한 항목을 둘 다에 적을 수 없습니다.
- 위 JSON은 `examples/json/table-regression/spec.json`이고 탐지 예시는 `examples/json/detection/spec.json`입니다. 둘 다 `oilab research-model spec check`와 편집기용 스키마를 통과합니다.

### 칸과 값을 정하는 곳

| 번호   | 키                                        | 뜻                                                                                                                                                                                                                       | 단계              | 값을 정하는 곳                                |
| ------ | ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------- | --------------------------------------------- |
| 1      | `name`                                    | 모델 이름                                                                                                                                                                                                                | 초안              | 개발자                                        |
| 2      | `owner`                                   | 소유 기관                                                                                                                                                                                                                | 초안              | 운영자가 기관 ID를 알려 줌                    |
| 3      | `limitations`                             | 한계: 쓰지 말아야 할 때                                                                                                                                                                                                  | 초안              | 개발자                                        |
| 4      | `summary`                                 | 모델 설명                                                                                                                                                                                                                | 초안              | 개발자                                        |
| 5      | `taskTag`                                 | 모델 유형(`image-classification`, `image-detection`, `image-segmentation`, `spectral-regression`, `table-regression`, `table-classification`, `time-series-forecast`, `text-generation`, `text-classification`, `other`) | 초안              | 개발자                                        |
| 6      | `versionLabel`                            | 실행 버전 이름(영문·숫자로 시작하고 영문·숫자·`._-`, 50자까지)                                                                                                                                                           | 인도              | 개발자                                        |
| 7      | `weightFingerprints`                      | 가중치·코드 지문                                                                                                                                                                                                         | 인도              | `oilab-worker fingerprint`의 출력을 붙여 넣음 |
| 8      | `codeVersion`                             | 코드 버전(커밋·태그)                                                                                                                                                                                                     | 인도              | 개발자                                        |
| 9      | `inputs`                                  | 입력 항목                                                                                                                                                                                                                | 초안(1개 이상)    | [3장](03-io-spec.md)                          |
| 10     | `inputLimits`                             | 입력 제한 설명                                                                                                                                                                                                           | 초안              | 개발자                                        |
| 11     | `preprocessing`                           | 전처리                                                                                                                                                                                                                   | 선택              | 개발자                                        |
| 12     | `outputs`                                 | 출력 항목                                                                                                                                                                                                                | 초안(1개 이상)    | [3장](03-io-spec.md)                          |
| 13     | (키 없음)                                 | 핵심 출력                                                                                                                                                                                                                | 실행 버전 만들 때 | `coreOutputs`로 고름                          |
| 14     | `examples`                                | 예시 입력과 결과                                                                                                                                                                                                         | 초안              | 개발자                                        |
| 15     | `executionLocation`·`inputLocation`       | 처리하는 곳, 입력을 받는 곳                                                                                                                                                                                              | 초안              | 개발자                                        |
| 16     | `environment`                             | 실행 환경(이름 → 글)                                                                                                                                                                                                     | 초안              | 개발자                                        |
| 17     | `gpu`·`secondsPerItem`·`concurrency`      | GPU, 1건 처리 시간(초, 1~86400), 동시 처리 수(1~16)                                                                                                                                                                      | 초안              | 개발자                                        |
| 18     | `operatingHours`                          | 운영 시간                                                                                                                                                                                                                | 선택              | 개발자(`{"always": true}` 또는 요일·시각)     |
| 19     | `referenceInputs`                         | 재현 확인용 기준 입력                                                                                                                                                                                                    | 확정              | 개발자                                        |
| 20     | `referenceOutputs`                        | 기준 결과                                                                                                                                                                                                                | 인도              | 개발자                                        |
| 21     | `compareAggregation`                      | 비교 합산(`all`·`mean`)                                                                                                                                                                                                  | 인도              | 개발자                                        |
| 22     | `seed`                                    | 무작위 시드(`deterministic`, `value`)                                                                                                                                                                                    | 인도              | 개발자                                        |
| 23~25  | `trainingData`·`splitRule`·`evaluation`   | 학습 데이터, 분할 규칙, 평가                                                                                                                                                                                             | 인도              | 개발자                                        |
| 26     | `runScope`                                | 실행할 수 있는 범위(`program`·`organizations`·`projects`). 대상 밖의 실행 요청은 403으로 거부됨([3장](03-io-spec.md#등록할-수-있는-값과-지금-실행되는-조합))                                                             | 확정              | 개발자와 운영자                               |
| 27     | `institutionDeletion`·`sensitiveContent`  | 기관 서버의 입력 삭제 방식, 민감 내용 여부                                                                                                                                                                               | 확정              | 개발자                                        |
| 28     | `resultVisibility`·`resultStorage`        | 결과 열람 범위, 저장 범위. `resultStorage`는 `all`만 지금 실행됨([3장](03-io-spec.md#등록할-수-있는-값과-지금-실행되는-조합))                                                                                            | 확정              | 개발자                                        |
| 29     | `externalLlm`                             | 외부 LLM 사용 여부                                                                                                                                                                                                       | 확정              | 개발자                                        |
| 30~32  | `rightsHolder`·`license`·`thirdPartyData` | 권리자, 사용 허락, 제3자 데이터                                                                                                                                                                                          | 확정              | 개발자                                        |
| 33     | `references`                              | 참고 문헌                                                                                                                                                                                                                | 선택              | 개발자                                        |
| 플랫폼 | `openLevel`·`citation`·`thumbnail`        | 이용 단계 공개 정도(`none`·`list`·`view`·`try`·`run`), 인용 문장, 썸네일 파일 ID                                                                                                                                         | 선택              | 운영자와 협의                                 |

- 이 표는 지금 구현의 대응표입니다. 정본은 `research-model-spec.schema.json`(편집기용)과 플랫폼의 `oilab research-model spec check`입니다.
- 키는 이 이름 그대로여야 합니다. 정해지지 않은 키가 있으면 저장되지 않습니다.

## 등록 순서

등록은 등록 권한이 있는 OILAB 계정이 합니다. 지금은 OILAB 운영자가 개발자가 보낸 명세로 아래를 실행합니다. 개발자는 명세 파일을 먼저 형식 검사([3장](03-io-spec.md#등록하기-전에-규칙-검사))에 통과시켜 보내세요. 아래 명령은 플랫폼 CLI(배포 준비 중)의 `research-model` 명령입니다.

- `version create`의 `coreOutputs`는 핵심 출력(최상위 출력 항목 이름)이고 그 모델의 명세에 있는 이름이어야 합니다(없으면 `core-output-unknown`으로 거부). `kpiEligible`을 `true`로 두려면 그 가운데 `compare`가 `none`이 아닌 항목이 하나 이상 있어야 하고, 없으면 `RESEARCH_MODEL_NOT_COMPARABLE`(400)로 거부됩니다. 이름은 명세의 `versionLabel`이 기본값이고, `versionLabel`은 영문·숫자로 시작해야 합니다.
- 게시한 실행 버전은 고칠 수 없습니다. 가중치·코드·입출력 정의를 바꾸면 새 실행 버전을 만들어 게시합니다.

### 표 회귀 예시: 파일 입력이 없는 모델

```sh
# 플랫폼 CLI(배포 준비 중): 지금은 OILAB 운영자가 실행합니다
oilab research-model create '{"programId": "<사업단 ID>", "ownerOrganizationId": "<기관 ID>", "name": "당도 예측 예시"}'
oilab research-model spec check examples/json/table-regression/spec.json --json
oilab research-model spec save <모델 ID> @examples/json/table-regression/spec.json
oilab research-model version create '{"modelId": "<모델 ID>", "kpiEligible": true, "coreOutputs": ["brix"]}'
oilab research-model publish <모델 ID> <실행 버전 ID>
```

### 탐지 예시: 파일 입력이 있는 모델

파일 입력이 있는 모델(탐지 예시의 `image`)은 명세에 이름·SHA-256·크기만 적은 상태로도 저장할 수 있지만, 예시로 바로 실행(`example run`)하려면 그 파일이 모델의 범위에 업로드돼 있고 명세의 예시 줄에 `fileId`가 있어야 합니다. 없으면 `example run`은 `RESEARCH_MODEL_INPUT_INVALID`(`example-not-runnable`)로 거부됩니다. 그래서 모델을 만든 뒤 파일을 올리고 그 ID를 명세에 적어 다시 저장합니다. 항목 JSON은 `answers.inputs`에서 그 파일 항목 하나만 꺼낸 파일입니다.

```json file=examples/json/detection/image-item.json
{
  "direction": "input",
  "name": "image",
  "label": "이미지",
  "type": "image",
  "shape": {
    "channels": "rgb",
    "maxWidth": 4096,
    "maxHeight": 4096
  },
  "formats": ["image/png"],
  "maxBytes": 10485760,
  "required": true,
  "description": "잎·열매 사진"
}
```

```sh
# 플랫폼 CLI(배포 준비 중): 지금은 OILAB 운영자가 실행합니다
oilab research-model create '{"programId": "<사업단 ID>", "ownerOrganizationId": "<기관 ID>", "name": "잎 탐지 예시"}'
oilab research-model spec file add <모델 ID> example @examples/json/detection/image-item.json examples/detection/input/leaf.png type=image/png --json
# 응답의 file.id·sha256·size를 명세 파일의 answers.examples[0].files.image에 적고 owner.organizationId를 이 모델의 기관 ID로 맞춘 뒤
oilab research-model spec check examples/json/detection/spec.json --json
oilab research-model spec save <모델 ID> @examples/json/detection/spec.json
oilab research-model version create '{"modelId": "<모델 ID>", "kpiEligible": true, "coreOutputs": ["count"]}'
oilab research-model publish <모델 ID> <실행 버전 ID>
```

- 응답의 `file.id`, `file.sha256`, `file.size`를 예시 줄의 `fileId`, `sha256`, `size`에 적습니다. 기준 자료는 `example` 대신 `reference`로 올리고 `referenceInputs`·`referenceOutputs`의 줄에 적습니다.
- 탐지 예시의 핵심 출력 `count`는 `compare`가 `equal`이라 `kpiEligible`을 `true`로 둘 수 있습니다.
- 명세 파일에는 위 파일 줄과 소유 기관 ID를 고친 뒤 `spec check`와 `spec save`를 합니다. `spec file add` 전에 저장해 둔 명세가 있으면 같은 `spec save`로 덮습니다.

다음 장은 [9. 로컬에서 시험하기](09-local-test.md)입니다.
