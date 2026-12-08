# 架构图证据说明

本页配合 `docs/assets/architecture.svg`（README 内嵌）与
`docs/assets/architecture-interactive.html`（下载后本地打开）使用，记录架构图**引用的是哪一份代码**、
**生成与校验回执**，以及**真实显示宽度下的可读性度量**。

## 1. 架构图钉住的版本

| 项 | 值 |
| --- | --- |
| 仓库 | `https://github.com/cv-superding/BiliCrawler` |
| 基线提交 | `d0c261fe1f45940d1fb29505f244328e013c505e` |
| 提交说明 | `fix: 修复导出按钮断字、抖音态文案混用与任务队列截图裁切`（2026-12-08） |
| Archify 校验 | `repositoryReferences.status = verified`，28 条源码引用全部按该提交的字节核验 |
| 生成方式 | Archify 技能生成；交付产物已复制到 `docs/assets/`，校验回执留在本地工作目录（不随仓库发布） |

图里共 **16 个组件、21 条连线、1 个区域边界**，每个组件与连线都能在**该提交**的代码里查到
（例如 `bili_crawler/web/app.py` 的路由注册、`bili_crawler/web/task_manager.py` 的线程派发、
`bili_crawler/utils/http.py` 的请求/重试、`bili_crawler/utils/paths.py` 的路径校验）。

> 与旧图的关系：上一版架构图钉在 `2b022cb`，当时明确标注「基线之后的安全加固不在图内」。
> 本轮**不再使用基线快照**，而是按已提交的加固源码重绘：新增「路径与原子写」节点
> （`utils/paths.py` 29–94、`utils/atomic_io.py` 68–118），并新增
> 「TaskManager → 校验路径」「导出层 → 原子写」两条 security 连线。
> 旧图关于「加固不在图内」的说明已从 README 与本文删除。

## 2. 本轮画进图里的加固位置

| 位置 | 源码 | 图中表达 |
| --- | --- | --- |
| 路径校验 | `bili_crawler/utils/paths.py` | 节点「路径与原子写」+ 连线「校验路径」（security） |
| 原子写 | `bili_crawler/utils/atomic_io.py` | 同一节点 + 连线「原子写」（security） |
| Retry-After / 限速 | `bili_crawler/utils/http.py`、`utils/anti_crawl.py` | 节点「HTTPClient」「限速与退避」+ 说明卡「本轮加固的代码位置」 |
| 取消传播 | `bili_crawler/crawlers/*`、`web/task_manager.py` | 节点「采集器层」「TaskManager」+ 同一说明卡 |

行为差异（相对 `2b022cb`）：

1. **导出/删除路径**：`TaskManager.export` / `delete_task` / `_load_raw` 在拼路径前做片段校验与根目录边界复核；
2. **原始结果写入**：`_save_raw` / `_persist` 改为原子替换（临时文件 + `os.replace`）；
3. **Retry-After**：`HTTPClient` 在 412/429 时把服务器 `Retry-After` 作为等待下限，超过安全上限直接抛 `RetryAfterTooLongError`；
4. **取消传播**：等待期间分片睡眠并响应暂停/取消，取消后不再发起下一次重试；
5. **导出结构校验**：原始 JSON 的顶层 `kind`、记录数组元素类型在读取时校验。

## 3. 架构图产物与校验回执

| 文件 | SHA-256 |
| --- | --- |
| `docs/assets/architecture.svg`（README 内嵌，跟随主题） | `966fe23255abf93955037903c46c879fa154cf3a52a8b5907a546d29aedc739e` |
| `docs/assets/architecture-light.svg`（浅色主题导出） | `f6bfa104075ce7938407b032a62877f059911eb4009ada8a1cef79f5788e027e` |
| `docs/assets/architecture-dark.svg`（深色主题导出） | `1b62e42b66876947c643aa7791345dcc52b379023604044543afbdf7bf81af11` |
| `docs/assets/architecture-interactive.html`（交互版） | `a6825ca0b8a6d105809189454719d2fd187744406ce546b214a4f34b9802cfba` |
| `docs/assets/banner-bilicrawler.png`（AI 生成 banner） | `3e7916b65a5247f094a00bf008503caf0f79937a63edc6a7f0a686406816face` |

Archify 校验回执（`finalize` 全部门禁通过；回执文件为本地生成记录，不随仓库发布）：

- 工作目录：`.archify/architecture-bilicrawler-20261208-223315/`
- 候选文件：`candidate.json`（SHA-256 `99f2d4d53a327e5e448936b2ce2313512a589e9adbd7d0a1f8a0b9daba4aa0a6`，11611 B）
- 交付 HTML：`bilicrawler-architecture.html`（SHA-256 `a6825ca0b8a6d105809189454719d2fd187744406ce546b214a4f34b9802cfba`，987736 B，
  与 `docs/assets/architecture-interactive.html` 字节一致）
- 有效回执：`review-2/bilicrawler-architecture.finalize-summary.json`（`status: pass`）
- `validate` / `deliver` / `check` / `browser-check` 四项均为 pass，`diagnostics` 为空
- `repositoryReferences`：`verified`，钉住 `d0c261fe1f45940d1fb29505f244328e013c505e`，共 28 处引用
- 自动组合度量：`properCrossings: 0`、`resolvedCrossovers: 5`、`minLabelRouteClearance: 6.4`、
  `minProjectedNodeTextPx: 7.96`、`desktopReadabilityIssues: 0`
- 机器建议仍标记 `inspect-route-readability`（5 处连线交叉，旧版为 9 处）。这些交叉已在下述原生渲染中实际查看。

### 3.1 原生渲染复核（本轮实际执行）

用无头 Chrome 157 以 `file://` 打开本地产物，非 loopback 请求全部阻断（`blocked_requests` 为空数组，
因为 SVG 内没有外部资源引用）：

- 三份 SVG 在 README 宽度（948px 容器）下渲染为 **948×1031**（原始 viewBox 1052×1144）；
- 交互 HTML 默认浅色（`prefers-color-scheme`），真实点击主题按钮后变深色，两种状态各截图；
- 交互控件真实点击记录：缩放 100% → 150% → 重置 100% → 75%；预设菜单打开并应用 `blueprint` 后还原 `classic`；
  导出菜单打开，列出 7 种格式（png / jpeg / webp / svg / svg-light / svg-dark / webm）；
- 节点点击后「语义护照」面板可见，显示已验证来源 `cv-superding/BiliCrawler @ d0c261f`（`app.py` 40–58）。

三份 SVG 与浅/深交互截图均已用原生图片输入逐张查看：
文字无越界、无重叠；深色主题的次要文字（节点子标签、连线标签）在深色底上可读，
未使用 `--text-dim`（旧图在深色下偏暗的来源）。

## 4. 真实显示宽度下的有效字号

README 内嵌写法是 `<img src="docs/assets/architecture.svg" width="980">`，GitHub 同时应用
`img { max-width: 100%; height: auto }`。因此实际嵌入宽度受**两重约束**：

```
嵌入宽度 = min(正文区宽度, img 的 width 属性 980px)
缩放     = 嵌入宽度 / 图像 viewBox 宽度 1052
有效字号 = 图内 font-size × 缩放
```

即：正文区比 980px 宽时，图片仍被显式 `width="980"` 限制在 980px；
正文区比 980px 窄时，`max-width: 100%` 才让它继续缩小。
**不能把图像固有宽度（1052px）或浏览器视口宽度当作实际嵌入宽度。**

图内最小 `font-size` 为 **9.0px**（viewBox 坐标）：

| README 视口宽度 | 正文区宽度 | SVG 实际渲染宽度 | 缩放 | 最小有效字号 |
| --- | --- | --- | --- | --- |
| 1280 | 1012px | 980px | 0.932 | 8.38px |
| 980 | 916px | 916px | 0.871 | 7.84px |
| 768 | 704px | 704px | 0.669 | 6.02px |
| 375（手机） | 311px | 311px | 0.296 | 2.66px |

对比旧图（1047×1168，最小字号 8.4px），按同一 980px 嵌入条件计算：
旧图 8.4 × 980 / 1047 = 7.86px，新图 9.0 × 980 / 1052 = 8.38px；
980 视口正文区 916px 时，旧图 7.35px、新图 7.84px（两侧都按 916px 嵌入计算，口径一致）。

结论不变：桌面宽度可读；**768px 及以下的窄屏主图文字会明显偏小**，手机宽度基本不可读。
这是固定尺寸 SVG 在窄容器里的固有限制，交互版（本地打开）可缩放，故不为此推翻架构图。

> 口径说明：Archify `browser-check` 在 1440/1600/1920 视口下报告 `minimumProjectedNodeTextPx = 7.50`，
> 2048 视口下为 8.31；它按阅读器容器 960px（图实际 877px）计算，比上表更保守。
> 上表按 README 的真实嵌入宽度（正文区与 `width="980"` 取较小者）计算，两者结论一致：桌面可读、窄屏偏小。

## 5. 截图与架构图的离线约束

- README 里的 5 张界面截图来自**真实 Flask 应用**（项目自带模板、路由、静态资源），
  只是数据目录指向隔离的合成演示数据；浏览器层禁用了除 `127.0.0.1` 外的所有请求（含 CDN、字体、图片）。
- 合成数据全部是"示例用户 / 合成演示"字样，不含任何真实账号、Cookie、UID 或平台数据。
- 架构图与截图生成过程中**没有向 B站 / 抖音发起任何请求**；产品运行时的平台请求属于其正常采集用途。
- 本轮额外验证了**真实下载落盘**：通过页面按钮下载合成任务的 CSV / JSON，
  文件 4713 B / 21101 B、均带 UTF-8 BOM、CSV 43 行、JSON 884 行。

复现方法与具体命令见 [`docs/demo/README.md`](demo/README.md)（演示脚本属于文档工具，不参与采集逻辑）。
