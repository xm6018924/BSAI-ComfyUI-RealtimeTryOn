"""BSAI 实时虚拟试穿（WearAct-480p 原生引擎）

ComfyUI 侧只做三件事：
  1. 管理 wearact_daemon 引擎进程（本地/远程两种模式）
  2. 提供「实时试穿工作台」网页（摄像头 / 上传视频两条输入）
  3. 录制结果直接落到 ComfyUI/output，供 H3 二采精修继续用

节点自身不进图执行，避免被 ComfyUI 调度卡住丢帧。
"""

import os
import folder_paths

from .server import register_routes
from .nodes import BSAIRealtimeTryOn

NODE_CLASS_MAPPINGS = {"BSAIRealtimeTryOn": BSAIRealtimeTryOn}
NODE_DISPLAY_NAME_MAPPINGS = {"BSAIRealtimeTryOn": "BSAI 实时试穿工作台"}

WEB_DIRECTORY = "./web"

ENGINE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine")
GARMENT_DIR = os.path.join(folder_paths.get_user_directory(), "bsai_tryon", "garments")
os.makedirs(ENGINE_DIR, exist_ok=True)
os.makedirs(GARMENT_DIR, exist_ok=True)

register_routes()

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
