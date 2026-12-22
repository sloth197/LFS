# LFS 업무 사용 안내

## 검토 및 검증

- 분류 결과에서 완료, 검토, 실패·기타를 구분합니다. 검색 후 파일을 선택해 검토 사유를 확인하고 분류를 수정하거나 승인합니다.
- 승인은 원본의 복사본을 생성합니다. 검토 사유가 남은 문서는 원문과 저장 위치를 확인한 후 승인하세요.
- 계약서와 취업 문서는 정책상 검토 대상으로 지정됩니다. 신뢰도는 모델 자체 수치이며 확률로 해석하지 않습니다.
- 본문 또는 인용 근거가 분류 기준을 뒷받침하지 않거나, 문서 제목이 혼합되거나, 추출이 불완전하면 검토가 필요합니다. 새 카테고리는 자동 근거 검증 규칙이 없으므로 검토 대상으로 처리됩니다.
- 같은 내용이라도 원본 경로가 다르면 별도로 기록합니다. 정책 버전 또는 설정이 바뀌면 기존 결과를 다시 평가합니다.
- 감시 화면은 현재 세션의 대기·분석·완료·실패 상태를 표시합니다. 감시를 다시 시작하면 폴더를 다시 확인하고 같은 경로의 유효한 기존 결과는 재사용합니다.
- Word의 이미지·추가 개체, Excel의 수식·숨김 시트는 검토 경고를 발생시킬 수 있습니다. 이미지 속 텍스트나 수식 결과를 자동 계산하지 않습니다.
- 입력 파일은 최대 64 MiB, 추출 본문은 최대 200만 자입니다. Office 압축 해제 크기 및 Excel 셀 수에도 제한이 있습니다. 초과 파일은 실패로 기록됩니다.

## 별도 평가

다음 명령은 새 폴더에 합성 한국어 문서를 생성하고 별도 평가 DB를 사용합니다.

```powershell
.\.venv\Scripts\python.exe validation_samples.py --folder data\korean_check
.\.venv\Scripts\python.exe run_evaluation.py --labels data\korean_check\labels.json
```

기존 폴더가 있으면 새 이름을 사용하세요. 평가 보고서의 정확도, 검토율, 잘못된 자동 완료 건수, 누락 및 실패를 함께 확인합니다. 합성 문서 결과만으로 실무 정확도를 보장할 수 없습니다. 별도로 승인받은 실제 문서의 정답표를 준비해 같은 방식으로 평가하세요.

대량 시험은 별도 새 폴더로 실행합니다.

```powershell
.\.venv\Scripts\python.exe benchmark.py --folder data\load_check --count 300
```

보고서와 생성 문서에는 경로가 남습니다. 운영 문서를 평가할 때는 저장 위치의 접근 권한과 보존 기간을 관리하세요.

## 장시간 감시 및 장애 시험

`operational_validation.py`는 별도 폴더와 SQLite DB에서 합성 문서를 주기적으로 생성합니다. 감시 작업자를 중간에 한 번 재시작하고 결과를 `report.json`에 기록합니다. 기존 업무 파일은 변경하지 않습니다.

```powershell
.\.venv\Scripts\python.exe operational_validation.py run --folder data\soak_new --hours 24 --interval 300
.\.venv\Scripts\python.exe operational_validation.py stop --folder data\soak_new
```

중지 명령은 실행 중인 시험 폴더에 중지 요청을 남깁니다. 완료 상태는 보고서의 `state`가 `COMPLETED`인지 확인하세요. 시험 중에는 PC와 Ollama가 실행 가능한 상태여야 합니다.

복사 장애 주입 시험은 임시 폴더에서 수행합니다.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_fault_injection.py -v
```

디스크 부족, 네트워크 오류 및 DB 장애는 모의 오류로 검증합니다. Windows 파일 잠금은 실제 임시 파일을 잠가 검사합니다. 정전과 실제 네트워크 드라이브 단절은 별도 시험 환경이 필요합니다.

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
