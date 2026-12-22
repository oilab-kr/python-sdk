# 상시 실행

## 시작 전에

- [모델 연결](../README.md#모델-연결)을 마치고 모델 처리 권한이 있는 [서비스 키](../README.md#키-받기)를 JSON 파일로 다운로드하세요. 파일은 모델 폴더 밖에 두세요.
- `service install`에 `--key-file`로 파일 경로를 지정하세요. 생략하면 `OILAB_SERVICE_KEY_FILE`을 씁니다. `OILAB_SERVICE_KEY`는 해제하세요. 설치 도구는 키 값을 저장하지 않습니다.
- 설치할 때와 서비스를 시작할 때마다 파일의 API 주소로 연결해 처리할 수 있는 모델을 확인합니다.

## Linux (systemd)

systemd 247 이상과 Python 3.10 이상이 필요합니다. 개인 계정으로 돌리려면 사용자 서비스, 부팅할 때 전용 계정으로 시작하려면 시스템 서비스를 선택하세요. 한 계정에 사용자 서비스 하나, 장비에 시스템 서비스 하나를 등록할 수 있습니다.

### 1. 설치

`app.py`와 모델 파일이 있는 폴더에서 실행하세요. 시스템 서비스는 관리자만 수정할 수 있는 폴더와 가상환경을 쓰세요. 예시의 `oilab`은 Python과 모델 파일을 읽고 실행할 수 있는 일반 계정입니다. 기관의 실행 계정으로 바꾸세요.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install "oilab @ git+https://github.com/oilab-kr/python-sdk@main"
.venv/bin/oilab-worker fingerprint app:worker
```

### 2. 서비스 등록

사용자 서비스는 실행 계정이, 시스템 서비스는 root가 키 파일을 소유해야 합니다. 아래 예시에서 파일 경로를 실제 경로로 바꾸세요.

#### 사용자 서비스

```sh
chmod 600 "$HOME/.config/oilab/service-key.json"
.venv/bin/oilab-worker service install app:worker --key-file "$HOME/.config/oilab/service-key.json"
.venv/bin/oilab-worker service status
.venv/bin/oilab-worker service logs
```

사용자 서비스는 로그인할 때 시작합니다. 로그아웃 뒤에도 계속 실행하고 부팅 때 시작하려면 관리자가 해당 계정에 `loginctl enable-linger <계정>`을 설정해야 합니다.

#### 시스템 서비스

```sh
sudo chmod 600 /etc/oilab/service-key.json
sudo .venv/bin/oilab-worker service install app:worker --system --run-as oilab --key-file /etc/oilab/service-key.json
sudo .venv/bin/oilab-worker service status --system
sudo .venv/bin/oilab-worker service logs --system
```

`install`은 현재 폴더와 가상환경으로 `oilab-worker.service`를 등록하고 시작합니다. 서비스 파일의 `LoadCredential`에는 키 파일 경로만 들어갑니다. systemd가 시작할 때마다 파일을 읽어 서비스에 전달합니다.

### 3. 확인

`status`에서 `ActiveState=active`, `logs`에서 `OILAB 워커 노드 시작`과 오류 여부를 확인하세요. 로그는 systemd 저널에 남고 `logs`는 최근 100줄을 표시합니다. 오류가 나면 [서비스 등록](troubleshooting.md#서비스-등록)을 확인하세요.

비정상 종료 시 10초 뒤에 다시 시작합니다. 키 거부나 설정 오류(종료 코드 78)로 멈추면 설정을 수정하고 직접 시작하세요. 중지할 때는 워커 노드만 SIGTERM을 받아 다음 실행을 요청하지 않고 이미 받은 실행과 결과 보고를 마칩니다. 응답을 기다리던 요청의 실행까지 처리할 수 있습니다.

`TimeoutStopSec=infinity`로 설정하므로 실행이 끝나지 않으면 서비스 중지와 장비 재부팅이 무기한 지연될 수 있습니다.

### 4. 키 갱신과 등록 해제

만료 전에 서비스 키를 다시 발급받고 같은 경로의 파일을 교체하세요. 소유자와 권한을 확인하고 아래에서 해당하는 명령으로 재시작하세요. `status`와 `logs`로 확인한 뒤 이전 키를 포털 모델 상세 「서비스 키」 탭의 「키 삭제」로 지우세요.

```sh
systemctl --user restart oilab-worker.service
sudo systemctl restart oilab-worker.service
```

등록을 해제하면 워커 노드가 멈추고 서비스 파일이 삭제됩니다. 아래 두 명령 중 등록한 쪽만 실행하세요.

```sh
.venv/bin/oilab-worker service uninstall
sudo .venv/bin/oilab-worker service uninstall --system
```

키 파일과 저널은 남습니다. 더 쓰지 않으면 포털 모델 상세 「서비스 키」 탭의 「키 삭제」로 키를 지우고 해당 키 파일을 삭제하세요. 폴더나 가상환경을 옮길 때는 먼저 등록을 해제한 다음 옮긴 폴더에서 등록하세요.

## Windows (서비스)

관리자 PowerShell에서 작업합니다. 장비 한 대에 `OILABWorker` 서비스 하나를 등록할 수 있습니다. 로그인하지 않아도 부팅할 때 전용 가상 계정 `NT SERVICE\OILABWorker`로 시작합니다.

### 1. 설치

Python 3.10 이상을 모든 사용자가 쓸 수 있게 설치하세요. 관리자만 수정할 수 있는 모델 폴더에 `app.py`와 모델 파일을 두고 그 폴더에서 실행하세요. `windows-service` 옵션으로 Windows 서비스에 필요한 `pywin32`를 함께 설치합니다.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "oilab[windows-service] @ git+https://github.com/oilab-kr/python-sdk@main"
.\.venv\Scripts\oilab-worker.exe fingerprint app:worker
```

### 2. 키 파일 권한 설정

관리자만 수정할 수 있는 폴더에 JSON 파일을 두세요. `protect`는 파일을 관리자 그룹과 서비스 계정만 읽을 수 있도록 권한을 설정합니다.

```powershell
$env:OILAB_SERVICE_KEY_FILE = 'C:\ProgramData\OILABWorker\service-key.json'
.\.venv\Scripts\oilab-worker.exe service protect
```

### 3. 서비스 등록과 확인

먼저 모델 폴더에서 서비스를 등록하세요. `--no-start`를 붙이면 첫 실행을 미루고 부팅 시 자동 시작 설정은 유지합니다. 생략하면 등록 직후 서비스를 시작합니다.

```powershell
.\.venv\Scripts\oilab-worker.exe service install app:worker --key-file "$env:OILAB_SERVICE_KEY_FILE" --no-start
```

등록에 성공하면 Windows에서 전용 가상 계정을 찾을 수 있습니다. 아래 명령은 현재 폴더와 하위 항목에 읽기·실행 권한을 부여합니다. 모델 폴더에서 실행하세요. 서비스는 기본 Python에서 가상환경의 패키지를 불러오므로 기본 Python에도 읽기·실행 권한이 필요합니다.

```powershell
icacls.exe . /grant 'NT SERVICE\OILABWorker:(OI)(CI)RX' /T
```

권한 설정에 성공하면 서비스를 시작하고 상태와 로그를 확인하세요.

```powershell
Start-Service OILABWorker
.\.venv\Scripts\oilab-worker.exe service status
.\.venv\Scripts\oilab-worker.exe service logs
```

서비스는 등록할 때의 폴더와 가상환경을 계속 사용합니다. 레지스트리에는 키 파일 경로만 남습니다. `status`에서 `RUNNING`, `logs`에서 `OILAB 워커 노드 시작`과 오류 여부를 확인하세요. 오류가 나면 [서비스 등록](troubleshooting.md#서비스-등록)을 확인하세요.

워커 노드 로그는 `%ProgramData%\OILABWorker\logs\worker.log`에 남습니다. `logs`는 최근 100줄을 표시합니다. 파일이 5 MiB에 이르면 이전 로그를 최대 3개까지 보관합니다.

예기치 않게 종료되면 처음에는 10초, 두 번째는 30초, 이후에는 60초 뒤에 다시 시작합니다. 하루 동안 실패가 없으면 처음 간격으로 돌아갑니다. 키나 설정 오류로 멈추면 설정을 수정한 뒤 직접 시작하세요.

### 실행 취소와 서비스 중지

실행을 취소하면 핸들러에 취소를 알립니다. 10초 안에 끝나지 않으면 핸들러를 강제로 종료합니다. Windows에서는 핸들러와 하위 프로세스를 Job Object로 묶어 함께 종료합니다. 다음 실행 때 핸들러와 setup이 다시 시작합니다.

서비스를 중지하면 다음 실행을 요청하지 않고 이미 받은 실행과 결과 보고를 마칩니다. 응답을 기다리던 요청의 실행까지 처리할 수 있습니다. 장비를 종료할 때는 Windows의 종료 제한 시간이 적용되므로 긴 작업이 있다면 미리 `Stop-Service OILABWorker`로 서비스를 중지하세요.

### 4. 키 갱신과 등록 해제

만료 전에 서비스 키를 다시 발급받고 같은 경로의 파일을 교체한 뒤 2단계에서 권한을 다시 설정하세요. 서비스가 실행 중이면 아래 명령으로 재시작합니다. 이미 멈춘 경우에는 `Start-Service OILABWorker`를 쓰세요. 3단계의 `status`와 `logs`로 확인한 다음 이전 키를 포털 모델 상세 「서비스 키」 탭의 「키 삭제」로 지우세요.

```powershell
Restart-Service OILABWorker
```

등록을 해제하려면 다음 명령을 실행하세요.

```powershell
.\.venv\Scripts\oilab-worker.exe service uninstall
```

등록 해제 명령은 서비스가 멈출 때까지 최대 24시간 기다린 뒤 등록을 삭제합니다. 시간이 초과되면 중지 상태를 확인하고 다시 실행하세요. 키 파일과 로그는 남습니다. 더 쓰지 않으면 포털 모델 상세 「서비스 키」 탭의 「키 삭제」로 키를 지우고 키 파일을 삭제하세요.

## 동작 확인

등록만으로는 모델 실행 여부를 알 수 없습니다. 실행을 요청한 뒤 로그에 `실행 받음`과 `완료 보고`가 차례로 남는지 확인하세요. [로그 문구](troubleshooting.md#로그-문구)에서 실패 이유와 대처 방법을 찾을 수 있습니다.

## 버전 올리기

1. [Releases](https://github.com/oilab-kr/python-sdk/releases)에서 새 태그의 변경 내용을 읽습니다.
2. 서비스를 중지하고 같은 가상환경에 해당 태그를 설치합니다. Windows에서는 `oilab` 대신 `oilab[windows-service]`를 쓰세요. Windows 서비스라면 아래와 다음 단계의 `pip`는 `.\.venv\Scripts\python.exe -m pip`, `oilab-worker`는 `.\.venv\Scripts\oilab-worker.exe`로 실행합니다.

   ```sh
   pip install --upgrade "oilab @ git+https://github.com/oilab-kr/python-sdk@<새 태그>"
   ```

3. [환경변수](configuration.md#환경변수)를 설정하고 `oilab-worker test app:worker`가 모델마다 「정상」을 내는지 확인합니다.
4. 서비스를 다시 시작하고 상태와 로그를 확인합니다.
5. `oilab-worker --version`으로 올린 버전을 확인합니다. 포털 모델 상세의 「워커 노드」 탭에도 워커 노드마다 SDK 버전이 나옵니다. 올린 뒤의 실행은 실행 상세의 「워커 노드」 줄에 `SDK <버전>`으로 기록됩니다.

올린 뒤에 모델 실행 버전을 다시 등록해야 하는지는 무엇이 바뀌었는지로 정합니다.

| 바뀐 것                                           | 모델 지문               | 할 일                                                                                           |
| ------------------------------------------------- | ----------------------- | ----------------------------------------------------------------------------------------------- |
| SDK만 올림                                        | 그대로                  | 실행 버전을 그대로 씁니다                                                                       |
| 모델 가중치나 `model_files`에 적은 코드가 바뀜    | 바뀜                    | 지문을 다시 내고 새 실행 버전을 등록합니다([지문 명령](guide/08-fingerprint-spec.md#지문-명령)) |
| 컨테이너 이미지 안에서 SDK를 올림                 | 바뀜(이미지 다이제스트) | 새 실행 버전을 등록하고 게시합니다                                                              |
| `model_files`에 넣은 가상환경이나 SDK 폴더가 바뀜 | 바뀜                    | 지문에는 모델 파일만 넣고 새 실행 버전을 등록합니다([설정](configuration.md#모델-지문))         |
