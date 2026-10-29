"""一次性探针：打印首页 hero 相关元素的真实几何与伪元素计算值。

截图只能"看着像"，判断 padding 是否生效、伪元素落在哪里，读 DOM 才准。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from shot import Browser  # noqa: E402

EXPR = r"""
(() => {
  const out = {};
  const hero = document.querySelector('.dashboard .hero');
  const text = document.querySelector('.dashboard .hero .hero__text');
  const actions = document.querySelector('.dashboard .hero .hero__actions');
  const inner = document.querySelector('.stage__inner');
  const sidebar = document.querySelector('.sidebar');
  const rect = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
  };
  out.sidebar = rect(sidebar);
  out.inner = rect(inner);
  out.hero = rect(hero);
  out.text = rect(text);
  out.actions = rect(actions);
  if (hero) {
    const cs = getComputedStyle(hero);
    out.heroStyle = { padding: cs.padding, position: cs.position, display: cs.display, minHeight: cs.minHeight };
    const ps = getComputedStyle(hero, '::before');
    out.heroBefore = {
      content: ps.content,
      position: ps.position,
      left: ps.left, top: ps.top, right: ps.right, bottom: ps.bottom,
      width: ps.width, height: ps.height, opacity: ps.opacity,
      bg: (ps.backgroundImage || '').slice(0, 60),
    };
  }
  out.dpr = window.devicePixelRatio;
  out.viewport = { w: innerWidth, h: innerHeight };
  return JSON.stringify(out, null, 2);
})()
"""


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010"
    b = Browser()
    try:
        b.connect()
        b.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
        b.call("Page.navigate", url=base + "/")
        import time

        time.sleep(3.5)
        r = b.call(
            "Runtime.evaluate",
            expression="localStorage.setItem('wt-theme','dark');document.documentElement.classList.add('dark');",
        )
        time.sleep(1.2)
        res = b.call("Runtime.evaluate", expression=EXPR, returnByValue=True)
        print(res["result"]["value"])
    finally:
        b.close()


if __name__ == "__main__":
    main()
