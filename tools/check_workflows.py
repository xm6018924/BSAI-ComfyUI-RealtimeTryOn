# -*- coding: utf-8 -*-
r"""校验 workflows/ 下每个示例：JSON 结构、控件数量、并真实跑一遍节点逻辑（不启动引擎）。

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


def check_links(doc):
    """连线自洽性：links 表、节点 outputs[].links、inputs[].link 三处必须对得上。"""
    problems, notes = [], []
    byid = {n["id"]: n for n in doc["nodes"]}
    if len(byid) != len(doc["nodes"]):
        problems.append("节点 id 有重复")
    links = {}
    for entry in doc.get("links") or []:
        if len(entry) != 6:
            problems.append(f"links 条目长度不是 6: {entry}")
            continue
        links[entry[0]] = entry
    for lid, (_lid, src, sslot, dst, dslot, _typ) in links.items():
        if src not in byid or dst not in byid:
            problems.append(f"link {lid} 指向不存在的节点 {src}->{dst}")
            continue
        souts = byid[src].get("outputs") or []
        dins = byid[dst].get("inputs") or []
        if sslot >= len(souts):
            problems.append(f"link {lid} 的源槽位 {sslot} 越界（节点 {src}）")
        elif lid not in (souts[sslot].get("links") or []):
            problems.append(f"link {lid} 没登记在节点 {src}.outputs[{sslot}].links")
        if dslot >= len(dins):
            problems.append(f"link {lid} 的目标槽位 {dslot} 越界（节点 {dst}）")
        elif dins[dslot].get("link") != lid:
            problems.append(f"节点 {dst}.inputs[{dslot}] 的 link 不是 {lid}")
    for n in doc["nodes"]:
        for i, out in enumerate(n.get("outputs") or []):
            for lid in out.get("links") or []:
                if lid not in links:
                    problems.append(f"节点 {n['id']}.outputs[{i}] 引用了不存在的 link {lid}")
        for i, inp in enumerate(n.get("inputs") or []):
            lid = inp.get("link")
            if lid is not None and lid not in links:
                problems.append(f"节点 {n['id']}.inputs[{i}] 引用了不存在的 link {lid}")
            elif lid is None and inp.get("type") in ("CLIP", "VAE", "ASSET_LIBRARY"):
                notes.append(f"{n['type']}.{inp.get('name')}")
    return problems, notes


ok = True
for path in sorted(glob.glob(os.path.join(ROOT, "workflows", "*.json"))):
    name = os.path.basename(path)
    doc = json.load(open(path, encoding="utf-8"))
    types_ = [n["type"] for n in doc["nodes"]]
    main = [n for n in doc["nodes"] if n["type"] == NODE]
    problems, hints = check_links(doc)
    if types_.count(NODE) != 1:
        problems.append("节点数量应为 1")
    if not any(t == "Note" for t in types_):
        problems.append("缺 Note 说明节点")
    # ComfyUI 拒收没有输出节点的图（prompt_no_outputs），示例必须能直接「运行」
    if not any(t == "PreviewAny" for t in types_):
        problems.append("缺输出节点 PreviewAny（否则队列报 prompt_no_outputs）")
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
    # 07 那张图的「引擎exe」应留空，避免把开发机路径带进分发
    if name.startswith("07-") and main and main[0]["widgets_values"][4]:
        problems.append("07 的引擎exe 不应预填路径")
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
    extra = ""
    if hints:
        extra = "  | 待接线: " + ", ".join(sorted(set(hints)))
    print(("OK   " if not problems else "FAIL ") + name + ("  | " + status if status else "")
          + ("  | " + "; ".join(problems) if problems else "") + extra)

print("\nALL OK" if ok else "\nHAS FAILURES")
sys.exit(0 if ok else 1)
