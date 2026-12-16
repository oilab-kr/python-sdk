# 11. 실행 결과 확인하기

워커 노드가 연결되면 실행을 요청하고 결과를 확인합니다. 모델 등록과 시험 실행 요청은 지금 OILAB 운영자가 하고, 개발자는 플랫폼 CLI가 배포되면(배포 준비 중) 같은 명령으로 직접 확인할 수도 있습니다(체험 단계 권한 필요).

## 실행 요청과 확인

파일 입력은 먼저 업로드하고, 응답의 파일 ID와 SHA-256을 입력 값에 넣어 실행을 요청합니다. 요청 본문은 `examples/json/detection/input.json`의 입력을 `input`에 담은 꼴입니다.

```sh
# 플랫폼 CLI(배포 준비 중): 지금은 OILAB 운영자가 실행합니다
# SDK 폴더에서
oilab research-model run file upload <모델 ID> image examples/detection/input/leaf.png type=image/png --json
oilab research-model run create @run-request.json --json
oilab research-model run wait <실행 ID>
oilab research-model run show <실행 ID> --json
```

```json
{
  "modelId": "<모델 ID>",
  "purpose": "try",
  "input": {
    "image": {
      "fileId": "<파일 ID>",
      "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e"
    },
    "min_score": 0.6
  }
}
```

- `purpose`는 `try`(체험) 또는 `general`(일반)입니다. 등록명세의 예시로 바로 실행하려면 `oilab research-model example run <모델 ID> <예시 ID>`를 씁니다. 파일 입력이 있는 예시는 먼저 [예시 파일 업로드(탐지 예시)](08-fingerprint-spec.md#탐지-예시-파일-입력이-있는-모델)를 해야 합니다.
- `run wait`는 끝날 때까지 2~10초 간격으로 조회합니다(기본 600초). 성공하면 종료 코드 0, 실패·만료·취소는 1, 시간 초과는 4입니다.
- 같은 요청을 다시 보내도 같은 실행이 되게 하려면 `--idempotency-key=<영문·숫자·_·- 16~128자>`(`[A-Za-z0-9_-]{16,128}`)를 붙입니다.
- 입력·결과 본문은 요청한 사람만 볼 수 있습니다.

## 결과 JSON

`run show --json`의 결과입니다. 값은 예시이며 필드 이름과 꼴은 실제와 같습니다.

```json file=examples/json/detection/run.json
{
  "id": "run-1",
  "programId": "program-1",
  "modelId": "model-1",
  "versionId": "version-1",
  "specVersion": 1,
  "purpose": "try",
  "status": "succeeded",
  "failureCode": null,
  "failureDetail": null,
  "mine": true,
  "baselineRunId": null,
  "pinnedModelFingerprint": "dad3290278f135ba4ac319de844c4706dcf25a0ce67f620da5aeddf66fb5d050",
  "reportedModelFingerprint": "dad3290278f135ba4ac319de844c4706dcf25a0ce67f620da5aeddf66fb5d050",
  "inputSha256": "da6f644929cb7e96878fbf4adc2505627eccebd06c40fb4a6a524c8cbd93e98d",
  "outputSha256": "53b0da5e35cbee07fb265d64abb4dd7e4b8105dbfa78c3258ed22bd45f3d7400",
  "input": {
    "image": {
      "fileId": "file-image",
      "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e"
    },
    "min_score": 0.6
  },
  "output": {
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
  },
  "inputAvailable": true,
  "files": [
    {
      "direction": "input",
      "item": "image",
      "ordinal": 0,
      "fileId": "file-image",
      "institutionRef": null,
      "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e",
      "size": 463
    },
    {
      "direction": "output",
      "item": "overlay",
      "ordinal": 0,
      "fileId": "out-overlay",
      "institutionRef": null,
      "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e",
      "size": 463
    }
  ],
  "attempts": 1,
  "maxAttempts": 3,
  "queueDeadlineAt": "2026-12-14T01:02:00.000Z",
  "runDeadlineAt": "2026-12-14T01:03:05.000Z",
  "purgeAt": "2027-01-13T01:00:00.000Z",
  "createdAt": "2026-12-14T01:00:00.000Z",
  "startedAt": "2026-12-14T01:00:05.000Z",
  "finishedAt": "2026-12-14T01:00:20.000Z"
}
```

| 필드                                                | 뜻                                                                                                            |
| --------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `status`                                            | `queued` → `running` → `verifying` → `succeeded`·`failed`·`expired`·`cancelled`. 뒤의 넷이 끝 상태            |
| `failureCode`·`failureDetail`                       | 실패한 이유. 코드는 [오류와 문제 해결](../troubleshooting.md)                                                 |
| `pinnedModelFingerprint`·`reportedModelFingerprint` | 게시 때 고정한 모델 지문과 워커 노드가 보고한 모델 지문. 같아야 성공                                          |
| `inputSha256`·`outputSha256`                        | 입력과 보고한 출력을 정규화한 JSON의 SHA-256. 파일 ID가 바뀌면 파일 내용이 같아도 이 JSON의 지문이 달라집니다 |
| `files`                                             | 입력·출력 파일의 항목, 파일 ID, SHA-256, 크기                                                                 |
| `attempts`·`maxAttempts`                            | 몇 번째 시도인지, 시도 상한(3)                                                                                |
| `queueDeadlineAt`·`runDeadlineAt`·`purgeAt`         | 대기 기한(체험 120초), 첫 임대부터 센 총 실행 기한(10장의 계산), 보관 기한(만든 때부터 30일)                  |

결과 파일은 `oilab research-model run file download <실행 ID> <파일 ID> <저장 경로>`로 받습니다.

## 화면에서 확인

OILAB 포털에서도 같은 값을 볼 수 있습니다. 포털의 모델 허브와 실행 이력 화면은 아직 열리지 않았으며, 아래 그림은 열렸을 때의 모습을 보이는 예시 화면입니다. 열리기 전에는 운영자가 위의 CLI 명령으로 같은 값을 확인해 알려 줍니다.

화면에는 서로 다른 두 가지 상태가 나옵니다.

| 상태                                                | 어디에 보이나                  | 뜻                                                                                                                                                                                                                                                             |
| --------------------------------------------------- | ------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 「연결됨」 · 「응답 없음」 · 「워커 노드 없음」     | 모델 목록과 상세의 머리        | 이 모델의 실행 상태. 키가 살아 있는 워커 노드가 90초 안에 접속했으면 「연결됨」, 살아 있는 키는 있으나 90초 안에 접속한 워커 노드가 없으면(운영 시간 안에서만) 「응답 없음」, 이 모델을 받는 살아 있는 키가 없으면(발급 전이거나 삭제·만료) 「워커 노드 없음」 |
| 「키 없음」 · 「접속 없음 · 키 있음」 · 「접속 중」 | 모델 상세의 「워커 노드」 항목 | 워커 노드의 접속 상태. 키가 없으면 「키 없음」, 키는 있고 접속이 없으면 「접속 없음 · 키 있음」, 키가 있고 접속하면 「접속 중」                                                                                                                                |

그림에서 A·B 같은 글자는 그림 아래 설명과 짝입니다.

## 확인할 것

1. 실행 상태가 `succeeded`이고 `failureCode`가 `null`입니다.
2. `pinnedModelFingerprint`와 `reportedModelFingerprint`가 같고 `oilab-worker fingerprint`의 `fingerprint`와도 같습니다.
3. `output`이 [입력·출력 정의](03-io-spec.md)에 맞습니다. 안 맞으면 `OUTPUT_INVALID`입니다.
4. 같은 입력으로 다시 실행한 결과는 파일은 항목별 SHA-256으로, 그 밖의 값은 항목마다 정의한 `compare` 규칙으로 견줍니다. 출력 파일 ID가 실행마다 달라 `outputSha256` 전체를 견주지는 못합니다.

끝났습니다. 막히는 곳은 [오류와 문제 해결](../troubleshooting.md)에서 증상으로 찾으세요.
