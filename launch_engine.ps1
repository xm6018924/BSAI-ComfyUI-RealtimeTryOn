# 单独拉起实时试穿引擎（不依赖 ComfyUI 是否开机）
# 用法:  powershell -ExecutionPolicy Bypass -File .\launch_engine.ps1
# 参数全部取自同目录 engine_config.json；改分辨率/端口只改那个 json。
param([string]$Config = (Join-Path $PSScriptRoot 'engine_config.json'))

$ErrorActionPreference = 'Stop'
$cfg = Get-Content $Config -Raw -Encoding UTF8 | ConvertFrom-Json

$exe = if ($cfg.engine_exe) { $cfg.engine_exe } else { Join-Path $PSScriptRoot 'engine\wearact_daemon.exe' }
if (-not (Test-Path $exe)) { throw "找不到引擎: $exe" }

$m = $cfg.models_dir
$args = @(
    '--dit',     (Join-Path $m 'wearact-480p-fp8\wearact-480p-fp8-e4m3.safetensors'),
    '--vae-enc', (Join-Path $m 'wearact-480p-fp8\wan22_vae_encoder_bf16.safetensors'),
    '--vae-dec', (Join-Path $m 'wearact-480p-fp8\lightvae_wan22_64ch_decoder.safetensors'),
    '--cond',    (Join-Path $m 'cond.safetensors'),
    '--width',   "$($cfg.width)",
    '--height',  "$($cfg.height)",
    '--port',    "$($cfg.port)",
    '--bind',    "$($cfg.bind)"
)

Write-Host "引擎: $exe"
Write-Host "权重: $m"
Write-Host ("监听: {0}:{1}  {2}x{3}" -f $cfg.bind, $cfg.port, $cfg.width, $cfg.height)
Write-Host "首次加载约 20–60 秒，看到 [DAEMON] listening 即为就绪。Ctrl+C 结束。"

# cuDNN DLL 路径（pip 装的 nvidia-cudnn-cu13）
$cudnn = Join-Path $PSScriptRoot 'engine\cudnn\bin'
if (Test-Path $cudnn) { $env:PATH = "$cudnn;$env:PATH" }

& $exe @args
