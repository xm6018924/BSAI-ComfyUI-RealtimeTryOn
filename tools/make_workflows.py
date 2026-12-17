# -*- coding: utf-8 -*-
"""生成 BSAI 实时试穿的示例工作流（ComfyUI UI 格式），保证字段一致。"""
import json, os

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "workflows")
os.makedirs(OUT, exist_ok=True)

NODE = "BSAIRealtimeTryOn"


def wf(name, title, note, widgets):
    # 控件顺序：启动引擎/引擎模式/引擎地址/分辨率档/引擎exe/模型目录/试穿提示词嵌入/自动打开工作台
    if len(widgets) == 6:
        widgets = widgets + ["", "是"]
    elif len(widgets) == 7:
        widgets = widgets + ["是"]
    L = 1                          # 状态 -> PreviewAny
    doc = {
        "last_node_id": 3,
        "last_link_id": L,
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
                    {"name": "状态", "type": "STRING", "links": [L], "slot_index": 1},
                ],
                "properties": {"Node name for S&R": NODE},
                "widgets_values": widgets, "title": title,
            },
            {
                "id": 3, "type": "PreviewAny", "pos": [520, 30], "size": [330, 190], "flags": {},
                "order": 2, "mode": 0,
                "inputs": [{"name": "source", "type": "*", "link": L}],
                "outputs": [{"name": "STRING", "type": "STRING", "links": [], "slot_index": 0}],
                "properties": {"Node name for S&R": "PreviewAny"},
                "widgets_values": [], "title": "运行结果 · 状态",
            },
        ],
        "links": [[L, 2, 1, 3, 0, "STRING"]], "groups": [],
        "config": {}, "extra": {"ds": {"scale": 1, "offset": [0, 0]}},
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
   依次是 状态 / 分辨率 / 显卡与算力 / 选中的引擎文件（含来源）。
2. cuDNN 不在这条状态串里，看工作台右栏「硬件」那一行：
   显卡 / 算力 / 引擎 / cuDNN 四项（cuDNN 只在这里显「已找到 / 缺失」）。
3. 确认没问题，再在工作台点「启动引擎（服务端）」，或改回 01 工作流。
任何一项为空或报错，先跑 tools\\detect_gpu.ps1 体检。""",
     ["否", "本机引擎", "127.0.0.1:8899", "480x832 竖版", "", ""]),

    ("07-老卡补引擎-sm75.json", "老卡补引擎 · 如 20 系 sm_75", """【场景】卡不在通用 exe 的七套架构里（如 Turing 20 系 sm_75）。
七架构覆盖 80/86/87/89/90/100/120，75 需要单独编：
1. powershell -ExecutionPolicy Bypass -File tools\\build_engine.ps1 -Arch 75
2. 产物 wearact_daemon_sm75.exe 放进插件 engine\\ 目录。
3. 把那个文件的绝对路径填进本工作流的「引擎exe」。
   本示例默认留空：留空=按算力自动挑，通用 exe 遇到 sm_75 会明确报
   「未编入」而不是黑屏；填了但文件不存在时同样回落到自动挑，不会静默跑错二进制。
需要 VS2022 + CUDA 13.x + LocAvatar 源码；插件其它部分不用改。""",
     ["是", "本机引擎", "127.0.0.1:8899", "480x832 竖版", "", ""]),
]


# ---------------------------------------------------------------- 08 H3 衔接
def wf_handoff(name, title):
    """录制产物 → 参考视频 → H3 二采精修 的衔接模板（多节点，带连线）。"""
    note = """【场景】工作台录完的片子别丢，直接接 H3 二采精修。
1. 工作台点「开始录制」→ 产物落 ComfyUI/output/bsai_tryon_<时间戳>.mp4。
2. 把那个 mp4 拖进下面「Load Video」节点的上传框（它会被拷进 ComfyUI/input/）。
3. 连线已搭好：Load Video 的 IMAGE → 参考视频的 ref_video_0，
   AUDIO → ref_video_audio_0；force_rate 已设 22，与录制帧率一致。
4. 本示例只搭到「参考视频入口」：clip / vae / audio_vae / 提示词 / 资产库
   从你现有的 H3 工作流接过来，再把 clip1_positive + clip1_latent 接到主节点。
5. 二采精修开关在主节点（BSAI H3 Film Factory）的 second_pass_pipeline，
   不在本图里；录制是 22fps 封装，成片帧率由主节点决定。
没有 H3 插件时这张图仍可打开，只是参考视频节点显示为缺失。"""
    L_img, L_aud, L_st = 1, 2, 3
    doc = {
        "last_node_id": 5,
        "last_link_id": L_st,
        "nodes": [
            {"id": 1, "type": "Note", "pos": [40, -340], "size": [470, 250], "flags": {},
             "order": 0, "mode": 0, "inputs": [], "outputs": [], "properties": {},
             "widgets_values": [note], "title": "使用说明", "color": "#432", "bgcolor": "#653"},
            {"id": 2, "type": NODE, "pos": [60, 20], "size": [420, 230], "flags": {},
             "order": 1, "mode": 0, "inputs": [],
             "outputs": [
                 {"name": "工作台地址", "type": "STRING", "links": [], "slot_index": 0},
                 {"name": "状态", "type": "STRING", "links": [L_st], "slot_index": 1},
             ],
             "properties": {"Node name for S&R": NODE},
             "widgets_values": ["否", "本机引擎", "127.0.0.1:8899", "480x832 竖版", "", "", "", "是"],
             "title": title},
            {"id": 3, "type": "VHS_LoadVideo", "pos": [60, 300], "size": [330, 320], "flags": {},
             "order": 2, "mode": 0,
             "inputs": [],
             "outputs": [
                 {"name": "IMAGE", "type": "IMAGE", "links": [L_img], "slot_index": 0},
                 {"name": "frame_count", "type": "INT", "links": [], "slot_index": 1},
                 {"name": "audio", "type": "AUDIO", "links": [L_aud], "slot_index": 2},
                 {"name": "video_info", "type": "VHS_VIDEOINFO", "links": [], "slot_index": 3},
             ],
             "properties": {"Node name for S&R": "VHS_LoadVideo"},
             "widgets_values": ["", 22, 480, 832, 0, 0, 1, "None"],
             "title": "录制产物 → 帧 + 音频"},
            {"id": 4, "type": "A_MiniMaxH3StoryboardRefVideo", "pos": [470, 300], "size": [420, 400],
             "flags": {}, "order": 3, "mode": 0,
             "inputs": [
                 {"name": "clip", "type": "CLIP", "link": None},
                 {"name": "vae", "type": "VAE", "link": None},
                 {"name": "audio_vae", "type": "VAE", "link": None},
                 {"name": "prompt_source", "type": "STRING", "link": None},
                 {"name": "asset_library", "type": "ASSET_LIBRARY", "link": None},
                 {"name": "ref_video_0", "type": "IMAGE", "link": L_img},
                 {"name": "ref_video_1", "type": "IMAGE", "link": None},
                 {"name": "ref_video_2", "type": "IMAGE", "link": None},
                 {"name": "ref_video_audio_0", "type": "AUDIO", "link": L_aud},
                 {"name": "ref_video_audio_1", "type": "AUDIO", "link": None},
                 {"name": "ref_video_audio_2", "type": "AUDIO", "link": None},
                 {"name": "ref_audio_0", "type": "AUDIO", "link": None},
                 {"name": "ref_audio_1", "type": "AUDIO", "link": None},
                 {"name": "ref_audio_2", "type": "AUDIO", "link": None},
                 {"name": "segment_marker", "type": "STRING", "link": None},
             ],
             "outputs": [
                 {"name": "clip1_positive", "type": "CONDITIONING", "links": [], "slot_index": 0},
                 {"name": "clip1_latent", "type": "LATENT", "links": [], "slot_index": 1},
                 {"name": "clip_duration_sec", "type": "FLOAT", "links": [], "slot_index": 2},
                 {"name": "selected_prompt", "type": "STRING", "links": [], "slot_index": 3},
                 {"name": "status", "type": "STRING", "links": [], "slot_index": 4},
             ],
             "properties": {"Node name for S&R": "A_MiniMaxH3StoryboardRefVideo"},
             "widgets_values": [480, 832, 124, "max", 1, 0.0],
             "title": "H3 参考视频入口 · 接二采精修"},
            {"id": 5, "type": "PreviewAny", "pos": [910, 300], "size": [330, 190], "flags": {},
             "order": 4, "mode": 0,
             "inputs": [{"name": "source", "type": "*", "link": L_st}],
             "outputs": [{"name": "STRING", "type": "STRING", "links": [], "slot_index": 0}],
             "properties": {"Node name for S&R": "PreviewAny"},
             "widgets_values": [], "title": "运行结果 · 状态"},
        ],
        "links": [
            [L_img, 3, 0, 4, 5, "IMAGE"],
            [L_aud, 3, 2, 4, 8, "AUDIO"],
            [L_st, 2, 1, 5, 0, "STRING"],
        ],
        "groups": [], "config": {}, "extra": {"ds": {"scale": 1, "offset": [0, 0]}},
        "version": 0.4,
    }
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    return path


for fname, title, note, widgets in FILES:
    print(wf(fname, title, note, widgets))

print(wf_handoff("08-录制接H3二采.json", "录制 · 接 H3 二采精修"))
