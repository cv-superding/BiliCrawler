#!/usr/bin/env python3
"""Drive a real headless Chrome over CDP against the loopback Flask demo.

Everything external is blocked at the browser level:
  * ``--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1`` kills DNS for
    every non-loopback host;
  * CDP ``Fetch`` interception fails any request whose host is not loopback.

It captures real screenshots of the unmodified templates served by the real
Flask routes, performs one real in-page interaction (platform select -> chip
state, plus the export options load), and verifies the export download of the
synthetic task through the real ``/api/export`` route.

Writes into docs/demo/{shots,evidence,downloads,chrome-profile}. Run with:
  python -B docs/demo/cdp_shots.py
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import websocket  # websocket-client

WORK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(WORK))
SHOTS = os.path.join(WORK, "shots")
EVID = os.path.join(WORK, "evidence")
PROFILE = os.path.join(WORK, "chrome-profile")
DOWNLOADS = os.path.join(WORK, "downloads")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 19222
BASE = "http://127.0.0.1:18765"

for d in (SHOTS, EVID, PROFILE, DOWNLOADS):
    os.makedirs(d, exist_ok=True)


class CDP:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=30)
        self.next_id = 1
        self.blocked = []
        self.allowed = []

    def send(self, method, params=None, wait=True):
        mid = self.next_id
        self.next_id += 1
        self.ws.settimeout(30)
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        if not wait:
            return None
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("method") == "Fetch.requestPaused":
                self._handle_paused(msg["params"])
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def send_nowait(self, method, params=None):
        """Fire a command without waiting for its reply (used inside Fetch pauses)."""
        mid = self.next_id
        self.next_id += 1
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))

    def _handle_paused(self, p):
        url = p.get("request", {}).get("url", "")
        host = urllib.parse.urlparse(url).hostname or ""
        if host in ("127.0.0.1", "localhost", "::1"):
            self.allowed.append(url)
            self.send_nowait("Fetch.continueRequest", {"requestId": p["requestId"]})
        else:
            self.blocked.append(url)
            self.send_nowait("Fetch.failRequest", {"requestId": p["requestId"],
                                                   "errorReason": "BlockedByClient"})

    def pump(self, seconds):
        """Process CDP events (including Fetch pauses) for a while."""
        end = time.time() + seconds
        self.ws.settimeout(0.2)
        while time.time() < end:
            try:
                msg = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            except Exception:
                break
            if msg.get("method") == "Fetch.requestPaused":
                self._handle_paused(msg["params"])
        self.ws.settimeout(30)

    def eval(self, expr, await_promise=False):
        r = self.send("Runtime.evaluate", {
            "expression": expr, "returnByValue": True,
            "awaitPromise": await_promise,
        })
        if "exceptionDetails" in r:
            raise RuntimeError(json.dumps(r["exceptionDetails"], ensure_ascii=False)[:500])
        return r.get("result", {}).get("value")

    def shot(self, path, full=False):
        r = self.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": full})
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(r["data"]))
        return path

    def goto(self, url, settle=1.2):
        self.send("Page.navigate", {"url": url})
        self.pump(settle)


def http_json(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    proc = subprocess.Popen([
        CHROME,
        "--headless=new",
        "--remote-debugging-port=%d" % PORT,
        "--user-data-dir=" + PROFILE,
        "--no-first-run", "--no-default-browser-check",
        "--disable-background-networking", "--disable-component-update",
        "--disable-sync", "--disable-extensions", "--disable-default-apps",
        "--disable-features=Translate,OptimizationHints,MediaRouter,InterestFeedContentSuggestions",
        "--metrics-recording-only", "--safebrowsing-disable-auto-update",
        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
        "--window-size=1440,900", "--hide-scrollbars",
        "--force-device-scale-factor=2",
        "--disable-gpu", "--no-sandbox",
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        version = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1) as r:
                    version = json.loads(r.read().decode())
                break
            except Exception:
                time.sleep(0.5)
        if not version:
            raise SystemExit("chrome devtools endpoint did not start")
        print("browser:", version.get("Browser"))

        req = urllib.request.Request(
            f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(req, timeout=10) as r:
            target = json.loads(r.read().decode())

        cdp = CDP(target["webSocketDebuggerUrl"])
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        cdp.send("Emulation.setDeviceMetricsOverride",
                 {"width": 1440, "height": 900, "deviceScaleFactor": 2, "mobile": False})
        cdp.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})

        evidence = {"browser": version.get("Browser"), "pages": {}}

        # ---- 1. /video ----
        cdp.goto(BASE + "/video", 1.5)
        title = cdp.eval("document.title")
        h1 = cdp.eval("document.querySelector('h1') && document.querySelector('h1').textContent")
        cdp.shot(os.path.join(SHOTS, "web-video.png"))
        evidence["pages"]["video"] = {"url": BASE + "/video", "title": title, "h1": h1}

        # real interaction: switch platform to douyin -> danmaku chip disabled
        before = cdp.eval("document.querySelector('#types input[value=danmaku]').disabled")
        cdp.eval("""(() => {
            const s = document.getElementById('platform');
            s.value = 'douyin';
            s.dispatchEvent(new Event('change'));
        })()""")
        cdp.pump(0.4)
        after = cdp.eval("document.querySelector('#types input[value=danmaku]').disabled")
        hint = cdp.eval("document.getElementById('platformHint').textContent")
        # 抖音态：整组文案应替换，页面文本不得再出现 B站 BV 示例
        douyin_text = cdp.eval("""(() => ({
            inputHint: document.getElementById('inputHint').textContent,
            label: document.getElementById('inputLabel').textContent,
            placeholder: document.getElementById('input').placeholder,
            pageSub: document.getElementById('pageSub').textContent,
            fields: [...document.querySelectorAll('#fieldList li')].length,
            bodyHasBVExample: document.body.innerText.includes('BV1xx411c7mD'),
        }))()""")
        cdp.shot(os.path.join(SHOTS, "web-video-douyin.png"))
        # restore bilibili
        cdp.eval("""(() => {
            const s = document.getElementById('platform');
            s.value = 'bilibili';
            s.dispatchEvent(new Event('change'));
        })()""")
        cdp.pump(0.3)
        back = cdp.eval("""(() => ({
            placeholder: document.getElementById('input').placeholder,
            fields: [...document.querySelectorAll('#fieldList li')].length,
        }))()""")
        evidence["pages"]["video_interaction"] = {
            "danmaku_disabled_before": before,
            "danmaku_disabled_after_douyin": after,
            "hint": hint,
            "douyin_text": douyin_text,
            "restored_after_bilibili": back,
        }

        # ---- 2. /batch ----
        cdp.goto(BASE + "/batch", 1.2)
        evidence["pages"]["batch"] = {
            "title": cdp.eval("document.title"),
            "h1": cdp.eval("document.querySelector('h1').textContent"),
        }
        cdp.shot(os.path.join(SHOTS, "web-batch.png"))

        # ---- 3. /tasks (synthetic tasks rendered by real JS) ----
        cdp.goto(BASE + "/tasks", 2.0)
        cdp.pump(2.0)
        tasks_info = cdp.eval("""(() => {
            const cards = [...document.querySelectorAll('#list .task')];
            return {
              count: cards.length,
              names: cards.map(c => c.querySelector('.t-name').textContent),
              badges: cards.map(c => c.querySelector('.badge').textContent),
              progress: cards.map(c => (c.querySelector('.progress i')||{}).style?.width || ''),
            };
        })()""")
        # 整页捕获：队列第 4 张卡在 900px 视口下会落到视口外
        cdp.shot(os.path.join(SHOTS, "web-tasks.png"), full=True)
        evidence["pages"]["tasks"] = tasks_info

        # real in-page interaction: pause auto refresh, then click refresh
        cdp.eval("document.getElementById('toggle').click()")
        cdp.pump(0.3)
        toggle_text = cdp.eval("document.getElementById('toggle').textContent")
        cdp.eval("document.getElementById('refresh').click()")
        cdp.pump(0.8)
        evidence["pages"]["tasks_interaction"] = {"toggle_text_after_click": toggle_text}

        # ---- 4. /export (synthetic completed tasks) ----
        cdp.goto(BASE + "/export", 1.5)
        cdp.pump(1.0)
        export_info = cdp.eval("""(() => {
            const rows = [...document.querySelectorAll('#list .task')];
            return {
              count: rows.length,
              titles: rows.map(r => (r.querySelector('.t-title-lg')||{}).textContent || ''),
              authors: rows.map(r => (r.querySelector('.t-author-lg')||{}).textContent || ''),
              formats: rows.map(r => r.querySelector('.exp-fmt') ? r.querySelector('.exp-fmt').value : ''),
              subs: rows.map(r => r.querySelector('.exp-sub') ? r.querySelector('.exp-sub').value : ''),
            };
        })()""")
        cdp.shot(os.path.join(SHOTS, "web-export.png"))
        evidence["pages"]["export"] = export_info

        # 按钮文字实际占几行（nowrap 修复的回归度量）
        evidence["export_button_lines"] = cdp.eval("""(() => {
            const btns = [...document.querySelectorAll('#list .task .btn')];
            const textLines = b => {
              const range = document.createRange();
              range.selectNodeContents(b);
              return [...range.getClientRects()].filter(r => r.height > 1).length;
            };
            return btns.map(b => ({text: b.textContent.trim(),
              whiteSpace: getComputedStyle(b).whiteSpace, textLines: textLines(b)}));
        })()""")

        # ---- 5. real export route via fetch inside the page (synthetic task) ----
        export_check = cdp.eval("""(async () => {
            const r = await fetch('/api/export/demo1a2b3c4d5?format=csv&sub=danmaku');
            const disp = r.headers.get('Content-Disposition') || '';
            const ct = r.headers.get('Content-Type') || '';
            const body = await r.text();
            return {status: r.status, disposition: disp, contentType: ct,
                    bytes: body.length, head: body.slice(0, 90)};
        })()""", await_promise=True)
        evidence["export_route"] = export_check

        # ---- 5b. real download via the page's own button (CDP download capture) ----
        cdp.send("Page.setDownloadBehavior",
                 {"behavior": "allow", "downloadPath": DOWNLOADS})
        for fn in os.listdir(DOWNLOADS):
            os.remove(os.path.join(DOWNLOADS, fn))
        dl_info = []
        for fmt in ("csv", "json"):
            before_files = set(os.listdir(DOWNLOADS))
            cdp.eval("""(fmt => {
                const sel = document.querySelector('.exp-fmt[data-id="demo1a2b3c4d5"]');
                sel.value = fmt;
                sel.closest('.task').querySelector('button.btn.sm').click();
            })""" + "('%s')" % fmt)
            cdp.pump(3.0)
            for name in sorted(set(os.listdir(DOWNLOADS)) - before_files):
                fp = os.path.join(DOWNLOADS, name)
                with open(fp, "rb") as fh:
                    head = fh.read(3)
                    fh.seek(0)
                    body = fh.read()
                dl_info.append({"file": name, "bytes": os.path.getsize(fp),
                                "has_utf8_bom": head == b"\xef\xbb\xbf",
                                "lines": len(body.decode("utf-8-sig", "replace").splitlines())})
        evidence["download_via_button"] = dl_info

        # ---- 6. external request probe: try to load a CDN URL, expect block ----
        probe = cdp.eval("""(async () => {
            try {
                await fetch('https://cdn.jsdelivr.net/npm/vue@3/dist/vue.global.js', {mode:'no-cors'});
                return 'unexpected-success';
            } catch (e) { return 'blocked: ' + e.message; }
        })()""", await_promise=True)
        evidence["external_probe"] = probe

        # resource entries actually used by the pages
        evidence["resource_entries"] = cdp.eval(
            "performance.getEntriesByType('resource').map(e => e.name)")

        evidence["blocked_requests"] = sorted(set(cdp.blocked))
        evidence["allowed_count"] = len(cdp.allowed)
        evidence["allowed_hosts"] = sorted({
            urllib.parse.urlparse(u).hostname for u in cdp.allowed})

        with open(os.path.join(EVID, "browser-evidence.json"), "w", encoding="utf-8") as fh:
            json.dump(evidence, fh, ensure_ascii=False, indent=2)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(json.dumps(evidence, ensure_ascii=False, indent=2)[:5000])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
