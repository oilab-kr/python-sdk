# 모델 연동 개발 안내

> **AI 에이전트·개발자용 원문**
>
> - 저장소: <https://github.com/oilab-kr/python-sdk>
> - 에이전트용 규칙 [AGENTS.md](../../AGENTS.md)와 문서 목록 [llms.txt](../../llms.txt)가 저장소 맨 위에 있습니다.
> - AI 에이전트에게는 이 저장소를 주면 됩니다.

이 안내는 기관의 모델을 OILAB에 연결하려는 개발자가 SDK로 코드를 짜는 순서를 따라가는 문서입니다. 설치부터 핸들러 작성, 입력·출력 정의 JSON, 입력과 결과의 타입별 코드, Python이 아닌 모델, 실패 코드, 모델 지문과 등록명세, 로컬 시험, 운영 연결까지 장마다 실제로 도는 코드와 JSON 예시가 있습니다.

이 안내대로 모델을 SDK로 워커 노드에 붙이고, 등록명세를 OILAB 운영자에게 넘기면 됩니다.

## 읽는 순서

| 장                                                | 하는 일                                                                       |
| ------------------------------------------------- | ----------------------------------------------------------------------------- |
| [연동 전에 먼저 볼 것](00-overview.md)            | 입력·출력 타입, 탐지 예시의 입력·출력 JSON, 핸들러의 꼴, 지킬 규칙, 준비할 것 |
| [1. 설치와 첫 확인](01-install.md)                | SDK를 설치하고 버전을 확인                                                    |
| [2. 모델을 핸들러로 감싸기](02-handler.md)        | 모델 함수를 `@worker.handler()`로 등록                                        |
| [3. 입력·출력 정의 JSON](03-io-spec.md)           | 모델이 받고 내는 값을 JSON 항목으로 정의                                      |
| [4. 입력 받기](04-inputs.md)                      | 입력 타입별로 핸들러가 받는 값                                                |
| [5. 결과 돌려주기](05-outputs.md)                 | 출력 타입별로 핸들러가 돌려줄 값                                              |
| [6. Python이 아닌 모델](06-non-python.md)         | `OILAB_INPUT_JSON`·`OILAB_OUTPUT_JSON`으로 프로그램을 연결                    |
| [7. 실패와 코드](07-failures.md)                  | 실패 코드 네 개와 보내는 방법                                                 |
| [8. 모델 지문과 등록명세](08-fingerprint-spec.md) | 지문 명령, 등록명세에 들어가는 값                                             |
| [9. 로컬에서 시험하기](09-local-test.md)          | 서버 없이 핸들러와 전체 흐름 확인                                             |
| [10. 운영에 연결하기](10-connect.md)              | 키, 허용할 주소 두 곳, `test`·`once`·`run`                                    |
| [11. 실행 결과 확인하기](11-check-run.md)         | 실행 요청과 결과를 CLI와 화면에서 확인                                        |

## 예시 파일

예시 모델은 셋이고, 모두 이 저장소의 `examples/`에 있습니다. 장마다 같은 파일을 인용하며 문서와 파일이 어긋나면 테스트가 실패합니다.

| 모델                                 | 입력                             | 출력                                                          |
| ------------------------------------ | -------------------------------- | ------------------------------------------------------------- |
| 탐지(`examples/detection`)           | 이미지 `image`, 숫자 `min_score` | 상자 `objects`, 점수 `labels`, 개수 `count`, 이미지 `overlay` |
| 표 회귀(`examples/table-regression`) | 표 `samples`                     | 숫자 `brix`, `rows`                                           |
| 모든 타입(`examples/types`)          | 8가지 입력 타입 모두             | 9가지 출력 타입 모두                                          |

JSON 묶음은 `examples/json/<모델>/` 아래에 있습니다.

| 파일                                                          | 내용                                                                           |
| ------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `spec.json`                                                   | 등록명세 본문(인도 단계). 입력·출력 정의, 예시, 지문이 들어 있음               |
| `json-schema.json`                                            | 실행 버전의 `jsonSchema`: 입력 `input`과 출력 `output` 검사용                  |
| `input.json`                                                  | 핸들러가 받는 실행 입력(파일은 `{fileId, sha256}`)                             |
| `output.json`                                                 | 워커 노드가 완료 보고에 싣는 출력(파일은 `{fileId, sha256}`)                   |
| `fingerprint.json`                                            | `oilab-worker fingerprint`의 출력                                              |
| `oilab-input.json`·`oilab-input-csv.json`·`oilab-output.json` | Python이 아닌 프로그램이 읽고 쓰는 JSON                                        |
| `image-item.json`(탐지만)                                     | 예시 파일 업로드 명령에 주는 파일 항목 하나(`spec.json`의 `answers.inputs[0]`) |
| `run.json`(탐지만)                                            | `oilab research-model run show --json`(CLI는 배포 준비 중)의 결과 예시         |
| `io.json`(모든 타입만)                                        | 모든 입력·출력 타입의 항목 정의 목록                                           |

## 기준과 한계

- 값의 규칙은 지금 구현 기준입니다. 정본은 플랫폼 코드이고, 실행 버전의 `jsonSchema`(`oilab research-model version show`, CLI는 배포 준비 중)가 그 모델의 입력·출력 판정입니다. 이 안내의 표는 그 규칙을 읽기 쉽게 정리한 것입니다.
- 서비스 키는 운영자나 모델 관리자가 발급합니다. 모델 실행 중계가 꺼져 있으면 API가 `RESEARCH_MODEL_RUNS_OFF`(503)로 답합니다([운영에 연결하기](10-connect.md)).
