# Changelog

## v1.0.7 — 2026-12-18

**修「点启动引擎没反应」**
- 根因：`wearact_daemon` 是**单会话**守护进程。工作台页面已经占着 8899 时，`wait_ready` 里那条 TCP 探活会一直卡在 SYN 队列（连接超时），`POST /bsai_tryon/engine/start` 于是干等满 240 秒才返回，页面表现就是按钮点了没反应
- `engine.wait_ready()`：只认守护进程日志里的 `listening`，不再做 TCP 探活
- `server._engine_start()`：`running && ready` 直接回 `已在运行（就绪），无需重复启动`，不再进等待
- 工作台：点「启动引擎（服务端）」先查 `/status`，已在运行就直接日志提示「直接点连接引擎」；按钮请求期间置灰防重复点击；右栏新增「状态」行（未启动 / 运行中·加载中 / 运行中·就绪），并每 4 秒刷新一次，不再常驻 `–`

## v1.0.6 — 2026-12-17

**运行完自动打开工作台**
- `BSAIRealtimeTryOn` 新增第 8 个控件「自动打开工作台」（默认 `是`）：`run()` 返回前用 `webbrowser.open(url, new=2)` 在当前机器默认浏览器打开 `http://<host>:<port>/bsai_tryon`，失败时只打印提示、不抛异常。`否` 只返回地址不弹窗，给无人值守/远程机器用
- 向后兼容：`run()` 的第 8 个参数有默认值，旧的 7 控件调用（脚本直调、老 json）仍然会自动打开
- 8 张示例 json 全部升到 8 控件；`03-上传视频-换装对比.json` 已是「运行 → 浏览器自动进工作台 → 选视频 → 换装」一条龙

**校验**
- 进程内探针：控件顺序 8 项正确、「是」调用一次 `open`、「否」不调用、旧 7 控件调用默认打开
- 真实实例（临时 8188，加载本版 `nodes.py`）：`/object_info` 返回 8 控件、提交 `BSAIRealtimeTryOn → PreviewAny` 得 `status_str=success`、日志无「自动打开工作台失败」，状态串 `未启动 | 480x832 | NVIDIA GeForce RTX 4090 sm_89 | 引擎 - ()`
- README 中英双语参数表由 7 项补成 8 项

## v1.0.5 — 2026-12-17

**修掉「示例图根本不能运行」的硬伤**
- 8 张示例全部挂上内置 `PreviewAny`，接配置节点的「状态」输出。此前只有 Note + 配置节点、没有任何输出节点，ComfyUI 点「运行」直接拒收：`invalid prompt: {'type': 'prompt_no_outputs', 'message': 'Prompt has no outputs'}` —— README 写的「运行本工作流」等于跑不起来
- `tools/check_workflows.py` 增加断言：缺 `PreviewAny` 即 FAIL，防止以后再退回不可运行的状态
- 实测（8181，RTX 4090 sm_89）：按下图提交 `BSAIRealtimeTryOn(启动引擎=否) → PreviewAny(状态)`，队列受理、`status_str=success`，PreviewAny 显示 `未启动 | 480x832 | NVIDIA GeForce RTX 4090 sm_89 | 引擎 - ()`
- README 中英双语把「为什么是空跑图」改写成「为什么必须挂 PreviewAny」，与实现对齐

## v1.0.4 — 2026-12-17

**示例工作流：补第 8 张，修两处空壳**
- 新增 `08-录制接H3二采.json`：录制产物 → `VHS_LoadVideo`（`force_rate=22`，与录制帧率一致）→ `A_MiniMaxH3StoryboardRefVideo`，`IMAGE` 已连 `ref_video_0`、`AUDIO` 已连 `ref_video_audio_0`；`clip / vae / audio_vae / prompt_source / asset_library` 留给用户从现有 H3 图接入，二采精修开关在主节点 `second_pass_pipeline`
- `07`：`引擎exe` 不再预填开发机绝对路径 `D:\WearAct\...\wearact_daemon_sm75.exe`（该文件不存在，在别人机器上只会静默回落到通用 exe），改为默认留空，Note 写清「留空=自动挑、填了但不存在同样回落」
- `06`：Note 与 README 不再声称状态串里带 cuDNN —— 实际状态串只有 `状态 / 分辨率 / 显卡算力 / 引擎文件(来源)`，cuDNN 只在工作台右栏显示

**校验**
- `tools/check_workflows.py`：新增连线自洽性检查（`links` 表 / `outputs[].links` / `inputs[].link` 三处互校），新增「待接线」提示（列出故意留给用户接的 CLIP/VAE/ASSET_LIBRARY），并强制 `07` 的 `引擎exe` 必须为空
- 8 张示例逐节点对真实 `/object_info` 复核（8183，RTX 4090 sm_89）：控件数量、输出槽位、输入槽位全部一致；`BSAIRealtimeTryOn` 在 8183 的 `/prompt` 校验通过（`node_errors` 为空）
- README 中英双语补 `08` 一节，更新 `06`/`07` 说明、`08` 是唯一多节点图的说明、以及校验器的预期输出（8 行 OK）

## v1.0.3 — 2026-12-17

**示例工作流（7 张，一个功能一张）**
- `workflows/` 新增：摄像头 480p 主档、摄像头 384p 高帧率、上传视频换装对比、衣橱批量录制出片、远程引擎（笔记本连台机）、只自检不启动引擎、老卡补引擎（sm_75）
- 每张图 = 一张 Note（操作步骤）+ 一个配置节点；配置节点不进执行图，只写参数并返回工作台地址和状态，调度器不被常驻流卡住
- README 中英双语为每张图写清「实现的功能 / 怎么用 / 走的实现（接口与代码路径）」

**节点行为**
- 「模型目录」留空=沿用本机 `engine_config.json` 的 `models_dir`；「引擎exe」留空=自动按算力挑。同一份工作流可在 4090（`D:\WearAct\models`）与笔记本（`G:\models`）直接跑

**工具**
- `tools/make_workflows.py` 生成示例，`tools/check_workflows.py` 校验：结构、控件数量（与 `/object_info` 对齐）、并真跑一遍节点 `run()`（强制「启动引擎=否」，不占显存）

## v1.0.2 — 2026-12-17

**插件 WS 桥改为流水线（与 daemon 同语义）**
- `server.py`：发送线程 + 独立读线程，发送窗口 `sent - received >= need*2` 丢帧，浏览器路径不再退化成「发一块等一块」
- 读线程 30s 空闲超时视为正常（客户端暂停），只有「有帧在途且 5s 内还在送」才判定引擎卡死并报错
- 引擎换装后按首块 5 帧重置收发计数，避免窗口漂移把发送端永久卡住
- `EngineLink` 稳态读写超时降到 30s，新增 `shutdown()` 打断阻塞 recv，断开/停止时不再挂 4 分钟
- 空衣橱名不再抛空消息错误，改为提示「没有选择服装」
- 新增 `tools/test_ws_bridge.py`：假引擎自检桥接（不占 GPU），45ms/块 → 20.8 fps 交付、0 丢帧；900ms/块 → 8.8 fps 交付、76 丢帧

**验证**
- 4090 上 ComfyUI v36 实机：`/bsai_tryon` 返回 200、studio 页 14,220 B、`/bsai_tryon/status` 正确识别 RTX 4090 sm_89 与 cuDNN 路径

## v1.0.1 — 2026-12-17

**引擎（吞吐关键修复）**
- daemon 由「收满→算→发」严格串行改为**读线程 + 有界队列**（`kQueueCap=32`，溢出丢最旧），计算期间继续收帧；换装请求走独立引用槽
- `accept` 后 `SO_SNDBUF/SO_RCVBUF` 提到 16MB（480×832 单帧 ~1.2MB，小缓冲会让发送方在计算期阻塞）
- 每块打印分段计时 `[chunk NNN] 8f 406ms (19.66 fps) enc=161 dit=201 dec=46`
- 七架构 fatbin 用新源码重编，产物 45,975,552 B，`cuobjdump --list-elf` 复核 sm_80/86/87/89/90/100/120 七套 ELF 与 PTX 齐全

**客户端语义**
- `live_client.py` 改 `select` 非阻塞收包，计算期间继续送帧；门控放宽到 `pending < need*2`，尾块补齐条件改为 `pending % need != 0`

**实测（RTX 4090 24G，七架构通用 exe）**
- 480×832：compute **19.6 fps**、有效 **16.4 fps**、e2e 中位 **688 ms**（p90 847）；enc 161 + dit 201 + dec 46 ms/块
- 384×672：compute **32.5 fps**、有效 **18.9 fps**、e2e 中位 **434 ms**（p90 585）；enc 101 + dit 120 + dec 27 ms/块
- 对照：同机串行版 480p 只有 ~8 fps、e2e 中位 744 ms
- `--cuda-graph` 无收益（480p 块时间 794ms、e2e 1113ms），弃用
- 笔记本 RTX 5090 24G：480×832 9.25 fps、384×672 12.20 fps（150W 功耗墙 + 半 SM）

## v1.0.0 — 2026-12-16

首个公开版本。

**引擎**
- `wearact_daemon.exe` 编入 `sm_80 / 86 / 87 / 89 / 90 / 100 / 120` 七套架构（fatbin 45.97 MB，ELF 与 PTX 均七套齐全），一个二进制覆盖 A100→RTX 50 系
- 保留 PTX，更晚的架构可由驱动 JIT 运行，无需重编译
- Windows 原生移植：safetensors 内存映射、进程调用、cuDNN 导入库生成、flash-attn 数学常量兜底
- 流式守护进程：TCP 长连接、首块 5 帧 / 后续每块 8 帧、换装重置 KV cache

**插件**
- `BSAI/实时试穿 → BSAI 实时试穿工作台` 配置节点（不进图执行，避免调度卡流）
- 工作台：摄像头 / 上传视频双输入，衣橱换装，实时指标，录制到 `ComfyUI/output`
- 路由族 `/bsai_tryon`：静态页、status、engine start/stop、衣橱上传与读取、WebSocket 流式桥
- 丢帧不排队语义

**任意 N 卡适配**
- `nvidia-smi` 自动识别算力并选引擎：显式指定 > 专用 `smXX` exe > 通用多架构（校验 engines.json）> 明确报错
- cuDNN 9 多路径自动搜索，缺失时可自动 pip 安装
- `tools/detect_gpu.ps1` 体检脚本、`tools/build_engine.ps1` 按算力补编译
- 工作台「硬件」区显示显卡 / 算力 / 引擎文件 / cuDNN 路径

**实测（串行版基线，已被 v1.0.1 取代）**
- RTX 5090 Laptop 24G：480×832 9.25 fps、384×672 12.20 fps（受 150W 功耗墙限制）
