"""用 CDP 驱动本机 Chrome 截取页面快照。

为什么不用 `--screenshot`：主题由 localStorage 决定，命令行没法预设，
而临时改产品代码去迁就截图工具是不可接受的。CDP 可以直接
Emulation.setEmulatedMedia 切换 light/dark 并顺带设置 localStorage。

用法：
    python tools/shot.py --base http://127.0.0.1:8788 --out D:/tmp/shots
"""

from __future__ import annotations

import argparse
import base64
import itertools
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from websockets.sync.client import connect

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


class Browser:
    def __init__(self, port: int = 9333) -> None:
        self.port = port
        self.profile = Path(tempfile.mkdtemp(prefix="wt-shot-"))
        self.proc = subprocess.Popen(
            [
                CHROME,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--remote-debugging-port={port}",
                f"--user-data-dir={self.profile}",
                "--window-size=1600,1000",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.ws = None
        self._ids = itertools.count(1)

    def connect(self, timeout: float = 20.0) -> None:
        deadline = time.time() + timeout
        target = None
        while time.time() < deadline:
            try:
                r = httpx.get(f"http://127.0.0.1:{self.port}/json/list", timeout=1.0)
                pages = [t for t in r.json() if t.get("type") == "page"]
                if pages:
                    target = pages[0]
                    break
            except Exception:
                time.sleep(0.3)
        if not target:
            raise RuntimeError("Chrome 调试端口没起来")
        self.ws = connect(target["webSocketDebuggerUrl"], max_size=None)
        self.call("Page.enable")
        self.call("Runtime.enable")

    def call(self, method: str, **params) -> dict:
        assert self.ws is not None
        msg_id = next(self._ids)
        self.ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
        while True:
            raw = self.ws.recv()
            data = json.loads(raw)
            if data.get("id") == msg_id:
                if "error" in data:
                    raise RuntimeError(f"{method} 失败: {data['error']}")
                return data.get("result", {})

    def shoot(self, url: str, out: Path, scheme: str, theme: str, full_page: bool = True) -> Path:
        self.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])
        self.call("Page.navigate", url=url)
        time.sleep(3.4)
        # 显式写 localStorage 并重新应用，避免首屏脚本按 auto 判定
        self.call(
            "Runtime.evaluate",
            expression=(
                f"localStorage.setItem('wt-theme','{theme}');"
                f"document.documentElement.classList.toggle('dark', {str(theme == 'dark').lower()});"
            ),
        )
        time.sleep(1.4)

        params = {"format": "png"}
        if full_page:
            # 页面主内容在 .stage 这个独立滚动容器里，body 本身不滚动，
            # 所以 cssContentSize 只等于视口高度。截全页前先把它摊平。
            self.call(
                "Runtime.evaluate",
                expression="""
                (() => {
                  for (const sel of ['.shell', '.main', '.stage']) {
                    const el = document.querySelector(sel);
                    if (el) { el.style.height = 'auto'; el.style.overflow = 'visible'; }
                  }
                  document.documentElement.style.overflow = 'visible';
                  document.body.style.overflow = 'visible';
                  // 滚动揭示由 IntersectionObserver 驱动，截全页时它们多数
                  // 还没进过视口，会一直是 opacity:0，页面上就出现大片空白。
                  document.querySelectorAll('.wt-reveal').forEach((el) => {
                    el.classList.add('is-in');
                    el.style.opacity = '1';
                    el.style.transform = 'none';
                    el.style.filter = 'none';
                  });
                })()
                """,
            )
            time.sleep(0.9)
            metrics = self.call("Page.getLayoutMetrics")
            h = int(metrics["cssContentSize"]["height"])
            w = int(metrics["cssContentSize"]["width"])
            params["clip"] = {"x": 0, "y": 0, "width": w, "height": min(h, 6000), "scale": 1}
            params["captureBeyondViewport"] = True
        data = self.call("Page.captureScreenshot", **params)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(data["data"]))
        return out

    def close(self) -> None:
        try:
            if self.ws:
                self.ws.close()
        finally:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            shutil.rmtree(self.profile, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8788")
    ap.add_argument("--out", default="D:/tmp/shots")
    ap.add_argument("--pages", default="/,#/materials")
    args = ap.parse_args()

    out_dir = Path(args.out)
    b = Browser()
    try:
        b.connect()
        for route in args.pages.split(","):
            slug = route.strip("/").replace("#", "").replace("/", "-") or "home"
            for theme in ("dark", "light"):
                p = b.shoot(f"{args.base}/{route}", out_dir / f"{slug}-{theme}.png", theme, theme)
                print(f"{p}  {p.stat().st_size / 1024:.0f} KB")
    finally:
        b.close()


if __name__ == "__main__":
    main()
