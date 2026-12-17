# -*- coding: utf-8 -*-
"""校验 workflows/ 下每个示例：JSON 结构、控件数量、并真实跑一遍节点逻辑（不启动引擎）。

用法：python tools\check_workflows.py
"""
import glob
import importlib.util
import json
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = "BSAIRealtimeTryOn"

# 让插件能在 ComfyUI 之外 import：桩掉 ComfyUI 的 server 模块
if "server" not in sys.modules:
    stub = types.ModuleType("server")
    stub.PromptServer = None
    sys.modules["server"] = stub

spec = importlib.util.spec_from_file_location(
    "bsai_tryon_check", os.path.join(ROOT, "__init__.py"), submodule_search_locations=[ROOT])
pkg = importlib.util.module_from_spec(spec)
sys.modules["bsai_tryon_check"] = pkg
spec.loader.exec_module(pkg)

from bsai_tryon_check import nodes as N  # noqa: E402

cls = N.BSAIRealtimeTryOn
it = cls.INPUT_TYPES()
nwidget = len(it["required"]) + len(it.get("optional", {}))
ok = True
for path in sorted(glob.glob(os.path.join(ROOT, "workflows", "*.json"))):
    name = os.path.basename(path)
    doc = json.load(open(path, encoding="utf-8"))
    types_ = [n["type"] for n in doc["nodes"]]
    main = [n for n in doc["nodes"] if n["type"] == NODE]
    problems = []
    if types_.count(NODE) != 1:
        problems.append("节点数量应为 1")
    if not any(t == "Note" for t in types_):
        problems.append("缺 Note 说明节点")
    if main:
        w = main[0]["widgets_values"]
        if len(w) != nwidget:
            problems.append(f"控件数 {len(w)} != {nwidget}")
        if w[0] not in ("是", "否"):
            problems.append("启动引擎取值非法")
        if w[1] not in ("本机引擎", "局域网远程引擎"):
            problems.append("引擎模式取值非法")
        if w[3] not in ("480x832 竖版", "384x672 竖版"):
            problems.append("分辨率档取值非法")
    # 真跑一遍节点逻辑；强制「启动引擎=否」，只验配置路径，不吃显存
    try:
        args = list(main[0]["widgets_values"]) if main else []
        if args:
            args[0] = "否"
        r = cls().run(*args)
        status = r[1]
    except Exception as exc:  # noqa: BLE001
        problems.append(f"run() 抛异常 {type(exc).__name__}: {exc}")
        status = ""
    ok = ok and not problems
    print(("OK   " if not problems else "FAIL ") + name + ("  | " + status if status else "")
          + ("  | " + "; ".join(problems) if problems else ""))

print("\nALL OK" if ok else "\nHAS FAILURES")
sys.exit(0 if ok else 1)
