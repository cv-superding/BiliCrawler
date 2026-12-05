#!/usr/bin/env python3
"""Automated (non-visual) DOM check of the exported architecture SVG.

Loads the SVG in headless Chrome at the README display width (980px) and
measures every text node: overflow outside the viewBox, effective rendered
font size, and pairwise label overlaps. This is geometry evidence only — it
does not judge visual quality.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "docs", "demo", "evidence")
os.makedirs(OUT, exist_ok=True)
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 19233


class CDP:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=60)
        self.i = 1

    def send(self, method, params=None):
        mid = self.i
        self.i += 1
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})

    def eval(self, expr, await_promise=False):
        r = self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True,
                                           "awaitPromise": await_promise})
        if "exceptionDetails" in r:
            raise RuntimeError(json.dumps(r["exceptionDetails"], ensure_ascii=False)[:600])
        return r.get("result", {}).get("value")


CHECK_JS = r"""
(async () => {
  const svg = document.querySelector('svg');
  const vb = svg.viewBox.baseVal;
  const texts = [...svg.querySelectorAll('text')];
  const rects = texts.map(t => {
    const r = t.getBoundingClientRect();
    const cs = getComputedStyle(t);
    return {text: t.textContent.trim().slice(0, 40),
            x: r.x, y: r.y, w: r.width, h: r.height,
            fontSize: parseFloat(cs.fontSize), cls: t.getAttribute('class') || ''};
  });
  const scale = svg.getBoundingClientRect().width / vb.width;
  const outside = rects.filter(r => r.x < -0.5 || r.y < -0.5 ||
      r.x + r.w > svg.getBoundingClientRect().width + 0.5 ||
      r.y + r.h > svg.getBoundingClientRect().height + 0.5);
  const overlaps = [];
  for (let i = 0; i < rects.length; i++) {
    for (let j = i + 1; j < rects.length; j++) {
      const a = rects[i], b = rects[j];
      const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      if (ox > 1 && oy > 1) overlaps.push([a.text, b.text, Math.round(ox), Math.round(oy)]);
    }
  }
  const sizes = rects.map(r => r.fontSize);
  return {viewBox: [vb.width, vb.height],
          renderedWidth: svg.getBoundingClientRect().width,
          scale: scale,
          textCount: texts.length,
          minFontSize: Math.min(...sizes),
          minEffective: Math.min(...sizes),
          outsideCount: outside.length,
          outside: outside.slice(0, 8),
          overlapCount: overlaps.length,
          overlaps: overlaps.slice(0, 8),
          smallest: rects.filter(r => r.fontSize <= 9.1).map(r => [r.text, r.fontSize])};
})()
"""


def main():
    proc = subprocess.Popen([
        CHROME, "--headless=new", f"--remote-debugging-port={PORT}",
        "--user-data-dir=" + os.path.join(OUT, "svg-profile"),
        "--no-first-run", "--no-default-browser-check", "--disable-gpu",
        "--disable-background-networking", "--disable-component-update",
        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
        "--window-size=1200,1400", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1):
                    break
            except Exception:
                time.sleep(0.5)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(req, timeout=10) as r:
            tgt = json.loads(r.read().decode())
        cdp = CDP(tgt["webSocketDebuggerUrl"])
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        cdp.send("Emulation.setDeviceMetricsOverride",
                 {"width": 1200, "height": 1400, "deviceScaleFactor": 1, "mobile": False})

        results = {}
        for name in ("architecture.svg", "architecture-light.svg", "architecture-dark.svg"):
            path = os.path.join(ROOT, "docs", "assets", name)
            with open(path, "rb") as fh:
                data = base64.b64encode(fh.read()).decode()
            url = "data:image/svg+xml;base64," + data
            cdp.send("Page.navigate", {"url": url})
            time.sleep(1.5)
            # Force README display width: 980px
            cdp.eval("""(() => {const s=document.querySelector('svg');
                if(s){s.style.width='980px'; s.style.height='auto';}
                return true;})()""")
            time.sleep(0.6)
            res = cdp.eval(CHECK_JS, await_promise=True)
            results[name] = res
        with open(os.path.join(OUT, "svg-dom-check.json"), "w", encoding="utf-8") as fh:
            json.dump(results, fh, ensure_ascii=False, indent=2)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        for k, v in results.items():
            print(k, "viewBox", v["viewBox"], "rendered", round(v["renderedWidth"], 1),
                  "texts", v["textCount"], "minFont", v["minFontSize"],
                  "outside", v["outsideCount"], "overlaps", v["overlapCount"])
            if v["overlaps"]:
                print("   overlaps:", v["overlaps"][:4])
            if v["outside"]:
                print("   outside:", v["outside"][:4])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
