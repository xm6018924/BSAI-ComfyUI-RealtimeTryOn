import asyncio
import io
import json
import os
import queue
import threading
import time

import numpy as np
from PIL import Image

try:
    from aiohttp import web
    from server import PromptServer
except Exception:  # pragma: no cover - 仅在 ComfyUI 内可用
    web = None
    PromptServer = None

from .engine import manager, EngineLink

HERE = os.path.dirname(os.path.abspath(__file__))
GARMENT_DIR = None
OUTPUT_DIR = None


def _dirs():
    global GARMENT_DIR, OUTPUT_DIR
    try:
        import folder_paths
        GARMENT_DIR = os.path.join(folder_paths.get_user_directory(), "bsai_tryon", "garments")
        OUTPUT_DIR = folder_paths.get_output_directory()
    except Exception:
        GARMENT_DIR = os.path.join(HERE, "garments")
        OUTPUT_DIR = os.path.join(HERE, "output")
    os.makedirs(GARMENT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def _rgb_from_jpeg(data, width, height):
    img = Image.open(io.BytesIO(data)).convert("RGB")
    if img.size != (width, height):
        img = img.resize((width, height), Image.BILINEAR)
    return img.tobytes()


def _jpeg_from_rgb(rgb, width, height, quality=85):
    img = Image.frombytes("RGB", (width, height), rgb)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _list_garments():
    items = []
    for name in sorted(os.listdir(GARMENT_DIR)):
        p = os.path.join(GARMENT_DIR, name)
        if os.path.isfile(p) and name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            items.append({"name": name, "url": f"/bsai_tryon/garment/{name}",
                          "mtime": int(os.path.getmtime(p))})
    return items


def _load_garment_rgb(name, width, height):
    p = os.path.join(GARMENT_DIR, name)
    if not os.path.isfile(p):
        raise FileNotFoundError(name)
    img = Image.open(p).convert("RGB")
    ratio = max(width / img.width, height / img.height)
    img = img.resize((max(1, round(img.width * ratio)), max(1, round(img.height * ratio))), Image.LANCZOS)
    left = (img.width - width) // 2
    top = (img.height - height) // 2
    img = img.crop((left, top, left + width, top + height))
    return img.tobytes()


class _Recorder:
    def __init__(self, width, height, fps=22.0):
        import subprocess
        import sys
        stamp = time.strftime("%Y%m%d_%H%M%S")
        self.path = os.path.join(OUTPUT_DIR, f"bsai_tryon_{stamp}.mp4")
        exe = "ffmpeg"
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            if sys.platform == "win32":
                cand = r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"
                if os.path.exists(cand):
                    exe = cand
        cmd = [exe, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
               "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", self.path]
        flags = 0
        if sys.platform == "win32":
            import subprocess as sp
            flags = getattr(sp, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=flags)
        self.frames = 0

    def write(self, rgb):
        if self.proc and self.proc.stdin:
            try:
                self.proc.stdin.write(rgb)
                self.frames += 1
            except Exception:
                pass

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=30)
            except Exception:
                self.proc.kill()
            self.proc = None
        return self.path, self.frames


async def _index(request):
    path = os.path.join(HERE, "web", "studio.html")
    return web.FileResponse(path)


async def _status(request):
    st = manager.status()
    st["gpu_count"] = max(1, len(manager.gpus()))
    st["gpus"] = manager.gpus()
    return web.json_response({"engine": st, "garments": _list_garments()})


async def _engine_start(request):
    st = manager.status()
    if st.get("running") and st.get("ready"):
        # 已在运行就别再探活了：engine 单会话，探活会卡满 240s，前端看起来像没反应
        return web.json_response({"ok": True, "msg": "已在运行（就绪），无需重复启动", "engine": st})
    ok, msg = manager.start()
    if ok:
        loop = asyncio.get_running_loop()
        ok = await loop.run_in_executor(None, manager.wait_ready, 240.0)
        msg = "ready" if ok else (manager.last_error or "timeout")
    return web.json_response({"ok": ok, "msg": msg, "engine": manager.status()})


async def _engine_stop(request):
    manager.stop()
    return web.json_response({"ok": True, "engine": manager.status()})


async def _garment_upload(request):
    reader = await request.multipart()
    saved = []
    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name != "file" or not part.filename:
            continue
        name = os.path.basename(part.filename)
        target = os.path.join(GARMENT_DIR, name)
        with open(target, "wb") as f:
            while True:
                chunk = await part.read_chunk()
                if not chunk:
                    break
                f.write(chunk)
        saved.append(name)
    return web.json_response({"ok": True, "saved": saved, "garments": _list_garments()})


async def _garment_file(request):
    name = request.match_info["name"]
    p = os.path.join(GARMENT_DIR, os.path.basename(name))
    if not os.path.isfile(p):
        raise web.HTTPNotFound()
    return web.FileResponse(p)


async def _ws(request):
    ws = web.WebSocketResponse(max_msg_size=0, heartbeat=30)
    await ws.prepare(request)

    width = int(request.query.get("w", manager.cfg["width"]))
    height = int(request.query.get("h", manager.cfg["height"]))
    frame_bytes = width * height * 3
    garment = request.query.get("garment", "")

    if not manager.status()["running"]:
        ok, msg = manager.start()
        if not ok:
            await ws.send_str(json.dumps({"type": "error", "msg": msg}))
            await ws.close()
            return ws
    if not manager.ready:
        loop = asyncio.get_running_loop()
        ok = await loop.run_in_executor(None, manager.wait_ready, 240.0)
        if not ok:
            await ws.send_str(json.dumps({"type": "error", "msg": manager.last_error or "引擎未就绪"}))
            await ws.close()
            return ws

    in_q = queue.Queue(maxsize=64)
    out_q = asyncio.Queue(maxsize=64)
    loop = asyncio.get_running_loop()
    stop_flag = threading.Event()
    rec_state = {"rec": None, "on": False}
    stats = {"chunks": 0, "frames": 0, "t_first": None, "t_chunk": None,
             "t_last": None, "dropped": 0}
    # 发送窗：sent-received 超过 need*2 就丢帧，绝不排队（见 README「收帧必须和计算重叠」）
    flow = {"sent": 0, "received": 0, "need": 5, "reset": False, "last_push": 0.0}

    def emit(obj):
        loop.call_soon_threadsafe(out_q.put_nowait, ("json", obj))

    def reader(link):
        """独立读线程：计算期间也在收块，这才是实时吞吐的来源。"""
        while not stop_flag.is_set():
            try:
                frames = link.read_chunk()
            except Exception as exc:  # noqa: BLE001
                if stop_flag.is_set():
                    return
                if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower():
                    if (flow["sent"] - flow["received"] > 0
                            and time.perf_counter() - flow["last_push"] < 5.0):
                        emit({"type": "error", "msg": "引擎超时：有帧在途但 30 秒没回块"})
                        return
                    continue          # 客户端暂停没送帧，属正常空闲
                emit({"type": "error", "msg": f"recv: {type(exc).__name__}: {exc}"})
                return
            now = time.perf_counter()
            if flow["reset"] and len(frames) <= 5:
                flow["reset"] = False
                flow["received"] = len(frames)
            else:
                flow["received"] += len(frames)
            dt = (now - stats["t_last"]) * 1000.0 if stats["t_last"] else 0.0
            stats["t_last"] = now
            if stats["t_first"] is None:
                stats["t_first"] = time.time()
            stats["chunks"] += 1
            stats["frames"] += len(frames)
            stats["t_chunk"] = dt
            for rgb in frames:
                if rec_state["on"] and rec_state["rec"] is not None:
                    rec_state["rec"].write(rgb)
                loop.call_soon_threadsafe(out_q.put_nowait, ("frame", _jpeg_from_rgb(rgb, width, height)))
            if len(frames) > 5:
                flow["need"] = 8
            emit({"type": "chunk", "n": len(frames), "ms": round(dt, 1),
                  "fps": round(len(frames) * 1000.0 / max(dt, 1e-6), 2),
                  "chunks": stats["chunks"], "dropped": stats["dropped"]})

    def worker():
        link = None
        try:
            link = EngineLink(manager.cfg["host"], manager.cfg["port"])
            threading.Thread(target=reader, args=(link,), daemon=True).start()
            if garment:
                link.set_garment(_load_garment_rgb(garment, width, height))
                flow["reset"] = True
                flow["sent"] = 0
                flow["received"] = 0
                flow["need"] = 5
                emit({"type": "garment", "name": garment})
            while not stop_flag.is_set():
                try:
                    item = in_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is None:
                    break
                kind, payload = item
                if kind == "R":
                    link.set_garment(payload)
                    flow["reset"] = True
                    flow["sent"] = 0
                    flow["received"] = 0
                    flow["need"] = 5
                    emit({"type": "garment_ok"})
                    continue
                if flow["sent"] - flow["received"] >= flow["need"] * 2:
                    stats["dropped"] += 1        # 引擎跟不上：丢帧，维护低延迟
                    continue
                link.push_frame(payload)
                flow["sent"] += 1
                flow["last_push"] = time.perf_counter()
        except Exception as exc:  # noqa: BLE001
            emit({"type": "error", "msg": f"{type(exc).__name__}: {exc}"})
        finally:
            stop_flag.set()
            if link is not None:
                link.close()

    worker_thread = threading.Thread(target=worker, daemon=True)
    worker_thread.start()

    async def sender():
        while True:
            kind, payload = await out_q.get()
            if kind == "json":
                await ws.send_str(json.dumps(payload))
            else:
                await ws.send_bytes(payload)

    sender_task = asyncio.create_task(sender())

    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    cmd = json.loads(msg.data)
                except Exception:
                    continue
                ctype = cmd.get("type")
                if ctype == "garment":
                    name = (cmd.get("name", "") or "").strip()
                    if not name:
                        await ws.send_str(json.dumps({"type": "error", "msg": "没有选择服装，请先在衣橱里点一件"}))
                        continue
                    try:
                        rgb = _load_garment_rgb(name, width, height)
                        in_q.put_nowait(("R", rgb))
                    except Exception as exc:  # noqa: BLE001
                        await ws.send_str(json.dumps({"type": "error", "msg": str(exc)}))
                elif ctype == "record":
                    if cmd.get("on") and not rec_state["on"]:
                        rec_state["rec"] = _Recorder(width, height)
                        rec_state["on"] = True
                    elif not cmd.get("on") and rec_state["on"]:
                        rec_state["on"] = False
                        path, n = rec_state["rec"].close()
                        rel = os.path.relpath(path, OUTPUT_DIR).replace("\\", "/")
                        await ws.send_str(json.dumps({"type": "recorded", "file": rel, "frames": n}))
                elif ctype == "ping":
                    await ws.send_str(json.dumps({"type": "pong"}))
            elif msg.type == web.WSMsgType.BINARY:
                if flow["sent"] - flow["received"] >= flow["need"] * 2:
                    stats["dropped"] += 1        # live semantics: 落后就丢帧，不排队
                    continue
                try:
                    rgb = _rgb_from_jpeg(msg.data, width, height)
                except Exception:
                    continue
                try:
                    in_q.put_nowait(("F", rgb))
                except queue.Full:
                    stats["dropped"] += 1
    finally:
        stop_flag.set()
        try:
            in_q.put_nowait(None)
        except queue.Full:
            pass
        sender_task.cancel()
        if rec_state["on"] and rec_state["rec"] is not None:
            rec_state["rec"].close()
        worker_thread.join(timeout=3)

    return ws


def register_routes():
    if PromptServer is None:
        return
    _dirs()
    routes = PromptServer.instance.routes
    routes.get("/bsai_tryon")(_index)
    routes.get("/bsai_tryon/status")(_status)
    routes.post("/bsai_tryon/engine/start")(_engine_start)
    routes.post("/bsai_tryon/engine/stop")(_engine_stop)
    routes.post("/bsai_tryon/garment")(_garment_upload)
    routes.get("/bsai_tryon/garment/{name}")(_garment_file)
    routes.get("/bsai_tryon/ws")(_ws)
    print("[BSAI-TryOn] routes registered at /bsai_tryon")

