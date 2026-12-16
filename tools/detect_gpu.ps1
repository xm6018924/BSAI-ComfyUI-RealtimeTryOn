# 识别本机显卡 → 打印算力、可用引擎、是否缺 cuDNN
# 用法: powershell -ExecutionPolicy Bypass -File tools\detect_gpu.ps1
$ErrorActionPreference = 'Continue'
$plugin = Split-Path -Parent $PSScriptRoot
$engineDir = Join-Path $plugin 'engine'

$rows = & nvidia-smi --query-gpu=index,name,compute_cap,memory.total,driver_version --format=csv,noheader,nounits 2>$null
if (-not $rows) { Write-Host '未检测到 NVIDIA 显卡或 nvidia-smi 不可用' -ForegroundColor Yellow; exit 1 }

$manifest = @{}
$mp = Join-Path $engineDir 'engines.json'
if (Test-Path $mp) { $manifest = Get-Content $mp -Raw -Encoding UTF8 | ConvertFrom-Json }
$uniArchs = @()
if ($manifest.universal -and $manifest.universal.archs) { $uniArchs = $manifest.universal.archs }

foreach ($line in $rows) {
    $p = $line -split ',\s*'
    $idx, $name, $cap, $mem, $drv = $p[0], $p[1], $p[2], $p[3], $p[4]
    $arch = [int][math]::Round([double]$cap * 10)
    $sm = "sm_$arch"
    Write-Host ("GPU {0}: {1}  算力 {2} ({3})  显存 {4} MB  驱动 {5}" -f $idx, $name, $cap, $sm, $mem, $drv)

    $exact = Join-Path $engineDir "wearact_daemon_$sm.exe"
    if (Test-Path $exact) { Write-Host "  引擎: 专用 $sm  可用" -ForegroundColor Green }
    elseif ($uniArchs -contains $sm) { Write-Host "  引擎: 通用 exe 已含 $sm  可用" -ForegroundColor Green }
    elseif (Test-Path (Join-Path $engineDir 'wearact_daemon.exe')) {
        Write-Host "  引擎: 通用 exe 未含 $sm —— 需构建: tools\build_engine.ps1 -Arch $arch" -ForegroundColor Yellow
    } else {
        Write-Host "  引擎: 缺失，需构建: tools\build_engine.ps1 -Arch $arch" -ForegroundColor Red
    }
}

$cudnn = @(
    (Join-Path $engineDir 'cudnn\bin'),
    (Join-Path $env:CUDA_PATH 'bin')
) | Where-Object { $_ -and (Test-Path (Join-Path $_ 'cudnn64_9.dll')) }
if ($cudnn) { Write-Host "cuDNN: $($cudnn[0])" -ForegroundColor Green }
else { Write-Host 'cuDNN 9: 未找到（插件启动引擎时会尝试自动 pip 安装 nvidia-cudnn-cu13）' -ForegroundColor Yellow }
