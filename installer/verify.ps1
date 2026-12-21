$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$setup = Join-Path $root 'release\LFS-Setup-1.0.0.exe'
$registry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{7B604F6C-4454-4AFB-8D99-30D06C58E880}_is1'
if (!(Test-Path -LiteralPath $setup)) { throw '설치 파일이 없습니다.' }
if (Test-Path -LiteralPath $registry) { throw 'LFS가 이미 설치되어 있습니다. 기존 설치 보호를 위해 검증을 중지합니다.' }
$base = Join-Path ([IO.Path]::GetTempPath()) ('LFS-verify-' + [guid]::NewGuid().ToString('N'))
$install = Join-Path $base 'app'
$profile = Join-Path $base 'profile'
New-Item -ItemType Directory -Path $base,$profile | Out-Null
$oldLocal = $env:LOCALAPPDATA
$oldQt = $env:QT_QPA_PLATFORM
$passed = $false
function Assert-Exit([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "$step 실패 ($LASTEXITCODE)" }
}
try {
    $env:LOCALAPPDATA = $profile
    $env:QT_QPA_PLATFORM = 'offscreen'
    $p = Start-Process -FilePath $setup -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/NOICONS',"/DIR=`"$install`"") -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "설치 실패 $($p.ExitCode)" }
    $cli = Join-Path $install 'LFS-cli.exe'
    $gui = Join-Path $install 'LFS.exe'
    if (!(Test-Path -LiteralPath $cli) -or !(Test-Path -LiteralPath $gui)) { throw '실행 파일 누락' }
    & $cli doctor
    Assert-Exit '설치된 CLI 준비 검사'
    $inputFolder = Join-Path $base 'input'
    New-Item -ItemType Directory -Path $inputFolder | Out-Null
    [IO.File]::WriteAllText((Join-Path $inputFolder 'receipt.txt'), '카드 영수증. 가맹점 새봄문구. 결제 금액 35200원. 카드 승인번호 378201, 결제 완료.', [Text.UTF8Encoding]::new($false))
    & $cli queue start --input $inputFolder
    Assert-Exit '설치된 CLI 실제 분류'
    & $cli audit --verify --limit 5
    Assert-Exit '감사 검증'
    $backup = Join-Path $base 'test.lfsbak'
    & $cli backup --output $backup
    Assert-Exit '암호화 백업'
    & $cli restore --backup $backup --target (Join-Path $base 'restored')
    Assert-Exit '백업 복구'
    $p = Start-Process -FilePath $gui -ArgumentList '--smoke-test' -PassThru
    if (!$p.WaitForExit(20000)) { $p.Kill(); $p.WaitForExit(); throw 'GUI 종료 시간 초과' }
    if ($p.ExitCode -ne 0) { throw "GUI 실패 $($p.ExitCode)" }
    $uninstall = Join-Path $install 'unins000.exe'
    $p = Start-Process -FilePath $uninstall -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "제거 실패 $($p.ExitCode)" }
    if (!(Test-Path -LiteralPath (Join-Path $profile 'LFS\data\aisorter.db'))) { throw '제거 후 업무 DB가 유지되지 않았습니다.' }
    if (Test-Path -LiteralPath $gui) { throw '제거 후 실행 파일이 남았습니다.' }
    $passed = $true
    Write-Output '설치, 실제 분류, 감사, 백업·복구, GUI, 제거 및 업무 DB 보존 통과'
} finally {
    $uninstall = Join-Path $install 'unins000.exe'
    if (!$passed -and (Test-Path -LiteralPath $uninstall)) {
        Start-Process -FilePath $uninstall -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -Wait | Out-Null
    }
    $env:LOCALAPPDATA = $oldLocal
    $env:QT_QPA_PLATFORM = $oldQt
    if ($passed) {
        $resolved = [IO.Path]::GetFullPath($base)
        $temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
        if ($resolved.StartsWith($temp, [StringComparison]::OrdinalIgnoreCase) -and (Split-Path -Leaf $resolved) -match '^LFS-verify-[0-9a-f]{32}$') {
            Remove-Item -LiteralPath $resolved -Recurse -Force
        }
    } else { Write-Output "검증 자료 보존: $base" }
}
