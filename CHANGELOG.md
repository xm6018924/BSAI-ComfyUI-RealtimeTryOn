# Changelog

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
- 丢帧不排队语义，端到端延迟稳定在 220–330ms

**任意 N 卡适配**
- `nvidia-smi` 自动识别算力并选引擎：显式指定 > 专用 `smXX` exe > 通用多架构（校验 engines.json）> 明确报错
- cuDNN 9 多路径自动搜索，缺失时可自动 pip 安装
- `tools/detect_gpu.ps1` 体检脚本、`tools/build_engine.ps1` 按算力补编译
- 工作台「硬件」区显示显卡 / 算力 / 引擎文件 / cuDNN 路径

**实测**
- RTX 5090 Laptop 24G：480×832 9.25 fps、384×672 12.20 fps（受 150W 功耗墙限制）
- RTX 4090：同卡参照 480×832 ≈24.5 fps、384×672 ≈40.2 fps，本机复测数据陆续回填
