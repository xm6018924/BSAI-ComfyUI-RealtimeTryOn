import { app } from "../../scripts/app.js";

// 在 ComfyUI 顶栏加一个「实时试穿」入口，点开即打开工作台
app.registerExtension({
  name: "BSAI.RealtimeTryOn.Entry",
  async setup() {
    const open = () => window.open("/bsai_tryon", "_blank");
    const tryInsert = () => {
      const menu = document.querySelector(".comfy-menu") || document.querySelector(".p-toolbar") || document.body;
      if (!menu) return false;
      if (document.getElementById("bsai-tryon-btn")) return true;
      const btn = document.createElement("button");
      btn.id = "bsai-tryon-btn";
      btn.textContent = "🪄 实时试穿";
      btn.title = "打开 BSAI 实时虚拟试穿工作台（摄像头 / 上传视频）";
      btn.style.cssText = "margin:4px;padding:6px 10px;border-radius:6px;border:1px solid #2ea043;background:#23863629;color:#3fb950;cursor:pointer;font-size:12px;";
      btn.onclick = open;
      menu.appendChild(btn);
      return true;
    };
    if (!tryInsert()) {
      const t = setInterval(() => { if (tryInsert()) clearInterval(t); }, 1000);
      setTimeout(() => clearInterval(t), 30000);
    }
  },
});
