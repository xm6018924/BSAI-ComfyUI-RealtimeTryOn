# 为指定算力构建 wearact_daemon 专用 exe
# 用法: powershell -ExecutionPolicy Bypass -File tools\build_engine.ps1 -Arch 89
#   推荐 -Arch 可写 80 / 86 / 89 / 90 / 100 / 120；写 all 则构建通用多架构包
# 依赖: VS2022(x64)+CUDA Toolkit 13.x + locavatar 源码 + cuDNN 9 头/库
param(
    [string]$Arch = 'all',
    [string]$Source = 'D:\WearAct\locavatar',
    [string]$CudaRoot = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.1',
    [string]$CudnnInclude = '',
    [string]$CudnnLibDir = ''
)

$ErrorActionPreference = 'Stop'
$plugin = Split-Path -Parent $PSScriptRoot
$engineDir = Join-Path $plugin 'engine'
$cmake = 'C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
if (-not (Test-Path $cmake)) {
    $cmake = (Get-Command cmake -ErrorAction SilentlyContinue).Source
}
if (-not $cmake) { throw '找不到 cmake，请装 VS2022 的 CMake 组件或独立 cmake' }

if (-not $CudnnInclude) {
    $cand = Get-ChildItem 'C:\BSAI\ComfyUI-BSAI_pro_v44\python\Lib\site-packages\nvidia\cudnn\include','D:\WearAct\.venv\Lib\site-packages\nvidia\cudnn\include' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cand) { $CudnnInclude = $cand.FullName }
}
if (-not $CudnnLibDir) {
    $cand = Get-ChildItem 'D:\WearAct\cudnn_lib','C:\BSAI\_cudnn_lib' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cand) { $CudnnLibDir = $cand.FullName }
}

$archList = if ($Arch -eq 'all') { '80;86;87;89;90;100;120' } else { $Arch }
$buildDir = Join-Path $Source "build-arch-$($Arch -replace '[;]', '_')"
$env:CUDA_PATH = $CudaRoot
$env:CudaToolkitDir = "$CudaRoot\"
$env:PATH = "$CudaRoot\bin;$env:PATH"

$libs = ''
if ($CudnnLibDir) {
    $libs = (Get-ChildItem $CudnnLibDir -Filter '*.lib' | ForEach-Object { $_.FullName }) -join ';'
}

$args = @(
    '-S', (Join-Path $Source 'engines\nvidia\wearact\native'),
    '-B', $buildDir,
    '-G', 'Visual Studio 17 2022', '-A', 'x64',
    "-DCMAKE_CUDA_ARCHITECTURES=$archList",
    "-DCMAKE_CUDA_COMPILER=$CudaRoot\bin\nvcc.exe",
    "-DCUDAToolkit_ROOT=$CudaRoot"
)
if ($CudnnInclude) { $args += "-DLOCAVATAR_CUDNN_INCLUDE=$CudnnInclude" }
if ($libs) { $args += "-DLOCAVATAR_CUDNN_LIBRARIES=$libs" }

Write-Host "配置: arch=$archList  build=$buildDir"
& $cmake @args
if ($LASTEXITCODE -ne 0) { throw 'cmake 配置失败' }

& $cmake --build $buildDir --config Release --target wearact_daemon
if ($LASTEXITCODE -ne 0) { throw '编译失败' }

$exe = Join-Path $buildDir 'bin\Release\wearact_daemon.exe'
if (-not (Test-Path $exe)) { throw "没找到产物 $exe" }

New-Item -ItemType Directory -Force $engineDir | Out-Null
if ($Arch -eq 'all') {
    Copy-Item $exe (Join-Path $engineDir 'wearact_daemon.exe') -Force
    $man = @{ universal = @{ file = 'wearact_daemon.exe'; archs = ($archList -split ';' | ForEach-Object { "sm$_" }); built = (Get-Date -Format 'yyyy-MM-dd') } }
    if (Test-Path (Join-Path $engineDir 'engines.json')) {
        $old = Get-Content (Join-Path $engineDir 'engines.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($old.variants) { $man.variants = $old.variants }
    }
    ($man | ConvertTo-Json -Depth 5) | Set-Content (Join-Path $engineDir 'engines.json') -Encoding UTF8
    Write-Host "已更新通用引擎: $engineDir\wearact_daemon.exe (archs=$archList)" -ForegroundColor Green
} else {
    $dst = Join-Path $engineDir "wearact_daemon_sm$Arch.exe"
    Copy-Item $exe $dst -Force
    Write-Host "已生成专用引擎: $dst" -ForegroundColor Green
}
Write-Host '重启插件/重连工作台即可生效。'
