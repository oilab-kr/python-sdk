# 버전 올리기와 호환

## 태그로 고정

SDK는 출시 태그마다 GitHub Releases에 공개됩니다. 첫 출시 태그가 나오기 전에는 `main`으로 설치하고, 태그가 나온 뒤에는 설치 명령과 의존성 목록에 늘 태그를 적으세요.

```text
# requirements.txt
oilab @ git+https://github.com/oilab-kr/python-sdk@<태그>
```

- 브랜치 이름(`main` 등)으로 설치하지 마세요. 같은 명령이 날마다 다른 코드를 받게 됩니다.
- 설치한 버전은 `oilab-worker --version`이나 `python -c "import oilab; print(oilab.__version__)"`로 확인합니다.
- 워커 노드는 받기 요청과 완료 보고에 SDK 버전을 실어 보내고 플랫폼은 실행마다 어느 버전이 처리했는지 기록합니다.

## 버전 올리기

1. Releases에서 새 태그의 변경 내용을 읽습니다.
2. 같은 가상환경에 새 태그를 설치합니다.

   ```sh
   pip install --upgrade "oilab @ git+https://github.com/oilab-kr/python-sdk@<새 태그>"
   ```

3. `oilab-worker test app:worker`가 모델마다 「정상」을 내는지 확인합니다.
4. 워커 노드를 중지하고 다시 시작합니다. Linux에서 `run`에 SIGTERM을 보내거나 Ctrl+C를 누르면 다음 실행을 요청하지 않고 이미 받은 실행을 마칩니다. Windows 콘솔에서는 Ctrl+C가 핸들러 자식 프로세스도 중단시켜 처리 중인 실행이 `model-error`로 끝날 수 있습니다. 실행을 마친 뒤 중지하려면 [Windows 서비스](service.md#windows-서비스)로 실행하고 관리자 PowerShell에서 `Stop-Service OILABWorker`를 쓰세요. 서비스는 `Start-Service OILABWorker`로 다시 시작합니다.

## 장비 정보 보고

`run`과 `once`는 일감을 받기 전에 모델마다 장비 정보를 보냅니다. 서버가 보고를 지원하지 않거나 한 모델의 보고를 받지 못해도 다른 모델의 보고와 일감 받기는 계속됩니다. 서버 응답이 403이나 404이면 해당 보고만 건너뜁니다. 그 밖의 전송 실패는 워커 노드 로그에 경고로 남습니다. 핸들러와 실행 지문은 여전히 필요합니다.

## 모델 지문과 SDK 버전

모델 지문은 `model_files`와 `OILAB_IMAGE_DIGEST`로만 계산하며 SDK 버전은 들어가지 않습니다. 그래서 SDK만 올리면 지문이 그대로이고 실행 버전을 새로 등록할 필요가 없습니다.

다음 두 경우는 예외입니다.

- 컨테이너 이미지 안에서 SDK를 올리면 이미지 다이제스트가 바뀌어 지문도 바뀝니다. 새 실행 버전을 등록하고 게시하세요.
- `model_files`에 가상환경이나 SDK 폴더를 넣었다면 그 파일이 바뀌어 지문도 바뀝니다. 지문에는 모델 파일만 넣으세요.

## 지원 Python

- Python 3.10 이상과 `httpx`(0.27 이상, 1 미만)를 씁니다. [Windows 서비스](service.md#windows-서비스)에는 `pywin32`도 필요합니다.
- 핸들러가 띄운 프로그램을 함께 종료할 때 Linux에서는 프로세스 그룹을, Windows에서는 Job Object를 씁니다.
