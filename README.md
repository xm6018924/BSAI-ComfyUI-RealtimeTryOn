# BSAI-ComfyUI-RealtimeTryOn

**ComfyUI 里的实时虚拟试衣**：摄像头或本地视频进，穿上指定衣服的实时画面出，录下来可直接进 H3 二采精修。
引擎基于 WearAct-480p（Wan2.2-TI2V-5B 蒸馏）+ LocAvatar 的 C++/CUDA FP8 原生推理，不走 PyTorch，单卡 24G 可跑、显存约 11.7GB。

> English version: [jump to English](#english)

---

## 一个 exe 覆盖七套架构

插件里只带 **一个引擎二进制**，不按显卡分开发包：

```
engine/wearact_daemon.exe   45.97 MB
CUDA fatbin: sm_80 · sm_86 · sm_87 · sm_89 · sm_90 · sm_100 · sm_120
```

编译参数就是一句 `-DCMAKE_CUDA_ARCHITECTURES=80;86;87;89;90;100;120`，产物 45,970,432 字节。
用 `cuobjdump --list-elf` / `--list-ptx` 核对过，**ELF 七套、PTX 七套都齐**：

```
$ cuobjdump --list-elf engine\wearact_daemon.exe
sm_80  sm_86  sm_87  sm_89  sm_90  sm_100  sm_120
```

对应显卡：

| 架构 | 覆盖硬件 |
|---|---|
| sm_80 | A100 / A30 / A10 |
| sm_86 | RTX 30 系 / A40 / A10G |
| sm_87 | Jetson Orin |
| sm_89 | RTX 40 系 / L40S / L4 |
| sm_90 | H100 / H200 |
| sm_100 | B100 / GB200 |
| sm_120 | RTX 50 系 / RTX Pro |

**保留 PTX 的意义**：以后 NVIDIA 再出新架构（比如 sm_103 B300、sm_121），肥二进制里的 PTX 会被驱动 JIT 成对应机器码直接跑，不用等重新编译、也不用等你换包——这是"一个 exe 通吃"能长期成立的关键。

### 自动识别 + 自动补依赖

插件启动引擎时按三步走：

1. **识别**：`nvidia-smi --query-gpu=compute_cap` 取算力，换算成 `sm_XX`，同时记录显卡型号与显存
2. **选 exe**：`engine_config.json` 显式指定 > `engine/wearact_daemon_smXX.exe` 专用版 > `engine/wearact_daemon.exe` 通用版（先校验 `engine/engines.json` 的 archs 是否含本机算力）> 明确报"该算力未编入"并给出构建命令
3. **补 cuDNN**：按 `cudnn_bin` → `engine/cudnn/bin` → 当前 python 的 `site-packages/nvidia/cudnn/bin` → `%CUDA_PATH%\bin` 依次找；仍缺失且 `auto_install_deps=true` 时自动 `pip install nvidia-cudnn-cu13`

所以同一份插件目录拷到任意 N 卡机器，装好 ComfyUI 就能直接开，不需要手工挑二进制。
工作台右上角「硬件」区会实时显示：显卡 / 算力 / 当前用的引擎文件 / cuDNN 路径。

## 安装

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/xm6018924/BSAI-ComfyUI-RealtimeTryOn.git
```

插件自带引擎与 `engines.json`，不需要额外编译。然后准备权重（约 6.2GB，别放系统盘）：

```bash
pip install -U "huggingface_hub[cli]"
export HF_ENDPOINT=https://hf-mirror.com          # Windows: set HF_ENDPOINT=...

hf download locraftapp/wearact-480p-fp8 --local-dir /path/to/models/wearact-480p-fp8
hf download Wan-AI/Wan2.2-TI2V-5B       --local-dir /path/to/models/Wan2.2-TI2V-5B
# cond.safetensors（(512,4096) BF16 提示词嵌入）也放到 models 根目录
```

需要的四个文件：

```
models/
├── wearact-480p-fp8/
│   ├── wearact-480p-fp8-e4m3.safetensors        5.66 GB   DiT FP8 预量化
│   ├── wan22_vae_encoder_bf16.safetensors       299 MB    VAE 编码器
│   └── lightvae_wan22_64ch_decoder.safetensors  280 MB    轻量解码器
└── cond.safetensors                             4.2 MB    提示词嵌入
```

把 `engine_config.example.json` 复制成 `engine_config.json`，改 `models_dir` 指向上面的目录，重启 ComfyUI。

## 使用

两种入口，功能一样：

- **ComfyUI 顶栏「🪄 实时试穿」**（`web/tryon_entry.js` 注入）→ `/bsai_tryon`
- **节点**：`BSAI/实时试穿 → BSAI 实时试穿工作台`，`启动引擎=是` 时顺手把引擎拉起来，输出「工作台地址」与状态串

工作台里：

1. 左栏选输入源：**摄像头**（getUserMedia，可切设备）或 **上传视频**（按帧率匀速喂入并循环）
2. **衣橱**：点图即换装，走控制通道重置引擎状态，不用重连
3. 右栏看实时指标：块耗时、帧率、丢帧数、端到端延迟
4. **录制**：落到 `ComfyUI/output/bsai_tryon_*.mp4`（H.264），可直接拖进 H3 二采

不开 ComfyUI 也能单跑引擎：

```powershell
powershell -ExecutionPolicy Bypass -File launch_engine.ps1
```

## 流式协议

引擎是常驻进程，TCP 长连接，帧与帧之间复用 KV cache，所以才有实时性：

```
握手:  "READY\n" + 4B 小端长度 + JSON{width,height,first,step,frame_bytes}
推帧:  'F' + 4B len + RGB24
换装:  'R' + 4B len + RGB24      # 清 KV cache、重编码参考服装
结束:  'Q'
回包:  'F' + 4B len + RGB24 × n  # 首块 5 帧，之后每块 8 帧
```

**实时语义是"落后就丢帧"**：客户端只在 `pending < need*2` 时推帧，其余帧直接丢弃，绝不排队追赶；尾块不足时用最后一帧补齐。这条规则是实测踩出来的——早期"先发后收"的写法会把 socket 缓冲塞满，延迟一路爬到 20 秒以上，最后引擎报 `send failed`。

**收帧必须和计算重叠（关键）**：daemon 早期是严格串行——收满 8 帧→计算→发送，计算期间不读 socket，客户端又被门控卡住，于是单块时间 = 发送节拍(8×45ms) + 计算(405ms)，480p 只有 8fps 量级。现在 daemon 内置**读线程 + 有界队列**（`kQueueCap=32`，超了丢最旧）、`accept` 后把 `SO_SNDBUF/SO_RCVBUF` 拉到 16MB，客户端改用 `select` 非阻塞收包、计算期间继续送帧，同一套硬件 480p compute 从 ~8fps 提到 **19.6fps**、e2e 中位 688ms。

**同一套语义也落在插件里**：`server.py` 的 WebSocket 桥是"发送线程 + 独立读线程"，发送窗口按 `sent - received >= need*2` 丢帧，浏览器路径不会重新退化成串行。不想开 ComfyUI 也能自检：

```powershell
python tools\test_ws_bridge.py              # 假引擎 45ms/块 → 期望 ~20.8 fps 交付、0 丢帧
$env:FAKE_COMPUTE_MS=900; python tools\test_ws_bridge.py   # 假引擎 ~8.9 fps → 期望交付 ~8.8 fps、大量丢帧
```

这一步不占 GPU，验证的是"桥不会成为瓶颈、落后只丢帧不排队"。

## 命令行参数

```
wearact_daemon.exe --dit <fp8> --vae-enc <enc> --vae-dec <dec> --cond <cond> \
                   --width 480 --height 832 --port 8899 --bind 0.0.0.0
```

`--width` / `--height` 分别是宽和高；竖版 9:16 就用 480×832（不是 832×480）。
`--bind 0.0.0.0` 才能被局域网其它机器当远程引擎用，默认只监听 127.0.0.1。

## 分辨率与实测

| 档位 | 定位 | 实测 |
|---|---|---|
| 480×832 竖版 | 主档，质量优先 | **RTX 4090 台机：compute 19.6 fps / 有效 16.4 fps，e2e 中位 688ms（p90 847ms）**<br>单块 406–415ms = enc 161 + dit 201 + dec 46 ms |
| 384×672 竖版 | 高帧率档 | **RTX 4090 台机：compute 32.5 fps / 有效 18.9 fps，e2e 中位 434ms（p90 585ms）**<br>单块 245–248ms = enc 101 + dit 120 + dec 27 ms |
| 5090 笔记本 24G | 预览 / 远程客户端 | 480×832 9.25 fps、384×672 12.20 fps（150W 功耗墙 + 半 SM，本地跑不到实时，建议 remote 连台机） |

- **compute fps** = 引擎单块计算速度；**有效 fps** = 端到端实际交付帧率（含丢帧后的节拍）；**e2e** = 一帧从送进 socket 到返回的延迟。
- 实测机型：RTX 4090 24G（sm_89），七架构通用 exe，冷启动加载权重约 6.5 分钟、热启动 6 秒。

达标线（本项目自定）：480×832 ≥18fps 或 384×672 ≥28fps，且端到端 <0.8s。4090 两档均过线；笔记本 5090 受 150W 功耗墙限制过不了，适合做预览或走远程连台机。

480×832 当前 19.6fps 距原生 22fps 还差约 11%，唯一已定位的提速点是**把 VAE encode(k+1) 与 DiT(k) 放不同 CUDA stream 重叠**（enc 占单块 40%）。`--cuda-graph` 实测无收益（480p 反而出现 794ms 块、e2e 中位涨到 1113ms），已弃用。

720p 档**没有**：WearAct 官方只开源了 480p 权重，论文里 720p 30fps 是 5 卡成绩。官方 PyTorch 单卡峰值 28.4GB，24G 卡直接 OOM，这也是本项目改用 FP8 原生引擎的原因。

## 示例工作流

`workflows/` 下每个功能一张图，结构都一样：一张 **Note 写清按哪几步操作** + 一个配置节点。拖进 ComfyUI 画布即可用，也可以复制到 `ComfyUI/user/default/workflows/` 让它出现在工作流列表里。

| 文件 | 演示的功能 |
|---|---|
| `01-摄像头-480p主档.json` | 摄像头输入 + 480×832 主档，引擎自动拉起 |
| `02-摄像头-384p高帧率.json` | 同一路摄像头切 384×672，延迟从 0.69s 降到 0.43s |
| `03-上传视频-换装对比.json` | 无摄像头时用视频文件循环播放，边播边换装对比 |
| `04-衣橱批量-录制出片.json` | 一次上传多件衣服、逐件切换、录成 mp4 |
| `05-远程引擎-笔记本连台机.json` | `局域网远程引擎` 模式，笔记本连台机 4090 的引擎 |
| `06-只自检-不启动引擎.json` | 只看显卡/算力/引擎/cuDNN 与工作台地址，不吃显存 |
| `07-老卡补引擎-sm75.json` | 卡不在七架构里（如 20 系 sm_75）时指定专用 exe |

配置节点本身不参与出图，只把参数写进引擎、返回「工作台地址」和「状态」两串文字；真正的画面上工作台看。

工作流里「模型目录」留空 = 用本机 `engine_config.json` 的 `models_dir`，所以同一份 json 在 4090（`D:\WearAct\models`）和笔记本（`G:\models`）上都能直接跑。

```powershell
# 校验所有示例：结构、控件数量、并真跑一遍节点配置逻辑（强制不启动引擎）
python tools\check_workflows.py
# 重新生成示例（改完文案后跑）
python tools\make_workflows.py
```

## 其它 N 卡要补引擎时

```powershell
# 看本机显卡、算力、可用引擎、cuDNN 状态
powershell -ExecutionPolicy Bypass -File tools\detect_gpu.ps1

# 给某个算力单独编一个（产 engine\wearact_daemon_sm86.exe，插件会优先用它）
powershell -ExecutionPolicy Bypass -File tools\build_engine.ps1 -Arch 86

# 重建通用七架构包并刷新 engines.json
powershell -ExecutionPolicy Bypass -File tools\build_engine.ps1 -Arch all
```

编译需要 VS2022(x64) + CUDA Toolkit 13.x + LocAvatar 源码 + cuDNN 9 头文件/导入库；脚本会自动找 cmake、cuDNN include 与 lib 目录，也支持用 `-CudaRoot` / `-CudnnInclude` / `-CudnnLibDir` 显式指定。

## 配置项

`engine_config.json`（模板见 `engine_config.example.json`）：

| 键 | 说明 |
|---|---|
| `mode` | `local` 本机起引擎 / `remote` 连别人 |
| `engine_exe` | 留空 = 按显卡自动挑 |
| `models_dir` | 权重根目录 |
| `width` / `height` | 默认 480 / 832 |
| `host` / `port` / `bind` | 引擎地址，`bind=0.0.0.0` 才对外 |
| `cudnn_bin` | cuDNN 9 DLL 目录，留空自动找 |
| `auto_install_deps` | 缺 cuDNN 时是否自动 pip 装 |

## 远程引擎

一台机器跑引擎，另一台只当显示器：

```json
{ "mode": "remote", "host": "192.168.1.14", "port": 8899 }
```

被连的那台要放行端口（管理员）：

```powershell
New-NetFirewallRule -DisplayName "BSAI TryOn 8899" -Direction Inbound -Protocol TCP -LocalPort 8899 -Action Allow
```

同一个 daemon 可以多客户端轮流连，但同一时刻只服务一路（单会话引擎，换装会重置状态）。

## 设计取舍

- **节点不进图执行**：`BSAIRealtimeTryOn` 只做配置与启动，不参与 ComfyUI 调度，避免排队把实时流卡死
- **不用 PyTorch**：官方实现单卡 28.4GB、7.5–8.4fps；原生 FP8 引擎 11.7GB、显存与速度都留出余量
- **丢帧不排队**：实时场景里"晚到的正确帧"没有价值，宁可掉帧也不让延迟累积
- **一个 exe**：七架构 fatbin + PTX，避免"每个显卡一个安装包"的维护地狱

## 依赖与致谢

- 算法与权重：[TaobaoTmall-AlgorithmProducts/WearAct](https://github.com/TaobaoTmall-AlgorithmProducts/WearAct)（WearAct-480p）
- 原生推理引擎：[locraftapp/locavatar](https://github.com/locraftapp/locavatar)（C++/CUDA FP8）
- 底座模型：[Wan-AI/Wan2.2-TI2V-5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B)

本仓库的 ComfyUI 插件部分（节点、路由、工作台、引擎管理与构建脚本、Windows 移植补丁）由 BSAI 编写。引擎本体与权重的许可遵循各自上游；商用前请自行确认上游条款。

---

<a id="english"></a>

# BSAI-ComfyUI-RealtimeTryOn (English)

Real-time virtual try-on inside ComfyUI. Feed it a **webcam** or a **local video**, get the person wearing the garment you picked, live — and record it straight into `ComfyUI/output` for further refinement in an H3 second pass.

The engine is WearAct-480p (distilled Wan2.2-TI2V-5B) running on LocAvatar's native C++/CUDA FP8 implementation. No PyTorch, ~11.7 GB VRAM, fits a 24 GB card.

## One executable, seven architectures

The plugin ships **a single engine binary** — no per-GPU packages:

```
engine/wearact_daemon.exe   45.97 MB
CUDA fatbin: sm_80 · sm_86 · sm_87 · sm_89 · sm_90 · sm_100 · sm_120
```

Built with `-DCMAKE_CUDA_ARCHITECTURES=80;86;87;89;90;100;120`; the artifact is 45,970,432 bytes. Verified with `cuobjdump --list-elf` and `--list-ptx` — **all seven ELF images and all seven PTX blobs are present**.

| Arch | Hardware |
|---|---|
| sm_80 | A100 / A30 / A10 |
| sm_86 | RTX 30 series / A40 / A10G |
| sm_87 | Jetson Orin |
| sm_89 | RTX 40 series / L40S / L4 |
| sm_90 | H100 / H200 |
| sm_100 | B100 / GB200 |
| sm_120 | RTX 50 series / RTX Pro |

**Why keep PTX:** any future architecture (sm_103 B300, sm_121, …) is JIT-compiled by the driver from the embedded PTX and runs immediately — no rebuild, no new download. That is what makes "one exe for everything" hold up over time.

### Auto GPU detection, auto dependency repair

At engine start the plugin does three things:

1. **Detect** — `nvidia-smi --query-gpu=compute_cap` → `sm_XX`, plus card name and VRAM
2. **Pick the binary** — explicit `engine_exe` → `engine/wearact_daemon_smXX.exe` (arch-specific) → `engine/wearact_daemon.exe` (universal, checked against `engine/engines.json`) → a clear "this arch is not compiled in" error with the build command. It never silently runs the wrong binary.
3. **Fix cuDNN** — search `cudnn_bin` → `engine/cudnn/bin` → current python's `site-packages/nvidia/cudnn/bin` → `%CUDA_PATH%\bin`; if still missing and `auto_install_deps=true`, `pip install nvidia-cudnn-cu13` automatically.

Copy the same folder onto any NVIDIA machine with ComfyUI installed and it just works. The studio UI's **Hardware** panel shows GPU, compute capability, the engine file actually in use, and the cuDNN path.

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/xm6018924/BSAI-ComfyUI-RealtimeTryOn.git
```

The engine and `engines.json` are bundled — no build step needed. Then fetch weights (~6.2 GB):

```bash
pip install -U "huggingface_hub[cli]"
export HF_ENDPOINT=https://hf-mirror.com          # Windows: set HF_ENDPOINT=...

hf download locraftapp/wearact-480p-fp8 --local-dir /path/to/models/wearact-480p-fp8
hf download Wan-AI/Wan2.2-TI2V-5B       --local-dir /path/to/models/Wan2.2-TI2V-5B
# also place cond.safetensors — (512,4096) BF16 prompt embedding — in the models root
```

Copy `engine_config.example.json` to `engine_config.json`, point `models_dir` at that directory, restart ComfyUI.

## Usage

Two entry points, same features:

- **Toolbar button "🪄 实时试穿"** (injected by `web/tryon_entry.js`) → `/bsai_tryon`
- **Node** `BSAI/实时试穿 → BSAI 实时试穿工作台` with `启动引擎=是`, which also starts the engine and returns the studio URL plus a status line

In the studio: pick **webcam** (getUserMedia, switchable device) or **uploaded video** (paced at its own frame rate, loops); click a garment thumbnail to swap clothes without reconnecting; watch per-chunk latency, FPS and dropped frames on the right; hit **Record** to write `ComfyUI/output/bsai_tryon_*.mp4` (H.264).

Run the engine standalone without ComfyUI:

```powershell
powershell -ExecutionPolicy Bypass -File launch_engine.ps1
```

## Streaming protocol

A persistent TCP session keeps the KV cache alive across frames — that is where the real-time behaviour comes from:

```
handshake: "READY\n" + uint32 length + JSON{width,height,first,step,frame_bytes}
push:      'F' + uint32 len + RGB24
garment:   'R' + uint32 len + RGB24      # clears KV cache, re-encodes the reference
quit:      'Q'
reply:     'F' + uint32 len + RGB24 × n  # 5 frames in the first chunk, 8 per chunk after
```

**Live semantics = drop, never catch up.** The client pushes a frame only while `pending < need*2` and discards anything newer; the tail chunk is padded with the last frame. This was learned the hard way: a send-first loop filled the socket buffer, latency climbed past 20 s and the daemon eventually errored with `send failed`.

**Receive must overlap compute (critical).** The daemon used to be strictly serial: collect 8 frames → compute → send, not reading the socket while computing, while the client was gated at 8 frames — so each chunk cost `send pacing (8×45 ms) + compute (405 ms)` and 480p ran at ~8 fps. The daemon now has a **reader thread with a bounded queue** (`kQueueCap=32`, oldest dropped when full) plus 16 MB `SO_SNDBUF/SO_RCVBUF`; the client uses non-blocking `select` and keeps feeding frames during compute. Same hardware: 480p compute went from ~8 fps to **19.6 fps**, e2e median 688 ms.

**The plugin uses the same semantics.** The WebSocket bridge in `server.py` runs a send thread plus an independent reader thread and gates on `sent - received >= need*2`, so the browser path cannot silently degrade back to serial. It can be checked without a GPU or a running ComfyUI:

```powershell
python tools\test_ws_bridge.py                              # fake engine 45 ms/chunk → expect ~20.8 fps delivered, 0 dropped
$env:FAKE_COMPUTE_MS=900; python tools\test_ws_bridge.py     # fake engine ~8.9 fps → expect ~8.8 fps delivered, many dropped
```

That check proves the bridge is not the bottleneck and that falling behind drops frames instead of queueing them.

## CLI

```
wearact_daemon.exe --dit <fp8> --vae-enc <enc> --vae-dec <dec> --cond <cond> \
                   --width 480 --height 832 --port 8899 --bind 0.0.0.0
```

`--width` is width, `--height` is height — portrait 9:16 is 480×832, not 832×480. `--bind 0.0.0.0` is required for LAN/remote use; the default listens on 127.0.0.1 only.

## Resolutions and measurements

| Mode | Role | Measured |
|---|---|---|
| 480×832 portrait | Primary, quality first | **RTX 4090 desktop: compute 19.6 fps / 16.4 fps effective, e2e median 688 ms (p90 847 ms)**; chunk 406–415 ms = enc 161 + dit 201 + dec 46 ms |
| 384×672 portrait | High frame rate | **RTX 4090 desktop: compute 32.5 fps / 18.9 fps effective, e2e median 434 ms (p90 585 ms)**; chunk 245–248 ms = enc 101 + dit 120 + dec 27 ms |
| 5090 Laptop 24 GB | Preview / remote client | 9.25 fps @480×832, 12.20 fps @384×672 (150 W power wall + half the SMs; use it as a `remote` client against a desktop engine) |

`compute fps` = engine-only chunk throughput, `effective fps` = frames actually delivered end to end, `e2e` = per-frame latency from socket write to socket read. Measured with the universal 7-arch exe on RTX 4090 24 GB (sm_89); cold weight load ≈6.5 min first time, ≈6 s warm.

Acceptance bar used by this project: ≥18 fps at 480×832 or ≥28 fps at 384×672, with <0.8 s end-to-end. The 4090 clears both; the laptop 5090 hits its 150 W power limit and is better used as a preview client against a desktop engine over the LAN.

480×832 is at 19.6 fps vs the native 22 fps — about 11% short. The only remaining lever we identified is **overlapping VAE encode(k+1) with DiT(k) on separate CUDA streams** (enc is 40% of a chunk). `--cuda-graph` gave no benefit here (480p degraded to 794 ms chunks and 1113 ms e2e) and was dropped.

There is **no 720p mode**: only the 480p weights are open-sourced; the paper's 35 FPS @720p is a 5-GPU result. The official PyTorch path peaks at 28.4 GB and OOMs on 24 GB cards — hence the FP8 native engine.

## Example workflows

`workflows/` holds one graph per feature. Each is a **Note with the exact steps** plus the config node — drag it onto the canvas, or copy it into `ComfyUI/user/default/workflows/` so it shows up in the workflow list.

| File | Feature it demonstrates |
|---|---|
| `01-摄像头-480p主档.json` | Webcam input at 480×832, engine auto-started |
| `02-摄像头-384p高帧率.json` | Same webcam at 384×672, latency 0.69 s → 0.43 s |
| `03-上传视频-换装对比.json` | No webcam: loop a video file and switch garments against identical motion |
| `04-衣橱批量-录制出片.json` | Upload several garments, cycle them, record to mp4 |
| `05-远程引擎-笔记本连台机.json` | `remote` mode: laptop drives a desktop 4090 engine over LAN |
| `06-只自检-不启动引擎.json` | Inspect GPU / arch / engine / cuDNN and the studio URL without allocating VRAM |
| `07-老卡补引擎-sm75.json` | Point at a purpose-built exe for an arch outside the seven (e.g. Turing sm_75) |

The config node never renders anything — it writes the settings into the engine and returns two strings: the studio URL and a status line. Images appear in the studio page.

Leaving `模型目录` empty makes the workflow use the local `engine_config.json` `models_dir`, so one json runs unchanged on a 4090 (`D:\WearAct\models`) and a laptop (`G:\models`).

```powershell
python tools\check_workflows.py    # structure, widget count, and a real run() of the config node (engine forced off)
python tools\make_workflows.py     # regenerate the examples after editing the copy
```

## Adding support for another GPU

```powershell
powershell -ExecutionPolicy Bypass -File tools\detect_gpu.ps1
powershell -ExecutionPolicy Bypass -File tools\build_engine.ps1 -Arch 86     # arch-specific exe
powershell -ExecutionPolicy Bypass -File tools\build_engine.ps1 -Arch all    # rebuild the universal 7-arch package
```

Building needs VS2022 (x64), CUDA Toolkit 13.x, the LocAvatar sources and cuDNN 9 headers/import libs. The script locates cmake and cuDNN automatically, and accepts `-CudaRoot`, `-CudnnInclude`, `-CudnnLibDir`.

## Configuration

| Key | Meaning |
|---|---|
| `mode` | `local` (spawn engine here) or `remote` |
| `engine_exe` | empty = auto-select by GPU |
| `models_dir` | weights root |
| `width` / `height` | defaults 480 / 832 |
| `host` / `port` / `bind` | engine endpoint; `bind=0.0.0.0` exposes it |
| `cudnn_bin` | cuDNN 9 DLL dir, empty = auto |
| `auto_install_deps` | auto-pip cuDNN when missing |

Remote mode: run the engine on one machine, point others at it with `{"mode":"remote","host":"192.168.1.14","port":8899}`. Allow the port on the host (admin):

```powershell
New-NetFirewallRule -DisplayName "BSAI TryOn 8899" -Direction Inbound -Protocol TCP -LocalPort 8899 -Action Allow
```

One daemon serves one session at a time; a garment swap resets its state.

## Design notes

- **The node never enters the graph** — it only configures and starts the engine, so ComfyUI's scheduler can't stall the live stream
- **No PyTorch** — 28.4 GB peak and 7.5–8.4 fps versus 11.7 GB and real-time headroom with the native FP8 engine
- **Drop frames, don't queue** — a late-correct frame is worthless in a live preview; never let latency accumulate
- **One executable** — 7-arch fatbin plus PTX, instead of one installer per GPU generation

## Credits

- Algorithm and weights: [TaobaoTmall-AlgorithmProducts/WearAct](https://github.com/TaobaoTmall-AlgorithmProducts/WearAct)
- Native inference engine: [locraftapp/locavatar](https://github.com/locraftapp/locavatar)
- Base model: [Wan-AI/Wan2.2-TI2V-5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B)

The ComfyUI side (nodes, routes, studio UI, engine management, build scripts, Windows port patches) is written by BSAI. Engine and weights remain under their upstream licenses — check them before commercial use.
