# Windows 배포

빌드는 Windows와 Python 가상환경, Inno Setup 6이 필요합니다.

```powershell
& .\installer\build.ps1
& .\installer\verify.ps1
```

결과는 `release/LFS-Setup-1.0.0.exe`와 `dist/LFS`에 생성됩니다. 검증은 임시 폴더에 실제 설치와 제거를 수행합니다. 같은 설치 ID의 LFS가 이미 등록되어 있으면 검증을 중지합니다.

설치 프로그램은 현재 사용자 아래에 앱을 설치합니다. 설정과 DB는 `%LOCALAPPDATA%\LFS`에 저장되며 제거 후에도 유지됩니다. Python 설치는 필요하지 않습니다.

분류에는 Ollama와 `qwen3:4b` 모델이 필요합니다. OCR에는 Tesseract와 `kor`, `eng` 데이터가 필요합니다. 설치 후 `LFS-cli.exe doctor`로 준비 상태를 확인하세요. 이 외부 프로그램과 모델은 별도 설치합니다.

배포 파일은 코드 서명되지 않았습니다. 조직 배포 전 서명과 보안 제품 검사를 진행하세요.
