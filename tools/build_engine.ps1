# 为指定算力构建 wearact_daemon 引擎
# 用法:
#   powershell -ExecutionPolicy Bypass -File tools\build_engine.ps1 -Arch 86
#       -> engine\wearact_daemon_sm86.exe（专用，插件优先用）
#   powershell -ExecutionPolicy Bypass -File tools\build_engine.ps1 -Arch all
#       -> engine\wearact_daemon.exe（通用多架构）+ 刷新 engines.json
# 依赖: VS2022(x64) + CUDA Toolkit 13.x + LocAvatar 源码 + cuDNN 9 头文件/导入库
param(
    [string]$Arch = 'all',
    [string]$Source = '',
    [string]$CudaRoot = '',
    [string]$CudnnInclude = '',
    [string]$CudnnLibDir = ''
)

$ErrorActionPreference = 'Stop'
$plugin = Split-Path -Parent $PSScriptRoot
$engineDir = Join-Path $plugin 'engine'

# --- 定位 cmake ---------------------------------------------------------
$cmakeCandidates = @(
    (Get-Command cmake -ErrorAction SilentlyContinue).Source,
    'C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe',
    'C:\Program Files\Microsoft Visual Studio\2022\Professional\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe',
    'C:\Program Files\Microsoft Visual Studio\2022\Enterprise\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe',
    'C:\Program Files\Microsoft Visual Studio\2022\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
) | Where-Object { $_ -and (Test-Path $_) }
if (-not $cmakeCandidates) { throw '找不到 cmake：请装 VS2022 的 CMake 组件或独立 cmake' }
$cmake = $cmakeCandidates[0]

# --- 源码目录 -----------------------------------------------------------
if (-not $Source) { $Source = $env:LOCAVATAR_SRC }
if (-not $Source -or -not (Test-Path (Join-Path $Source 'engines\nvidia\wearact\native'))) {
    throw '请用 -Source 指定 LocAvatar 源码目录，或设置环境变量 LOCAVATAR_SRC'
}

# --- CUDA ---------------------------------------------------------------
if (-not $CudaRoot) {
    $CudaRoot = $env:CUDA_PATH
    if (-not $CudaRoot) {
        $CudaRoot = (Get-ChildItem 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA' -Directory -ErrorAction SilentlyContinue |
                     Sort-Object Name -Descending | Select-Object -First 1).FullName
    }
}
if (-not $CudaRoot -or -not (Test-Path (Join-Path $CudaRoot 'bin\nvcc.exe'))) { throw '找不到 CUDA Toolkit（nvcc.exe）' }

# --- cuDNN --------------------------------------------------------------
# 头文件：显式参数 > LOCAVATAR_CUDNN_INCLUDE > 当前 python 的 site-packages
if (-not $CudnnInclude) {
    $incs = @()
    foreach ($py in @('python', 'py')) {
        $p = Get-Command $py -ErrorAction SilentlyContinue
        if (-not $p) { continue }
        try {
            $out = & $p.Source -c "import site,os;p=os.path.join(site.getsitepackages()[0],'nvidia','cudnn','include');print(p if os.path.isdir(p) else '')" 2>$null
            if ($out) { $incs += $out.Trim() }
        } catch { }
    }
    $CudnnInclude = ($incs | Where-Object { $_ -and (Test-Path (Join-Path $_ 'cudnn.h')) } | Select-Object -First 1)
}
if (-not $CudnnInclude -or -not (Test-Path $CudnnInclude)) { throw '找不到 cuDNN 9 头文件目录（含 cudnn.h），请用 -CudnnInclude 指定' }

# 导入库：显式参数 > 头文件同级的 lib/x64，或 -CudnnLibDir 指定
if (-not $CudnnLibDir) {
    foreach ($cand in @((Join-Path $CudnnInclude '..\lib\x64'), (Join-Path $CudnnInclude '..\lib'), (Join-Path $CudnnInclude '..\..\lib'))) {
        if (Test-Path $cand) { if (Get-ChildItem $cand -Filter 'cudnn64_9.lib' -ErrorAction SilentlyContinue) { $CudnnLibDir = $cand; break } }
    }
}
$libs = ''
if ($CudnnLibDir -and (Test-Path $CudnnLibDir)) {
    $libs = (Get-ChildItem $CudnnLibDir -Filter '*.lib' | ForEach-Object { $_.FullName }) -join ';'
}
if (-not $libs) {
    throw '找不到 cuDNN 导入库（cudnn64_9.lib 等）。pip 版 cuDNN 只带 DLL，需先用 dumpbin+lib 生成导入库，或用 -CudnnLibDir 指定'
}

# --- 构建 ---------------------------------------------------------------
$archList = if ($Arch -eq 'all') { '80;86;87;89;90;100;120' } else { $Arch }
$buildDir = Join-Path $Source "build-arch-$($Arch -replace '[;]', '_')"
$env:CUDA_PATH = $CudaRoot
$env:CudaToolkitDir = "$CudaRoot\"
$env:PATH = "$CudaRoot\bin;$env:PATH"

$cmakeArgs = @(
    '-S', (Join-Path $Source 'engines\nvidia\wearact\native'),
    '-B', $buildDir,
    '-G', 'Visual Studio 17 2022', '-A', 'x64',
    "-DCMAKE_CUDA_ARCHITECTURES=$archList",
    "-DCMAKE_CUDA_COMPILER=$CudaRoot\bin\nvcc.exe",
    "-DCUDAToolkit_ROOT=$CudaRoot",
    "-DLOCAVATAR_CUDNN_INCLUDE=$CudnnInclude",
    "-DLOCAVATAR_CUDNN_LIBRARIES=$libs"
)

Write-Host "源码: $Source"
Write-Host "配置: arch=$archList  build=$buildDir"
& $cmake @cmakeArgs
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
    Write-Host "核对架构: cuobjdump --list-elf `"$engineDir\wearact_daemon.exe`""
} else {
    $dst = Join-Path $engineDir "wearact_daemon_sm$Arch.exe"
    Copy-Item $exe $dst -Force
    Write-Host "已生成专用引擎: $dst" -ForegroundColor Green
}
Write-Host '重启 ComfyUI（或重连工作台）即可生效。'
