#define AppVersion "1.0.0"
[Setup]
AppId={{7B604F6C-4454-4AFB-8D99-30D06C58E880}
AppName=LFS
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\LFS
DefaultGroupName=LFS
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=LFS-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\LFS.exe
CloseApplications=yes
WizardStyle=modern

[Files]
Source: "..\dist\LFS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Tasks]
Name: "desktopicon"; Description: "바탕화면 바로가기 만들기"; Flags: unchecked

[Icons]
Name: "{group}\LFS"; Filename: "{app}\LFS.exe"; WorkingDir: "{app}"
Name: "{group}\LFS 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\LFS"; Filename: "{app}\LFS.exe"; Tasks: desktopicon; WorkingDir: "{app}"

[Run]
Filename: "{app}\LFS.exe"; Description: "LFS 실행"; Flags: nowait postinstall skipifsilent

[Messages]
FinishedLabel=LFS 설치가 완료되었습니다.%n%n분류에는 Ollama와 qwen3:4b 로컬 모델이 필요합니다. PDF OCR에는 Tesseract와 kor, eng 언어 데이터가 필요합니다. 사용 안내를 확인하세요.
