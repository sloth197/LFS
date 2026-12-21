# LFS

업무용 설치와 운영 절차는 [업무 사용 안내](BUSINESS_RUNBOOK.md)를 참고하세요.
분류 기준, 개인정보 보호, 복사 복구와 평가 방법은 [업무 분류 운영 기준](BUSINESS_CONTROLS.md)에 정리했습니다.
**Local LLM File Sorter Program**


# LFS — Local LLM File Sorter

로컬 LLM을 사용해 파일 내용을 분석하고 자동으로 분류하는 Windows 프로그램입니다.

> ⚠️ Work in Progress  
> 현재 개발 중이며 기능과 UI가 변경될 수 있음

## 주요 기능

- 파일 내부 내용 기반 분류
- Ollama 로컬 LLM 연동
- Qwen 모델 지원
- PDF·DOCX·XLSX·TXT·Markdown 분석
- 스캔 PDF OCR 지원
- 다운로드 폴더 감시
- 분류 결과 검토 및 수정
- 승인된 파일을 카테고리 폴더로 복사

## 현재 상태

- [x] 기본 파일 분류
- [x] Ollama 연동
- [x] OCR 연동
- [x] 파일 감시
- [x] 분류 수정 및 승인
- [x] 기본 GUI
- [ ] 대량 파일 성능 최적화
- [ ] 다양한 실제 파일 검증
- [x] 설치 프로그램 제작
- [x] `.exe` 패키징
- [ ] 최종 안정화

Windows 빌드와 검증 절차는 [배포 안내](installer/README.md)를 참고하세요. 설치 파일 실행은 조직의 애플리케이션 제어 정책과 서명 요건을 확인해야 합니다.

## 요구 사항

- Windows
- Python 3.11 이상
- Ollama
- Tesseract OCR
- Qwen 계열 로컬 모델

## 실행 방법

```powershell
pip install -r requirements.txt
python gui.py
# 검증 결과

검수 보고서는 별도 업무 문서 보관함에서 관리합니다. 배포 검증 절차는 [배포 안내](installer/README.md)를 참고하세요.
