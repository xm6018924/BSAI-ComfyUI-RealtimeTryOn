# Changelog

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
