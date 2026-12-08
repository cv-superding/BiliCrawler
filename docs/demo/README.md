# README 截图的可复现流程（离线、隔离）

本目录的脚本只用于**复现 README 中的界面截图与离线交互验证**，不属于产品代码，也不参与采集逻辑。
所有数据目录、浏览器 profile、下载与日志都写在本目录下，不触碰仓库的 `data/`、`config.yaml` 或真实 Cookie。

## 前置

- Python 3.9+，仓库自带依赖（`flask` / `requests` / `pyyaml`）已安装；
- 本机有 Chrome（脚本默认读取 `C:\Program Files\Google\Chrome\Application\chrome.exe`）；
- 全局 Python 装有 `websocket-client`（截图脚本与 SVG 检查脚本需要，可选；`Pillow` 仅在自行做尺寸校验时需要）。

## 步骤

```bash
# 1) 注入合成演示任务（只写 docs/demo/data）
python -B docs/demo/seed_demo_data.py

# 2) 用隔离配置启动真实 Flask 应用（127.0.0.1:18765，Cookie 为空）
#    需要装有 flask/requests/pyyaml 的 Python（例如仓库的 .venv）
.venv/Scripts/python.exe -B docs/demo/serve_demo.py

# 3) 另一个终端：headless Chrome + CDP 截图与真实交互验证
#    浏览器层屏蔽除 127.0.0.1 外的所有请求
python -B docs/demo/cdp_shots.py

# 4) 可选：架构 SVG 的自动几何检查（在 980px 显示宽度下测量文字溢出/重叠）
python -B docs/demo/svg_dom_check.py
```

## 产物

- `docs/demo/shots/*.png`：真实页面截图（README 里引用的是复制到 `docs/assets/` 的版本）；
- `docs/demo/evidence/browser-evidence.json`：页面标题、任务徽章、导出下载、外网请求被拦截等自动证据；
- `docs/demo/evidence/svg-dom-check.json`：架构 SVG 的文字数量、最小字号、越界与重叠计数；
- `docs/demo/evidence/pytest.log`：一次离线测试运行的原始输出（当前为 180 passed, 4 skipped）。

上述生成物都在 `docs/demo/.gitignore` 中排除，需要时按脚本重新生成。

## 隔离措施

| 项 | 做法 |
| --- | --- |
| 配置 | `docs/demo/config.demo.yaml`，`cookie.session` / `cookie.douyin` 为空 |
| 数据 | `docs/demo/data/{results,exports,state}`，全部由 `seed_demo_data.py` 生成 |
| 监听 | `127.0.0.1:18765`，不对外暴露 |
| 外网 | Chrome 启动参数 `--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1` + CDP `Fetch` 拦截，非 loopback 请求一律失败 |
| 真实请求 | 全程不提交采集任务、不访问 B站 / 抖音接口、不读取真实 Cookie |

## 已知限制

- 截图脚本使用 `--force-device-scale-factor=2`，普通页面 PNG 为 2880×1800；
  任务队列页使用整页捕获（`captureBeyondViewport`），本轮为 2880×2032，4 张卡完整入画；
- 自动验证覆盖：页面标题/主标题、平台切换禁用弹幕 chip 与整组文案替换（含 `bodyHasBVExample`）、
  切回 B站后的文案还原、任务徽章与进度、导出按钮 `textLines`、CSV/JSON 真实下载（字节数 / BOM / 行数）、
  `Content-Disposition`、外网请求被拦截；
- 视觉层面的像素级复核（是否美观、是否有裁切）仍需人工看图，自动化脚本不做此类判断；
- 本轮（2026-12-08，源码 `d0c261f`）重新生成后，`docs/demo/shots/*.png` 与 `docs/assets/screenshot-*.png`
  逐字节一致，说明 README 截图确实来自当前工作区代码，且可复现。
