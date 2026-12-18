"""实时试穿引擎管理：显卡识别 → 选对引擎二进制 → 依赖(cuDNN)自动补齐 → 进程/连接。

设计目标：同一套插件丢到任意 N 卡机器上都能自己跑起来。
  1. 识别本机显卡与算力（nvidia-smi compute_cap）
  2. 优先用 engine/ 下按架构命名的专用 exe（wearact_daemon_sm89.exe …）
     没有就用带多架构 fatbin 的通用 exe（engine/wearact_daemon.exe）
     都没有 → 明确报“该算力未编入”，并给出构建命令
  3. cuDNN 9 运行库：config → 插件目录 → 当前 python 的 site-packages → CUDA toolkit；
     仍找不到可自动 pip 安装（auto_install_deps=true）
"""

import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time

DEFAULT_PORT = 8899

ARCH_ALIAS = {
    75: "图灵 20 系 / T4",
    80: "A100 / A30 / A10",
    86: "30 系 / A40 / A10G",
    87: "Jetson Orin",
    89: "40 系 / L40S / L4",
    90: "H100 / H200",
    100: "B100 / GB200",
    103: "B300",
    120: "50 系 / RTX Pro",
    121: "50 系 / RTX Pro",
}


def _load_cfg():
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = {
        "mode": "local",
        "engine_exe": "",          # 留空 = 自动按显卡挑
        "engine_dir": os.path.join(here, "engine"),
        "models_dir": os.environ.get("BSAI_TRYON_MODELS", ""),
        "width": 480,
        "height": 832,
        "port": DEFAULT_PORT,
        "host": "127.0.0.1",
        "bind": "127.0.0.1",
        "cond": os.environ.get("BSAI_TRYON_COND", ""),
        "cudnn_bin": "",           # 引擎依赖 cuDNN 9 DLL；留空自动搜索
        "auto_install_deps": True,
        "gpu_index": 0,
    }
    p = os.path.join(here, "engine_config.json")
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    if not cfg.get("models_dir"):
        cfg["models_dir"] = os.environ.get("BSAI_TRYON_MODELS", r"D:\WearAct\models")
    return cfg


def detect_gpus():
    """返回 [{'index','name','cap','arch','arch_name','family','mem_mb'}]，失败返回 []。"""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,name,compute_cap,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
        ).stdout
    except Exception:
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            cap = float(parts[2])
        except ValueError:
            continue
        arch = int(round(cap * 10))
        gpus.append({
            "index": int(parts[0]),
            "name": parts[1],
            "cap": parts[2],
            "arch": arch,
            "arch_name": f"sm_{arch}",
            "family": ARCH_ALIAS.get(arch, "未知架构"),
            "mem_mb": int(float(parts[3])),
        })
    return gpus


class EngineManager:
    """Owns the wearact_daemon process and its TCP socket."""

    def __init__(self):
        self.cfg = _load_cfg()
        self.proc = None
        self.lock = threading.Lock()
        self.ready = False
        self.last_error = ""
        self._gpus = None
        self._engine = None

    # --- 探测 -------------------------------------------------------
    def gpus(self, refresh=False):
        if self._gpus is None or refresh:
            self._gpus = detect_gpus()
        return self._gpus

    def gpu(self):
        gpus = self.gpus()
        if not gpus:
            return None
        idx = int(self.cfg.get("gpu_index", 0) or 0)
        for g in gpus:
            if g["index"] == idx:
                return g
        return gpus[0]

    def manifest(self):
        p = os.path.join(self.cfg["engine_dir"], "engines.json")
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def resolve_engine(self):
        """按显卡算力挑 exe：专用 > 通用 fatbin > 明确报错。"""
        d = self.cfg["engine_dir"]
        gpu = self.gpu()
        arch = gpu["arch"] if gpu else None
        picked, source = None, ""

        if self.cfg.get("engine_exe") and os.path.exists(self.cfg["engine_exe"]):
            picked, source = self.cfg["engine_exe"], "config 指定"

        if not picked and arch:
            p = os.path.join(d, f"wearact_daemon_sm{arch}.exe")
            if os.path.exists(p):
                picked, source = p, f"专用 {gpu['arch_name']}"

        if not picked:
            uni = os.path.join(d, "wearact_daemon.exe")
            man = self.manifest()
            archs = []
            for a in (man.get("universal", {}) or {}).get("archs", []) or []:
                try:
                    archs.append(int(str(a).replace("sm_", "").replace("sm", "")))
                except ValueError:
                    pass
            if os.path.exists(uni):
                if not archs or arch in archs:
                    picked, source = uni, f"通用多架构 {archs or '未标注'}"
                else:
                    self.last_error = (
                        f"本机 {gpu['name']} 算力 {gpu['arch_name']} 未编入通用引擎（已含 {archs}）。"
                        f"在装了 VS2022+CUDA 的机器上执行 tools\\build_engine.ps1 -Arch {arch}，"
                        f"把产出的 wearact_daemon_sm{arch}.exe 放进 engine/ 即可。"
                    )
                    return None, ""
            else:
                self.last_error = f"engine 目录下没有可用 exe: {d}"
                return None, source

        self._engine = {"path": picked, "source": source, "arch": arch}
        return picked, source

    # --- 依赖 -------------------------------------------------------
    def find_cudnn(self):
        cands = []
        if self.cfg.get("cudnn_bin"):
            cands.append(self.cfg["cudnn_bin"])
        here = os.path.dirname(os.path.abspath(__file__))
        cands.append(os.path.join(here, "engine", "cudnn", "bin"))
        try:
            import sysconfig
            for key in ("purelib", "platlib"):
                sp = sysconfig.get_paths().get(key, "")
                if sp:
                    cands.append(os.path.join(sp, "nvidia", "cudnn", "bin"))
        except Exception:
            pass
        cuda = os.environ.get("CUDA_PATH")
        if cuda:
            cands.append(os.path.join(cuda, "bin"))
        for c in cands:
            if c and os.path.isdir(c) and os.path.exists(os.path.join(c, "cudnn64_9.dll")):
                return c
        return ""

    def ensure_cudnn(self):
        c = self.find_cudnn()
        if c:
            return c, "已就绪"
        if not self.cfg.get("auto_install_deps", True):
            return "", "缺失"
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q",
                            "--index-url", "https://pypi.tuna.tsinghua.edu.cn/simple",
                            "nvidia-cudnn-cu13"], timeout=1200,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)
        except Exception as exc:  # noqa: BLE001
            return "", f"pip 失败: {exc}"
        c = self.find_cudnn()
        return c, ("已自动安装" if c else "安装后仍缺失")

    # --- 启动 -------------------------------------------------------
    def model_paths(self):
        m = self.cfg["models_dir"]
        return {
            "dit": os.path.join(m, "wearact-480p-fp8", "wearact-480p-fp8-e4m3.safetensors"),
            "vae_enc": os.path.join(m, "wearact-480p-fp8", "wan22_vae_encoder_bf16.safetensors"),
            "vae_dec": os.path.join(m, "wearact-480p-fp8", "lightvae_wan22_64ch_decoder.safetensors"),
            "cond": self.cfg.get("cond") or os.path.join(m, "cond.safetensors"),
        }

    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                return True, "already running"
            if self.cfg.get("mode") == "remote":
                self.last_error = ""
                try:
                    with socket.create_connection((self.cfg["host"], self.cfg["port"]), timeout=3):
                        self.ready = True
                        return True, f"remote {self.cfg['host']}:{self.cfg['port']} reachable"
                except OSError as exc:
                    self.last_error = f"远程引擎不可达 {self.cfg['host']}:{self.cfg['port']} ({exc})"
                    return False, self.last_error

            exe, source = self.resolve_engine()
            if not exe:
                return False, self.last_error

            paths = self.model_paths()
            for k, v in paths.items():
                if not os.path.exists(v):
                    self.last_error = f"缺少 {k}: {v}（models_dir={self.cfg['models_dir']}）"
                    return False, self.last_error

            cudnn, state = self.ensure_cudnn()
            env = os.environ.copy()
            if cudnn:
                env["PATH"] = cudnn + os.pathsep + env.get("PATH", "")

            cmd = [
                exe,
                "--dit", paths["dit"],
                "--vae-enc", paths["vae_enc"],
                "--vae-dec", paths["vae_dec"],
                "--cond", paths["cond"],
                "--width", str(self.cfg["width"]),
                "--height", str(self.cfg["height"]),
                "--port", str(self.cfg["port"]),
                "--bind", self.cfg.get("bind", "127.0.0.1"),
            ]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=flags, text=True, bufsize=1, env=env,
            )
            self.ready = False
            self.last_error = ""
            threading.Thread(target=self._drain_log, daemon=True).start()
            gpu = self.gpu()
            tag = f"{gpu['name']} {gpu['arch_name']}" if gpu else "GPU 未识别"
            return True, f"starting | {tag} | {source} | cuDNN {state}"

    def _drain_log(self):
        for line in self.proc.stdout:
            line = line.strip()
            if line:
                print("[BSAI-TryOn]", line)
            if "listening" in line:
                self.ready = True

    def wait_ready(self, timeout=240.0):
        """等到守护进程打印 listening。

        注意：engine 是单会话守护进程，工作台已经占着 8899 时，再开第二条 TCP
        连接会一直卡在 SYN 队列里（表现为 connect 超时），所以这里只认日志里的
        listening 标记，不再做 TCP 探活 —— 否则「启动引擎」会干等满 240 秒。
        """
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc and self.proc.poll() is not None:
                return False
            if self.ready:
                return True
            time.sleep(0.5)
        return False

    def stop(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=10)
                except Exception:
                    self.proc.kill()
            self.proc = None
            self.ready = False

    def status(self):
        running = bool(self.proc and self.proc.poll() is None)
        gpu = self.gpu()
        eng = self._engine or {}
        return {
            "running": running,
            "ready": self.ready,
            "width": self.cfg["width"],
            "height": self.cfg["height"],
            "host": self.cfg["host"],
            "port": self.cfg["port"],
            "mode": self.cfg.get("mode", "local"),
            "models_dir": self.cfg["models_dir"],
            "gpu": gpu,
            "engine_file": os.path.basename(eng.get("path", "")) if eng.get("path") else "",
            "engine_source": eng.get("source", ""),
            "cudnn_bin": self.find_cudnn(),
            "error": self.last_error,
        }


class EngineLink:
    """Blocking protocol wrapper around one daemon connection."""

    def __init__(self, host, port, timeout=240):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        handshake = self._recv(6)
        if handshake != b"READY\n":
            raise RuntimeError(f"bad handshake {handshake!r}")
        jlen = struct.unpack("<I", self._recv(4))[0]
        self.cfg = json.loads(self._recv(jlen))
        self.width = self.cfg["width"]
        self.height = self.cfg["height"]
        self.frame_bytes = self.cfg["frame_bytes"]
        self.sock.settimeout(30)   # 稳态读写 30s 超时，断线/停机能及时退出

    def _recv(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("engine closed")
            buf += chunk
        return bytes(buf)

    def _send(self, tag, payload=b""):
        self.sock.sendall(tag + struct.pack("<I", len(payload)) + payload)

    def set_garment(self, rgb):
        self._send(b"R", rgb)

    def push_frame(self, rgb):
        self._send(b"F", rgb)

    def read_chunk(self):
        tag = self._recv(1)
        length = struct.unpack("<I", self._recv(4))[0]
        payload = self._recv(length)
        if tag == b"E":
            raise RuntimeError(payload.decode(errors="ignore"))
        n = length // self.frame_bytes
        return [payload[i * self.frame_bytes:(i + 1) * self.frame_bytes] for i in range(n)]

    def shutdown(self):
        """从别的线程打断阻塞的 recv，让读线程立刻退出。"""
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def close(self):
        try:
            self.sock.sendall(b"Q")
        except OSError:
            pass
        self.shutdown()
        try:
            self.sock.close()
        except OSError:
            pass


manager = EngineManager()
