# LFS 업무 사용 안내

## 설치

Windows에서 Python 3.11 이상, Ollama, Tesseract OCR을 준비합니다. Tesseract에는 `kor`, `eng` 언어 데이터가 필요합니다. 기본 설치 경로는 `C:\Program Files\Tesseract-OCR\tesseract.exe`이며 다른 경로는 PATH에 등록합니다.

저장소 폴더에서 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
ollama pull qwen3:4b
ollama list
.\.venv\Scripts\python.exe main.py doctor
.\.venv\Scripts\python.exe gui.py
```

Ollama가 실행 중이어야 합니다. 필요하면 별도 터미널에서 `ollama serve`를 실행합니다. `doctor`는 모델과 OCR 설치 상태를 확인합니다. 기본 보조 모델은 비활성화되어 있습니다. 사용할 모델을 설치한 뒤 `config.json`의 `fallback_model`에 정확한 모델 이름을 입력할 수 있습니다.

## 안전한 시범 운영

1. 원본과 별도의 입력 사본 폴더 및 저장 폴더를 만듭니다. 두 폴더는 서로 포함하지 않도록 합니다.
2. 대표 문서를 카테고리별로 모으고 실제 정답을 기록합니다. 스캔 PDF, 표가 있는 문서, 혼합 PDF도 포함합니다.
3. GUI에서 폴더와 모델을 지정하고 스캔합니다. 결과의 내용과 근거를 사람이 확인한 뒤 승인합니다. 승인은 원본을 복사하며 기존 파일을 덮어쓰지 않습니다.
4. 오분류는 수정합니다. 신뢰도가 낮으면 검토 필요로 표시됩니다. 신뢰도는 모델의 자체 응답으로 실제 정확도 확률을 보장하지 않습니다.
5. 저장된 복사본과 원본을 대조하고 되돌리기를 시험합니다. 변경된 복사본은 자동 삭제하지 않습니다.
6. 실제 정답과 비교해 기준을 정한 후 소량씩 확대합니다. 감시는 폴더가 안정된 파일을 재시도하며 GUI를 종료하면 중지됩니다.

CLI 예시입니다.

```powershell
.\.venv\Scripts\python.exe main.py scan --input "C:\LFS-Input"
.\.venv\Scripts\python.exe main.py list
.\.venv\Scripts\python.exe main.py approve 1 --target "C:\LFS-Output"
.\.venv\Scripts\python.exe main.py undo 1
```

정확도 평가용 JSON은 파일의 절대 경로를 키로, 카테고리를 값으로 사용합니다. `main.py evaluate --labels labels.json`으로 비교합니다. 정확도 분모에는 누락된 파일도 포함됩니다.

## 데이터와 운영

- 문서는 구간으로 나누어 로컬 모델에 전달합니다. 일부 구간만 분석하거나 OCR이 누락되면 검토 대상으로 지정합니다.
- 본문 캐시는 기본 비활성화입니다. 이전 버전의 캐시는 자동 삭제되지 않습니다. DB에는 경로, 분류 근거, 파일 해시와 작업 기록이 남습니다. 접근 권한을 제한하고 조직의 보존 정책을 적용하세요.
- 작업 기록은 `data/aisorter.db`의 `audit_events`에 해시 연결 방식으로 남습니다. OS 계정 이름은 별도 인증을 제공하지 않으며 외부 보관 없이 전체 재작성이나 끝부분 삭제를 탐지할 수 없습니다.
- 승인된 기록은 되돌리기 전까지 삭제할 수 없습니다. 되돌리기는 복사본 해시가 일치할 때만 삭제합니다. 삭제된 분류 기록의 감사 이벤트는 남습니다.
- 프로그램을 종료한 상태에서 DB와 설정, 원본 및 저장 폴더를 백업합니다. 복구 절차를 별도 환경에서 시험하세요. 파일 복사와 DB 기록은 하나의 원자적 작업이 아니므로 정전이나 강제 종료 후에는 복사본과 기록을 대조해야 합니다.
- 폴더 권한, 디스크 암호화, 백업, 계정 관리와 보존 기간은 운영 환경에서 설정해야 합니다. 여러 사용자의 권한 분리, 중앙 감사, 자동 복구는 제공하지 않습니다.

## 검증

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tesseract 또는 한국어와 영어 데이터가 없으면 실제 OCR 테스트는 건너뜁니다. 자동 테스트의 Ollama 응답은 모의 서버를 사용합니다. 실제 모델과 업무 문서의 정확도는 시범 운영으로 확인하세요.


## 운영 도구와 복구

GUI의 운영 도구에서 대기열, 카테고리 기준, 암호화 백업, 복구, 감사 기록을 확인합니다. 대기열 상세에서 실패 파일을 확인한 뒤 재시도하세요. 변경된 원본은 내용을 확인한 후 재시도합니다. 설정 변경으로 정지한 작업은 기존 설정을 복원하거나 새 작업으로 시작합니다.

백업 복구는 새 폴더에만 생성됩니다. 원본과 저장 폴더는 별도 백업하고, 실제 복구 시에는 프로그램을 종료한 뒤 DB와 설정을 대조하세요. DPAPI 키가 없는 다른 사용자나 장비에서는 복구가 실패할 수 있습니다. 자세한 명령과 한계는 BUSINESS_CONTROLS.md를 참조하세요.
