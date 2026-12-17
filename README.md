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

`workflows/` 下每个功能一张图，结构统一：一张 **Note 写操作步骤** + 一个配置节点。拖进 ComfyUI 画布就能用；想让它出现在左侧工作流列表，把 json 复制到 `ComfyUI/user/default/workflows/`。

唯一例外是 `08`：它是「录制产物 → H3 参考视频」的衔接模板，图上真有三个节点和两条连线（配置节点 + Load Video + H3 参考视频入口），其余 7 张都是 Note + 配置节点的空跑图。

**为什么每张图都挂一个 `PreviewAny`**：这个插件的产出不是图片，而是一条实时视频流——真正的画面在 `/bsai_tryon` 工作台里。配置节点只写参数并返回「工作台地址」和「状态」两串文字，所以必须挂一个输出节点（这里用内置的 `PreviewAny` 接「状态」），否则 ComfyUI 会直接拒收：`invalid prompt: prompt_no_outputs`。挂上之后就能正常点「运行」，跑完在 PreviewAny 里看到那串状态（例如 `就绪 | 480x832 | RTX 4090 sm_89 | 引擎 wearact_daemon.exe (通用 multi-arch)`），调度器也不会被常驻视频流卡住。

### 公共参数（配置节点上的 8 个控件）

| 控件 | 说明 |
|---|---|
| 启动引擎 | `是` 运行时就拉起引擎并等到 ready；`否` 只写配置，稍后在工作台点「启动引擎（服务端）」 |
| 引擎模式 | `本机引擎` 在本机拉进程；`局域网远程引擎` 只连远端，不在本机吃显存 |
| 引擎地址 | `host:port`，默认 `127.0.0.1:8899` |
| 分辨率档 | `480x832 竖版`（质量优先）/ `384x672 竖版`（高帧率） |
| 引擎exe | 留空=按显卡算力自动挑（专用 smXX > 通用七架构）；也可填专用 exe 的绝对路径 |
| 模型目录 | 留空=用本机 `engine_config.json` 的 `models_dir`，所以同一份 json 换机器不用改 |
| 试穿提示词嵌入 | 留空=用 `模型目录/cond.safetensors`；也可填自己的嵌入文件 |
| 自动打开工作台 | `是`（默认）运行完自动在默认浏览器打开 `http://<host>:<port>/bsai_tryon`；`否` 只返回地址不弹窗，适合无人值守/远程机器 |

### 01 摄像头 · 480×832 主档 — `01-摄像头-480p主档.json`

- **实现的功能**：摄像头实时换装，质量优先档，稳态引擎吞吐 19.6fps、端到端约 0.69s。
- **怎么用**：运行 → 首跑冷加载权重约 6 分钟（之后热启动约 6 秒）→ 打开节点输出的「工作台地址」或在顶栏点 🪄 实时试穿 → 「摄像头」→ 下拉切相机 → 衣橱点一件衣服。
- **走的实现**：浏览器 `getUserMedia` 抓帧 → JPEG 走 `WS /bsai_tryon/ws?w=480&h=832` → 服务端发送线程 + 读线程转给引擎；衣橱图走 `GET /bsai_tryon/garment/{name}`。

### 02 摄像头 · 384×672 高帧率 — `02-摄像头-384p高帧率.json`

- **实现的功能**：同一路相机切到 384×672，引擎吞吐 32.5fps、端到端约 0.43s，摄像头 30fps 基本跟手。
- **怎么用**：运行 → 工作台 → 摄像头。换尺寸要重新点一次「连接引擎」，让引擎按 384×672 重启（WS 的 `w/h` 必须与引擎一致）。
- **走的实现**：与 01 同一条链路，只是 WS 查询参数与引擎 `--width/--height` 都变 384×672。

### 03 上传视频 · 换装对比 — `03-上传视频-换装对比.json`

- **实现的功能**：没有摄像头、或要用固定素材反复比对不同服装时，用视频文件当输入源并循环播放。
- **怎么用**：运行 → 工作台「输入源」里选一个 mp4/mov → 播放中在衣橱点不同衣服，同一走位同一束光下比效果。
- **走的实现**：`<input type="file" accept="video/*">` + 隐藏的 `<video loop>` 解码取帧，之后与摄像头完全同一条 WS 链路；素材建议单人全身、动作幅度大、背景干净。

### 04 衣橱批量 · 录制出片 — `04-衣橱批量-录制出片.json`

- **实现的功能**：一次上传多件衣服，边换装边录成 mp4，产物落 `ComfyUI/output/bsai_tryon_<时间戳>.mp4`。
- **怎么用**：运行 → 衣橱区一次选多张图（png/jpg/webp）→「开始录制」→ 逐件点衣服 → 再点一次结束。
- **走的实现**：上传走 `POST /bsai_tryon/garment`（multipart，落 `ComfyUI/user/bsai_tryon/garments`）；点缩略图发 `{"type":"garment","name":…}`，服务端发 `R` 帧让引擎清 KV cache 重编码参考图；录制发 `{"type":"record","on":true}`，服务端起 ffmpeg rawvideo 管道按 22fps 封装。

### 05 远程引擎 · 笔记本连台机 — `05-远程引擎-笔记本连台机.json`

- **实现的功能**：笔记本本地只有 9–12fps，把计算放到台机 4090，笔记本只当显示端。
- **怎么用**：台机先把 `engine_config.json` 的 `bind` 改 `0.0.0.0` 并放行 8899 端口，然后本工作流设 `局域网远程引擎`、地址填台机 IP:8899、`启动引擎=否`。
- **走的实现**：`mode=remote` 时 `manager.start()` 只做一次 TCP 探活，不在本机拉进程；帧流仍是本机 ComfyUI 的 WS，只是后端 `EngineLink` 指向远端 8899。远端引擎占约 11.7GB 显存，台机在跑渲染时不要开。

### 06 只自检 · 不启动引擎 — `06-只自检-不启动引擎.json`

- **实现的功能**：先确认这台机器能不能跑，不看画面、不吃显存。
- **怎么用**：运行（`启动引擎=否`）→ 看「状态」串里的分辨率、显卡与算力、选中的引擎文件与来源（cuDNN 不在这条串里）；再打开工作台看右栏「硬件」四项：显卡 / 算力 / 引擎 / cuDNN。
- **走的实现**：只读 `GET /bsai_tryon/status`；`nvidia-smi --query-gpu=compute_cap` 识别算力，`resolve_engine()` 按「config 指定 > 专用 smXX > 通用多架构 > 明确报错」四级挑 exe，`find_cudnn()` 多路径找 cuDNN 9。确认没问题再在工作台点「启动引擎（服务端）」（`POST /bsai_tryon/engine/start`）。

### 07 老卡补引擎 · 如 20 系 sm_75 — `07-老卡补引擎-sm75.json`

- **实现的功能**：卡不在通用 exe 的七套架构（80/86/87/89/90/100/120）里时，用专用 exe 顶上；没专用 exe 时插件会明确报「未编入」而不是黑屏。
- **怎么用**：先 `tools\build_engine.ps1 -Arch 75` 编出 `wearact_daemon_sm75.exe` 放进 `engine\`，再在本工作流「引擎exe」里填它的绝对路径；不填（默认）就走自动挑，通用包遇到 sm_75 会明确报「未编入」。
- **走的实现**：`resolve_engine()` 的优先级顺序，加上 `engine/engines.json` 里通用包声明的架构清单校验；通用包保留 PTX，更晚的架构还能 JIT 兜底。

### 08 录制 · 接 H3 二采精修 — `08-录制接H3二采.json`

- **实现的功能**：把工作台录出来的 `output/bsai_tryon_<时间戳>.mp4` 变成 H3 能吃的参考视频（帧 + 音轨），直接进官方 `<Video 1>` 槽位，接着走主节点的二采精修。
- **怎么用**：录制产物拖进 `Load Video` 节点的上传框（会拷进 `ComfyUI/input/`）→ 图上已把 `IMAGE` 接到 `ref_video_0`、`AUDIO` 接到 `ref_video_audio_0`，`force_rate` 预置 22 与录制帧率一致 → 把 `clip` / `vae` / `audio_vae` / `prompt_source` / `asset_library` 从你现有 H3 工作流接过来 → `clip1_positive` + `clip1_latent` 接主节点。
- **走的实现**：`VHS_LoadVideo` 解码出 `IMAGE/AUDIO`，送 `A_MiniMaxH3StoryboardRefVideo`（H3 参考视频打包节点，`MAX_REF_VIDEOS=3`）；二采精修开关在主节点的 `second_pass_pipeline`，不在本图。缺 H3 插件时这张图仍能打开，只是参考视频节点显示为缺失。

```powershell
# 校验所有示例：结构、控件数量、连线自洽性，并真跑一遍节点配置逻辑（强制不启动引擎）
python tools\check_workflows.py
# 重新生成示例（改完文案后跑）
python tools\make_workflows.py
```

`check_workflows.py` 的期望输出是 8 行 `OK … | 未启动 | <分辨率> | <显卡> <算力> | 引擎 - ()`，最后一行 `ALL OK`；`08` 后面会多一段「待接线: …」，列出它故意留给用户接的 H3 输入。它把「启动引擎」强制改成「否」，所以不会偷偷占显存；连线检查覆盖 `links` 表、`outputs[].links`、`inputs[].link` 三处是否对得上。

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

`workflows/` holds one graph per feature. Each is a **Note with the exact steps** plus the config node — drag it onto the canvas, or copy the json into `ComfyUI/user/default/workflows/` so it shows up in the workflow list.

The one exception is `08`: a hand-off template (config node + Load Video + the H3 reference-video entry, with two real links). The other seven are Note-plus-config-node graphs.

**Why every graph carries a `PreviewAny`:** this plugin does not produce images, it produces a live video stream — the picture lives in the `/bsai_tryon` studio page. The config node only writes settings and returns two strings (studio URL, status), so the graph needs a real output node (the built-in `PreviewAny` wired to 状态) or ComfyUI refuses to queue it with `invalid prompt: prompt_no_outputs`. With it, 运行 works and the status string shows up in PreviewAny (e.g. `就绪 | 480x832 | RTX 4090 sm_89 | 引擎 wearact_daemon.exe (通用 multi-arch)`), while the scheduler is never blocked by a long-lived stream.

### The eight widgets

| Widget | Meaning |
|---|---|
| Start engine | `是` spawns the engine and waits until ready; `否` only writes the config, start it later from the studio |
| Engine mode | `本机引擎` spawns locally; `局域网远程引擎` connects to a remote engine and allocates nothing locally |
| Engine address | `host:port`, default `127.0.0.1:8899` |
| Resolution | `480x832 竖版` (quality) / `384x672 竖版` (frame rate) |
| Engine exe | empty = auto-select by compute capability (dedicated smXX > universal 7-arch); or an absolute path |
| Models dir | empty = use `models_dir` from this machine's `engine_config.json`, so one json runs on any box |
| Prompt embedding | empty = `models_dir/cond.safetensors`; or point at your own `.safetensors` |
| Auto-open studio | `是` (default) opens `http://<host>:<port>/bsai_tryon` in the default browser right after the node runs; `否` only returns the URL, for headless or remote boxes |

### 01 Webcam, 480×832 primary — `01-摄像头-480p主档.json`

- **What it does:** real-time try-on from a webcam at the quality-first tier, 19.6 fps engine throughput, ~0.69 s end to end.
- **How to use it:** run → first cold start loads weights in ~6 min (~6 s warm) → open the returned studio URL or click 🪄 in the top bar → `摄像头` → pick the camera in the dropdown → click a garment.
- **How it is wired:** browser `getUserMedia` → JPEG over `WS /bsai_tryon/ws?w=480&h=832` → server send thread + reader thread → engine; garment thumbnails come from `GET /bsai_tryon/garment/{name}`.

### 02 Webcam, 384×672 high frame rate — `02-摄像头-384p高帧率.json`

- **What it does:** same camera at 384×672, 32.5 fps engine throughput, ~0.43 s end to end — roughly 1:1 with a 30 fps camera.
- **How to use it:** run → studio → camera. After changing size, click "connect engine" once so the engine restarts at 384×672 (the WS `w/h` must match the engine).
- **How it is wired:** same path as 01; only the WS query and the engine `--width/--height` change.

### 03 Uploaded video, garment comparison — `03-上传视频-换装对比.json`

- **What it does:** no webcam, or you want to compare garments against identical motion and light — use a video file as the source, looped.
- **How to use it:** run → studio → pick an mp4/mov under the input source → switch garments while it plays.
- **How it is wired:** `<input type="file" accept="video/*">` plus a hidden `<video loop>` that is sampled for frames, then the exact same WS path. Best source: one person, full body, large motion, clean background.

### 04 Wardrobe batch, record to file — `04-衣橱批量-录制出片.json`

- **What it does:** upload several garments at once, cycle them, record the result to `ComfyUI/output/bsai_tryon_<timestamp>.mp4`.
- **How to use it:** run → select multiple images in the wardrobe area (png/jpg/webp) → "start recording" → click garments → click again to stop.
- **How it is wired:** uploads go to `POST /bsai_tryon/garment` (multipart, stored under `ComfyUI/user/bsai_tryon/garments`); clicking a thumbnail sends `{"type":"garment","name":…}`, the server writes an `R` frame so the engine clears its KV cache and re-encodes the reference; recording sends `{"type":"record","on":true}` and the server pipes raw RGB into ffmpeg at 22 fps.

### 05 Remote engine, laptop driving a desktop — `05-远程引擎-笔记本连台机.json`

- **What it does:** a laptop 5090 only reaches 9–12 fps locally; move the compute to a desktop 4090 and use the laptop as a display.
- **How to use it:** on the desktop set `bind` to `0.0.0.0` and open port 8899, then set this workflow to `局域网远程引擎`, address `desktop-ip:8899`, `启动引擎=否`.
- **How it is wired:** with `mode=remote`, `manager.start()` only probes the TCP port and never spawns a local process; the browser still talks to the local ComfyUI WS, only the backend `EngineLink` points at the remote 8899. The remote engine holds ~11.7 GB, so do not start it while that box is rendering.

### 06 Self-check only, no engine — `06-只自检-不启动引擎.json`

- **What it does:** confirm the machine can run it at all, without touching VRAM or opening a stream.
- **How to use it:** run with `启动引擎=否` → read the status string (resolution, GPU and compute capability, which engine file and where it came from — cuDNN is not in that string) → open the studio and check the four hardware rows: GPU / arch / engine / cuDNN.
- **How it is wired:** `GET /bsai_tryon/status` only; compute capability comes from `nvidia-smi --query-gpu=compute_cap`, `resolve_engine()` picks the exe in four steps (config override > dedicated smXX > universal multi-arch > explicit error), `find_cudnn()` scans several candidates for cuDNN 9. Start the engine later with `POST /bsai_tryon/engine/start`.

### 07 Legacy GPU, e.g. Turing sm_75 — `07-老卡补引擎-sm75.json`

- **What it does:** a card outside the universal seven (80/86/87/89/90/100/120) needs its own exe; the plugin then uses it instead of failing, and without it you get a clear "not compiled in" error rather than a black screen.
- **How to use it:** run `tools\build_engine.ps1 -Arch 75`, drop `wearact_daemon_sm75.exe` into `engine\`, then put its absolute path into the `引擎exe` widget of this workflow. The example ships with that widget empty on purpose: empty means auto-pick, and the universal binary reports a clear "not compiled in" error for sm_75.
- **How it is wired:** the `resolve_engine()` priority list plus the arch manifest in `engine/engines.json`; the universal binary keeps PTX so newer arches can still JIT.

### 08 Recording → H3 second-pass refine — `08-录制接H3二采.json`

- **What it does:** turns a studio recording (`output/bsai_tryon_<timestamp>.mp4`) into what H3 consumes as a reference video — frames plus audio track — wired into the official `<Video 1>` slot, so the main node's second pass can refine it.
- **How to use it:** drop the mp4 into the Load Video upload widget (it is copied into `ComfyUI/input/`) → `IMAGE` is already linked to `ref_video_0` and `AUDIO` to `ref_video_audio_0`, with `force_rate` preset to 22 to match the recorder → bring `clip` / `vae` / `audio_vae` / `prompt_source` / `asset_library` over from your existing H3 graph → feed `clip1_positive` + `clip1_latent` into the main node.
- **How it is wired:** `VHS_LoadVideo` decodes `IMAGE/AUDIO`, handed to `A_MiniMaxH3StoryboardRefVideo` (the H3 reference packer, `MAX_REF_VIDEOS=3`); the second-pass switch lives on the main node's `second_pass_pipeline`, not in this graph. Without the H3 plugin the graph still opens, with the reference node shown as missing.

```powershell
python tools\check_workflows.py    # structure, widget count, link integrity, and a real run() of the config node (engine forced off)
python tools\make_workflows.py     # regenerate the examples after editing the copy
```

Expected output is eight `OK … | 未启动 | <res> | <gpu> <arch> | 引擎 - ()` lines and a final `ALL OK`; `08` adds a `待接线: …` tail listing the H3 inputs it deliberately leaves for you. The checker forces the start-engine widget to `否`, so it never quietly allocates VRAM, and its link check cross-validates the `links` table against `outputs[].links` and `inputs[].link`.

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
