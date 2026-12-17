import os
import webbrowser

from .engine import manager

try:
    import folder_paths
except Exception:  # pragma: no cover
    folder_paths = None


class BSAIRealtimeTryOn:
    """配置 + 拉起实时试穿引擎的入口节点（本身不参与图像计算）。"""

    CATEGORY = "BSAI/实时试穿"
    FUNCTION = "run"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("工作台地址", "状态")

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "启动引擎": (["是", "否"], {"default": "是"}),
                "引擎模式": (["本机引擎", "局域网远程引擎"], {"default": "本机引擎"}),
                "引擎地址": ("STRING", {"default": "127.0.0.1:8899"}),
                "分辨率档": (["480x832 竖版", "384x672 竖版"], {"default": "480x832 竖版"}),
                "引擎exe": ("STRING", {"default": "",
                                    "tooltip": "留空=按本机显卡算力自动挑（专用 smXX > 通用多架构）"}),
                "模型目录": ("STRING", {"default": "",
                                    "tooltip": "留空=用 engine_config.json 里的 models_dir，换机器不用改工作流"}),
            },
            "optional": {
                "试穿提示词嵌入": ("STRING", {"default": "", "multiline": False,
                                        "tooltip": "留空则用 模型目录/cond.safetensors"}),
                "自动打开工作台": (["是", "否"], {"default": "是",
                                          "tooltip": "运行完自动在默认浏览器打开工作台地址"}),
            },
        }

    def run(self, 启动引擎, 引擎模式, 引擎地址, 分辨率档, 引擎exe, 模型目录,
            试穿提示词嵌入="", 自动打开工作台="是"):
        if 引擎exe.strip():
            manager.cfg["engine_exe"] = 引擎exe.strip()
        if 模型目录.strip():          # 留空=沿用 engine_config.json，工作流可在不同机器间直接搬
            manager.cfg["models_dir"] = 模型目录.strip()
        manager.cfg["mode"] = "local" if 引擎模式 == "本机引擎" else "remote"
        host, _, port = 引擎地址.partition(":")
        manager.cfg["host"] = host or "127.0.0.1"
        manager.cfg["port"] = int(port or 8899)
        w, h = (480, 832) if 分辨率档.startswith("480") else (384, 672)
        manager.cfg["width"], manager.cfg["height"] = w, h
        if 试穿提示词嵌入.strip():
            manager.cfg["cond"] = 试穿提示词嵌入.strip()

        status = "未启动"
        if 启动引擎 == "是":
            ok, msg = manager.start()
            if ok:
                ready = manager.wait_ready(timeout=240)
                status = "就绪" if ready else f"启动中/异常: {manager.last_error or '等待模型加载'}"
            else:
                status = f"启动失败: {msg}"

        base = "http://127.0.0.1:8188"
        try:
            import server as _srv  # ComfyUI 内部模块
            port = getattr(_srv.PromptServer.instance, "port", 8188)
            base = f"http://127.0.0.1:{port}"
        except Exception:
            pass
        gpu = manager.gpu()
        gpu_tag = f"{gpu['name']} {gpu['arch_name']}" if gpu else "GPU未识别"
        eng = manager.status()
        url = f"{base}/bsai_tryon"
        if 自动打开工作台 == "是":
            opened = False
            try:
                opened = webbrowser.open(url, new=2)
            except Exception:      # 无默认浏览器/远程会话里不阻断节点
                opened = False
            if not opened:
                print(f"[BSAI 实时试穿] 自动打开工作台失败，请手动访问 {url}")
        return (url,
                f"{status} | {w}x{h} | {gpu_tag} | 引擎 {eng['engine_file'] or '-'} ({eng['engine_source']})")
