"""假引擎 + 真插件 WS 桥：验证 server.py 流水线语义（不占 GPU）。"""
import asyncio, importlib.util, io, json, os, socket, struct, sys, threading, time

from aiohttp import web, ClientSession, WSMsgType
from PIL import Image

ROOT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-RealtimeTryOn"
W, H = 128, 224
FB = W * H * 3
COMPUTE_MS = int(os.environ.get("FAKE_COMPUTE_MS", "45"))
PORT = 8899
DUR = 6.0

def fake_daemon():
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", PORT)); srv.listen(4)
    print("[fake] listening", flush=True)
    while True:
        cli, _ = srv.accept()
        cli.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        cli.sendall(b"READY\n")
        j = json.dumps({"width": W, "height": H, "first": 5, "step": 8, "frame_bytes": FB}).encode()
        cli.sendall(struct.pack("<I", len(j)) + j)
        need, pend, started, ref, nchunk = 5, 0, False, None, 0
        print("[fake] client connected", flush=True)
        try:
            while True:
                tag = cli.recv(1)
                if not tag: break
                ln = struct.unpack("<I", cli.recv(4))[0]
                buf = b""
                while len(buf) < ln:
                    c = cli.recv(ln - len(buf))
                    if not c: raise ConnectionError
                    buf += c
                if tag == b"Q": break
                if tag == b"R":
                    ref, pend, started, need = buf, 0, False, 5
                    continue
                if ref is None:
                    continue
                pend += 1
                if pend < need: continue
                time.sleep(COMPUTE_MS / 1000.0)
                out = (bytes([64, 128, 192]) * (W * H * need))[:FB * need]
                cli.sendall(b"F" + struct.pack("<I", len(out)) + out)
                nchunk += 1
                print(f"[fake] chunk {nchunk} sent frames={need} bytes={len(out)}", flush=True)
                pend, started, need = 0, True, 8
        except Exception as exc:
            print("[fake] err", exc, flush=True)
        finally:
            cli.close()
            print("[fake] client closed", flush=True)

threading.Thread(target=fake_daemon, daemon=True).start()
time.sleep(0.3)

stub = type(sys)("server")
class _PS:
    class instance:
        routes = web.RouteTableDef()
stub.PromptServer = _PS
sys.modules["server"] = stub

spec = importlib.util.spec_from_file_location(
    "bsai_tryon", os.path.join(ROOT, "__init__.py"), submodule_search_locations=[ROOT])
pkg = importlib.util.module_from_spec(spec)
sys.modules["bsai_tryon"] = pkg
spec.loader.exec_module(pkg)

from bsai_tryon import server as mod          # noqa: E402
mod.manager.start = lambda: (True, "fake")
mod.manager.ready = True
mod.manager.wait_ready = lambda timeout=1: True
mod.manager.cfg["width"], mod.manager.cfg["height"] = W, H
mod.manager.cfg["host"], mod.manager.cfg["port"] = "127.0.0.1", PORT
Image.new("RGB", (W, H), (200, 60, 60)).save(os.path.join(mod.GARMENT_DIR, "test_ws_bridge.png"))

app = web.Application()
app.add_routes(_PS.instance.routes)
img = Image.new("RGB", (W, H), (90, 120, 150))
buf = io.BytesIO(); img.save(buf, format="JPEG", quality=80); JPEG = buf.getvalue()

async def main():
    runner = web.AppRunner(app); await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 8199).start()
    frames, chunks, stats, t_end = 0, 0, None, None
    async with ClientSession() as s:
        async with s.ws_connect(f"http://127.0.0.1:8199/bsai_tryon/ws?w={W}&h={H}") as ws:
            print("ws open", flush=True)
            await ws.send_str(json.dumps({"type": "garment", "name": "test_ws_bridge.png"}))
            t_end = time.time() + DUR
            async def pump():
                n = 0
                while time.time() < t_end:
                    await ws.send_bytes(JPEG); n += 1
                    await asyncio.sleep(0.045)
                print(f"[client] pushed {n} frames", flush=True)
            task = asyncio.create_task(pump())
            while time.time() < t_end + 1.5:
                try:
                    msg = await ws.receive(timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                if msg.type == WSMsgType.BINARY:
                    frames += 1
                elif msg.type == WSMsgType.TEXT:
                    d = json.loads(msg.data)
                    if d.get("type") == "chunk":
                        chunks += 1; stats = d
                        print("[client] chunk", d, flush=True)
                    else:
                        print("[client]", d, flush=True)
            await task
            await ws.close()
    await runner.cleanup()
    os.remove(os.path.join(mod.GARMENT_DIR, "test_ws_bridge.png"))
    print(f"RESULT chunks={chunks} frames={frames} delivered_fps={frames/DUR:.2f} last={stats}", flush=True)

asyncio.run(main())

