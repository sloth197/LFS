$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
$iscc = Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'
if (!(Test-Path -LiteralPath $iscc)) { $iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' }
if (!(Test-Path -LiteralPath $python)) { throw '프로젝트 가상환경이 필요합니다.' }
if (!(Test-Path -LiteralPath $iscc)) { throw 'Inno Setup 6이 필요합니다.' }
function Invoke-BuildStep([string]$program, [string[]]$arguments) {
    & $program @arguments
    if ($LASTEXITCODE -ne 0) { throw "빌드 단계 실패: $program ($LASTEXITCODE)" }
}
Invoke-BuildStep $python @('-m','pip','install','-r','installer/requirements-build.txt')
$common = @('-m','PyInstaller','--noconfirm','--clean','--onedir','--add-data',"${root}\installer\default_config.json;.")
Invoke-BuildStep $python ($common + @('--windowed','--name','LFS','--distpath','dist','--workpath','build/gui','--specpath','build/spec','gui.py'))
Invoke-BuildStep $python ($common + @('--console','--name','LFS-cli','--distpath','build/cli-dist','--workpath','build/cli','--specpath','build/spec','main.py'))
Copy-Item -LiteralPath 'build/cli-dist/LFS-cli/LFS-cli.exe' -Destination 'dist/LFS/LFS-cli.exe' -Force
Copy-Item -Path 'build/cli-dist/LFS-cli/_internal/*' -Destination 'dist/LFS/_internal' -Recurse -Force
Invoke-BuildStep $iscc @('installer/LFS.iss')
