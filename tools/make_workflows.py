# -*- coding: utf-8 -*-
"""生成 BSAI 实时试穿的示例工作流（ComfyUI UI 格式），保证字段一致。"""
import json, os

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "workflows")
os.makedirs(OUT, exist_ok=True)

NODE = "BSAIRealtimeTryOn"


def wf(name, title, note, widgets):
    if len(widgets) == 6:          # 第 7 个是可选「试穿提示词嵌入」，留空
        widgets = widgets + [""]
    doc = {
        "last_node_id": 2,
        "last_link_id": 0,
        "nodes": [
            {
                "id": 1, "type": "Note", "pos": [40, -300], "size": [430, 230], "flags": {},
                "order": 0, "mode": 0, "inputs": [], "outputs": [], "properties": {},
                "widgets_values": [note], "title": "使用说明", "color": "#432", "bgcolor": "#653",
            },
            {
                "id": 2, "type": NODE, "pos": [60, 30], "size": [420, 230], "flags": {},
                "order": 1, "mode": 0, "inputs": [],
                "outputs": [
                    {"name": "工作台地址", "type": "STRING", "links": [], "slot_index": 0},
                    {"name": "状态", "type": "STRING", "links": [], "slot_index": 1},
                ],
                "properties": {"Node name for S&R": NODE},
                "widgets_values": widgets, "title": title,
            },
        ],
        "links": [], "groups": [], "config": {}, "extra": {"ds": {"scale": 1, "offset": [0, 0]}},
        "version": 0.4,
    }
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    return path


FILES = [
    ("01-摄像头-480p主档.json", "摄像头 · 480×832 主档", """【场景】用摄像头实时换装，画质优先档。
1. 运行本工作流 → 引擎自动拉起（首跑冷加载权重约 6 分钟，之后热启动几秒）。
2. 点节点输出的「工作台地址」或在顶栏点 🪄 实时试穿。
3. 工作台 → 输入源点「摄像头」，用下拉切换相机。
4. 右侧衣橱点一件衣服 → 画面即换装。
5. 看「实时指标」：引擎吞吐 ≈19.6fps、块耗时 ≈410ms 属正常。
延迟约 0.69s，动作稍快会看到轻微追赶，这是 480p 主档的取舍。""",
     ["是", "本机引擎", "127.0.0.1:8899", "480x832 竖版", "", ""]),

    ("02-摄像头-384p高帧率.json", "摄像头 · 384×672 高帧率", """【场景】要更跟手的实时感，牺牲一点分辨率。
1. 运行工作流 → 打开工作台 → 摄像头。
2. 分辨率档选 384×672（本工作流已预置），重连一次让引擎按新尺寸起。
3. 引擎吞吐 ≈32.5fps、端到端延迟 ≈0.43s，摄像头端 30fps 基本跟得上。
适合直播、口播、舞蹈示范这类「动作快于画质」的场景。""",
     ["是", "本机引擎", "127.0.0.1:8899", "384x672 竖版", "", ""]),

    ("03-上传视频-换装对比.json", "上传视频 · 换装对比", """【场景】没有摄像头，或要用固定素材反复对比不同衣服。
1. 运行工作流 → 打开工作台。
2. 输入源里选一个视频文件（mp4/mov 均可），它会循环播放。
3. 边播边在衣橱点不同服装 → 同一段走位、同一束光下比效果。
4. 想留证据就点「开始录制」，产物在 ComfyUI/output/bsai_tryon_*.mp4。
素材建议：人物全身入镜、单人大幅动作、背景干净。""",
     ["是", "本机引擎", "127.0.0.1:8899", "480x832 竖版", "", ""]),

    ("04-衣橱批量-录制出片.json", "衣橱批量 · 录制出片", """【场景】一次准备多套衣服，连续换装并录成片。
1. 运行工作流 → 打开工作台。
2. 衣橱区用文件选择框一次选多张服装图（png/jpg/webp 都行），自动进衣橱。
3. 点「开始录制」→ 逐件点衣服换装 → 再点一次结束。
4. 产物落在 ComfyUI/output/bsai_tryon_<时间戳>.mp4，按 22fps 封装。
录制走服务端 ffmpeg，不占浏览器资源；长时间录制注意磁盘。""",
     ["是", "本机引擎", "127.0.0.1:8899", "480x832 竖版", "", ""]),

    ("05-远程引擎-笔记本连台机.json", "远程引擎 · 笔记本连 4090", """【场景】笔记本 5090 本地只有 9–12fps，接台机 4090 的引擎用。
前置（在台机上做一次）：
1. 台机 engine_config.json 里 bind 改 0.0.0.0，或工作台点「启动引擎（服务端）」。
2. 管理员 PowerShell 放行端口：
   New-NetFirewallRule -DisplayName "BSAI TryOn 8899" -Direction Inbound -Protocol TCP -LocalPort 8899 -Action Allow
3. 本工作流把引擎模式设为「局域网远程引擎」，地址填台机 IP:8899。
4. 「启动引擎」设为「否」——本机不拉引擎，只连远端。
远端引擎要占约 11.7GB 显存，台机在跑渲染时别开。""",
     ["否", "局域网远程引擎", "192.168.1.14:8899", "384x672 竖版", "", ""]),

    ("06-只自检-不启动引擎.json", "只自检 · 不启动引擎", """【场景】先看这台机器能不能跑，别急着吃显存。
1. 运行本工作流（启动引擎=否）→ 看节点输出的「状态」串：
   会带出分辨率、显卡与算力、选中了哪个引擎文件、cuDNN 是否找到。
2. 打开工作台看右栏「硬件」：显卡 / 算力 / 引擎 / cuDNN 四项。
3. 确认没问题，再在工作台点「启动引擎（服务端）」，或改回 01 工作流。
任何一项为空或报错，先跑 tools\\detect_gpu.ps1 体检。""",
     ["否", "本机引擎", "127.0.0.1:8899", "480x832 竖版", "", ""]),

    ("07-老卡补引擎-sm75.json", "老卡补引擎 · 如 20 系 sm_75", """【场景】卡不在通用 exe 的七套架构里（如 Turing 20 系 sm_75）。
七架构覆盖 80/86/87/89/90/100/120，75 需要单独编：
1. powershell -ExecutionPolicy Bypass -File tools\\build_engine.ps1 -Arch 75
2. 产物 wearact_daemon_sm75.exe 放进插件 engine\\ 目录。
3. 本工作流「引擎exe」里填该文件的绝对路径（留空则回落到通用 exe，
   通用 exe 遇到 sm_75 会明确报「未编入」而不是黑屏）。
需要 VS2022 + CUDA 13.x + LocAvatar 源码；插件其它部分不用改。""",
     ["是", "本机引擎", "127.0.0.1:8899", "480x832 竖版",
      r"D:\WearAct\plugin\BSAI-ComfyUI-RealtimeTryOn\engine\wearact_daemon_sm75.exe", ""]),
]

for fname, title, note, widgets in FILES:
    print(wf(fname, title, note, widgets))
