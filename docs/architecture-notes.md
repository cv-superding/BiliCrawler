# 架构图证据说明与本地差异

本页配合 `docs/assets/architecture.svg`（README 内嵌）与
`docs/assets/architecture-interactive.html`（下载后本地打开）使用，记录架构图**引用的是哪一份代码**，
以及架构图**基线提交**之后追加的安全加固与它的差别。

## 1. 架构图钉住的版本

| 项 | 值 |
| --- | --- |
| 仓库 | `https://github.com/cv-superding/BiliCrawler` |
| 基线提交 | `2b022cb8496866ae4e5d34b9048da50a60c3aa1b` |
| 提交说明 | `docs: 完善README，同步代码现状`（2026-08-17） |
| Archify 校验 | `repositoryReferences.status = verified`，21 条源码引用全部按该提交的字节核验 |
| 生成方式 | Archify 技能生成；交付产物已复制到 `docs/assets/`，校验回执留在本地工作目录（不随仓库发布） |

架构图里的每个模块与连线都能在**该提交**的代码里查到（例如 `bili_crawler/web/app.py` 的路由注册、
`bili_crawler/web/task_manager.py` 的线程派发、`bili_crawler/utils/http.py` 的请求/重试）。
图是 `2b022cb` 的基线快照，**不代表当前分支的完整架构**：基线之后新增的安全加固没有画进图里。

## 2. 基线提交之后的差异

以下文件在 `2b022cb` 之后被修改或新增，因此：

- 它们**不在**架构图的主图中；
- 下面的 SHA-256 是对应文件内容的摘要，用于确认"这些改动确实存在"；具体版本以发布提交为准。

### 2.1 已修改文件（HEAD 摘要 → 工作区摘要）

| 文件 | HEAD SHA-256 | 工作区 SHA-256 |
| --- | --- | --- |
| `bili_crawler/crawlers/base.py` | `4a8af9ca150cc81b9bab6e400e930e814ee9a54d2e9657dac0733fbae2d63966` | `e57658db304aaa712625744705c21974763d0b6b638f7a1b59422148323f2c56` |
| `bili_crawler/crawlers/batch.py` | `8ec626f5e337932fd4c47dc746079ef2ffb0dcd255f838373346302852b56b04` | `6df31f46fce3658a6133d0c1b0ecaf86a4681fa753462d1ad88e03b62789875c` |
| `bili_crawler/crawlers/comment.py` | `d07ea66b78827398efd7796f0b3b21275f365504508e683778c0ea0c743a3636` | `d7a8b7272559516b477df19785370611458d53f3ec6c7bcb70ce3134341c5de8` |
| `bili_crawler/crawlers/danmaku.py` | `cc4b623e6d200a1a35a341900147709a69706cfab66e501c5ec3f2b51976ad3a` | `b23be16b4b87b5b04ecebe23d6248eec800341ad2adf258a468bee8ab7bd1e82` |
| `bili_crawler/crawlers/douyin.py` | `fe174261dc83644768fa8862c57b6a8258630f3916d0fed8e65ed97dacec4cf9` | `fbfde58b55b0b933f7a9cbfd88e6ddbc25a1c34f20fc8da1d433a1d52e39d80c` |
| `bili_crawler/exporters/csv_exporter.py` | `b9428e46f0f5c4961927e6acd2d2f5778bc6d4f7bff0a69b4f97dff22f918c64` | `bc14454188088842d17a4c2d9bf19b3680a4b4d7eb4447e954a0645366fe0eb6` |
| `bili_crawler/exporters/json_exporter.py` | `59f3228b900b47a0a63eb9a7ad9bd5b3b518b93dd90fa2bff299d80dbf273680` | `11de335e9eca5690b9eb04c8230e2c312667cd935ec5545138a9f882084831b0` |
| `bili_crawler/utils/anti_crawl.py` | `22496c819bf8b4e4688eecccd307c5ef48aa225412d35bf4b8727edc29c8eec3` | `70d2fa2402b7445f3629cee1c36d37482a58c8f602f790e967a24ce9dcc91887` |
| `bili_crawler/utils/douyin_parse.py` | `fcd4c1b04b82633a0c0f7bf2e40e072d01cc2298e65513518a582adfc87fb332` | `7f06865bcf4de839b2d5bcea9fe674a6fd41e67bfe0fe639acf6867dedb4fb85` |
| `bili_crawler/utils/exceptions.py` | `9d3c7276224d7d974732665c1225ef5f3c7d96daf68be51ff32b9a8fde1d0d0f` | `ee69a01dd9462c71c75ca14735eb4933e841db4627ff4bbda70e2a0c6e98e831` |
| `bili_crawler/utils/http.py` | `72afd6a3ebf254bc289e0a6dfc22f3fa935b8d3e3472b092b6ac0eb3fb2ab18e` | `c8fa0b3000a5e879eaa71acb5f4dda0f2dc69804ed78443673ff18dfec809050` |
| `bili_crawler/web/app.py` | `873e0d7b94c8e057749022f98527a1289231f5865320fd703bb0bd585d692199` | `e44427c119c645fab2985c034b8261867517c57c160d5d3a7169576a32244507` |
| `bili_crawler/web/task_manager.py` | `2f0b9fbfba9dabb89f37bd32184a21c1e55b5d400765bf6f6c31d0343c963ed7` | `3d1c61864c011e3f83cbdab1635d66c5842b97c37b8b4e2dd74fb9016abd3189` |

### 2.2 新增文件（不在 `2b022cb` 中）

| 文件 | 工作区 SHA-256 | 作用 |
| --- | --- | --- |
| `bili_crawler/utils/paths.py` | `7996cf6b0e0ae53997dff9505d8141399079f54ae893be7c363ebb509585f67f` | 任务 ID 白名单、可信根目录边界校验（`ensure_within_root` / `join_within_root`） |
| `bili_crawler/utils/atomic_io.py` | `920ff2943bc12573fda6b313309b49eabf96b02e6ede245c2ff593ae961f26c7` | 原子写文本文件，读者不会看到半截 JSON |
| `tests/conftest.py`、`tests/test_*.py` | — | 离线单元测试（不联网、不读真实 Cookie） |
| `.github/workflows/ci.yml` | — | 只读 CI：`main` 推送 / PR / 手动触发时跑离线测试（Python 3.9、3.13），不部署不发布 |

这些改动带来的行为差异（相对 `2b022cb`）：

1. **导出/删除路径**：`TaskManager.export` / `delete_task` / `_load_raw` 在拼路径前做片段校验与根目录边界复核；
2. **原始结果写入**：`_save_raw` / `_persist` 改为原子替换；
3. **Retry-After**：`HTTPClient` 在 412/429 时把服务器 `Retry-After` 作为等待下限，超过安全上限直接抛 `RetryAfterTooLongError`；
4. **取消传播**：等待期间分片睡眠并响应暂停/取消，取消后不再发起下一次重试；
5. **导出结构校验**：原始 JSON 的顶层 `kind`、记录数组元素类型在读取时校验。

## 3. 架构图产物与校验回执

| 文件 | SHA-256 |
| --- | --- |
| `docs/assets/architecture.svg`（README 内嵌，深色主题） | `c6475c8fb270ffdd16abfcc5130c41a6957372f1406e8d8655a894fd07d974a8` |
| `docs/assets/architecture-light.svg`（浅色主题导出） | `97f760c7d9031608cf9bee03e7ecaedb588961ada32dc419b2fc47c8e066cae1` |
| `docs/assets/architecture-dark.svg`（深色主题导出） | `5b2cdc9267053f5aba0da14c19dd35a08220e8e46915188c489325102e9c76ee` |
| `docs/assets/architecture-interactive.html`（交互版） | `abeb204474798b93b0a1cedd8df54b4b01c528e9d755564ec8de1b1d51450809` |
| `docs/assets/banner-bilicrawler.png`（AI 生成 banner） | `3e7916b65a5247f094a00bf008503caf0f79937a63edc6a7f0a686406816face` |

Archify 校验回执（`finalize` 全部门禁通过；回执文件为本地生成记录，不随仓库发布）：

> ⚠️ 同一工作目录里还留有**更早一轮**的回执（顶层 `bilicrawler-architecture.finalize*.json`，
> candidate `b2380b1d…` / HTML `f336dca3…`，981116 B），它对应的是已被替换的旧候选，
> **不是**本仓库发布素材的回执。**最终有效回执是 `review-3/` 下那一份**：
> candidate `342c4c3a…`、HTML `abeb2044…`、977060 B，与 `docs/assets/` 逐字节一致。

- 候选文件：`candidate.json`（SHA-256 `342c4c3a302a54eacbccdeec80459ee75061fe1fb4e1f5a84a898fa860b9fc23`）
- 交付 HTML：`bilicrawler-architecture.html`（SHA-256 `abeb204474798b93b0a1cedd8df54b4b01c528e9d755564ec8de1b1d51450809`，
  与 `docs/assets/architecture-interactive.html` 字节一致）
- 有效回执：`.archify/architecture-bilicrawler-20261204-205009/review-3/`（`status: pass`，四项门禁 pass）
- `validate` / `deliver` / `check` / `browser-check` 四项均为 pass；
- `repositoryReferences`：`verified`，钉住 `2b022cb8496866ae4e5d34b9048da50a60c3aa1b`，共 21 处引用；
- 机器建议仍标记 `inspect-route-readability`（9 处连线交叉）。**没有做视觉层面的目视验收**
  （图像理解服务返回 401），只做了自动几何与浏览器渲染度量，因此不声称"已看过图"。

自动几何检查（`docs/demo/evidence/svg-dom-check.json`）：把 SVG **强制设为 980px 宽**后测量，
三份均为 56 个文本节点、最小字号 8.4px、**无文本越出画布、无文本互相重叠**。
这是 DOM 度量，不等于审美或可读性的最终判断。

> 注意两者口径不同：上表把 SVG 强制拉到 980px，而下节按 GitHub 真实的
> `max-width: 100%` 规则测量（980px 视口下图片实际只有 916px 宽），因此有效字号更低（7.35px）。
> 以**下节**的真实显示宽度数据为准。

浏览器渲染度量（无头 Chrome 157，按 GitHub 的 `img { max-width: 100%; height: auto }`
规则在真实显示宽度下重测，非 loopback 请求全部阻断）：

| README 显示宽度 | SVG 实际渲染宽度 | 缩放 | 最小有效字号 | 有效字号 < 8px 的文本数 | 文本越界 |
| --- | --- | --- | --- | --- | --- |
| 1280（内容区 1012） | 1012px | 0.967 | 8.12px | 0 | 0 |
| 980 | 916px | 0.875 | 7.35px | 8 | 0 |
| 768 | 704px | 0.672 | 5.65px | 40 | 0 |
| 375（手机） | 311px | 0.297 | ≈2.5px | 全部 | 0 |

结论：桌面宽度可读；**768px 及以下的窄屏上主图文字会明显偏小**，手机宽度基本不可读。
这是固定尺寸 SVG 在窄容器里的固有限制，交互版（本地打开）可缩放，故不为此推翻架构图。

## 4. 截图与架构图的离线约束

- README 里的 5 张界面截图来自**真实 Flask 应用**（项目自带模板、路由、静态资源），
  只是数据目录指向隔离的合成演示数据；浏览器层禁用了除 `127.0.0.1` 外的所有请求（含 CDN、字体、图片）。
- 合成数据全部是"示例用户 / 合成演示"字样，不含任何真实账号、Cookie、UID 或平台数据。
- 架构图与截图生成过程中**没有向 B站 / 抖音发起任何请求**；产品运行时的平台请求属于其正常采集用途。

复现方法与具体命令见 [`docs/demo/README.md`](demo/README.md)（演示脚本属于文档工具，不参与采集逻辑）。
