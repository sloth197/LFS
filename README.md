# LFS — Local File Sorter

로컬 AI로 문서 내용을 분석하고 분류하는 Windows 프로그램입니다. Ollama가 분류를 제안하며, 사용자가 승인한 문서를 카테고리별 폴더에 복사합니다.

## 주요 기능

- **문서 분석** — PDF, DOCX, XLSX, TXT, Markdown 지원
- **로컬 AI** — Ollama와 허용된 로컬 모델 사용
- **OCR** — 스캔 PDF의 텍스트 추출
- **폴더 감시** — 새 파일 자동 분석
- **검토·승인** — 분류 수정, 승인, 복사 되돌리기
- **분류 결과** — 완료·검토 이력 검색, 카테고리 필터, CSV 내보내기
- **운영 관리** — 대기열 재개, 복사 복구, 암호화 백업 및 감사 기록

## 화면 구성

| 화면 | 기능 |
| --- | --- |
| 대시보드 | 현재 작업 진행률과 처리 파일 표시 |
| 분류 결과 | 누적 완료·검토 이력 검색 및 조회 |
| 설정 | OCR, 신뢰도, 중복 처리 및 운영 도구 |

## 설치 및 실행

### 요구 사항

- Windows, Python 3.11 이상
- Ollama 및 qwen3:4b 모델
- Tesseract OCR과 한국어·영어 언어 데이터

### 소스 실행

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
ollama pull qwen3:4b
.\.venv\Scripts\python.exe main.py doctor
.\.venv\Scripts\python.exe gui.py
~~~

## 실제 사용 방법

1. 입력 폴더와 분류 저장 폴더를 지정합니다.
2. 사용할 로컬 모델을 선택합니다.
3. 스캔 시작 또는 감시 시작을 누릅니다.
4. 검토가 필요한 파일을 확인하고 분류를 수정합니다.
5. 선택 승인으로 문서를 복사합니다.
6. 분류 결과 탭에서 누적 이력을 조회합니다.

## 검증 결과

최근 로컬 평가에서 자동 테스트 45개가 통과했습니다. 업무형 합성 문서 50개의 정확도는 98%, 검토 필요는 26개, 검토 없이 통과한 오분류는 0개였습니다. 처리 시간은 69.7초였습니다.

비밀유지 약정서 1건은 기타 문서로 분류되어 검토 대상으로 표시됐습니다. 실제 회사 문서의 정확도는 별도로 검증해야 합니다.

## 데이터 보호

- 승인 시 원본을 유지하고 복사본의 해시를 확인합니다.
- 본문 캐시는 기본적으로 비활성화됩니다.
- 백업은 Windows DPAPI 사용자 키에 의존합니다.
- DB와 문서 폴더의 접근 권한 및 디스크 암호화를 별도로 관리하세요.

## Windows 배포

PyInstaller와 Inno Setup 6으로 설치 파일을 빌드할 수 있습니다.

~~~powershell
.\installer\build.ps1
~~~

현재 설치 파일은 코드 서명되지 않았습니다. 조직의 애플리케이션 제어 정책에 따라 실행이 차단될 수 있습니다.

## 운영 문서

- [실제 사용 안내](BUSINESS_RUNBOOK.md)
- [분류·보안·복구 기준](BUSINESS_CONTROLS.md)
- [Windows 배포 안내](installer/README.md)
