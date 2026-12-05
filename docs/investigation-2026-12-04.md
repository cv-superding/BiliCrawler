# BiliCrawler 只读调查与开源对标（第一阶段）

- 调查日期：2026-12-04
- 仓库：https://github.com/cv-superding/BiliCrawler （GitHub ID 1306394937，公开、非 fork、Apache-2.0）
- 本地路径：`F:\Code\Orca-Projects\Bots-WorkSpace\xiao-git\BiliCrawler`
- 状态：**只读调查，未修改任何项目源码，未 commit / push / 建 PR / 改远端设置**

---

## 一、仓库与基线

| 项 | 值 |
| --- | --- |
| HEAD | `2b022cb8496866ae4e5d34b9048da50a60c3aa1b` |
| 提交 | `docs: 完善README，同步代码现状`（2026-08-17 03:17:51 +0800） |
| 分支 | `main`（仅此一条） |
| `git status` | 干净，无原有未提交变更 |
| 提交历史 | 4 次：initial → Docker 部署 → 修复 9 处 bug → README 同步 |
| 语言 | Python（3.9+，实测 3.13.5） |
| 规模 | 36 个 `.py`，3617 行 |
| 许可证 | Apache-2.0 |
| 远端 | `origin https://github.com/cv-superding/BiliCrawler.git` |

### 依赖（全部为轻量成熟库，无重依赖）

`requests>=2.31`、`pyyaml>=6.0`、`flask>=3.0`、`werkzeug>=3.0`；dev 仅 `pytest>=7.0`。
弹幕 protobuf 解析、WBI 签名、X-Bogus 签名均为**零依赖手写实现**。

### 架构（四层 + 两个横切层）

```
crawlers/  danmaku.py comment.py batch.py douyin.py base.py(钩子)
models/    danmaku.py comment.py douyin_comment.py task.py
exporters/ json_exporter.py csv_exporter.py base.py
web/       app.py(Flask 4 页 + REST) task_manager.py(调度/暂停/取消/落盘)
utils/     http.py anti_crawl.py wbi.py protobuf.py parse.py douyin_sign.py ...
config/    settings.py(YAML 加载 + 路径锚定 + 环境变量覆盖)
```

核心解耦点：`crawlers/base.py` 的 `CrawlHooks`（`on_progress` / `on_log` / `should_stop` / `on_pause`）让同一套采集器既能跑 Web 任务队列也能跑 CLI。这个设计是干净的。

### 现有功能边界

| 能力 | 实现 | 边界 |
| --- | --- | --- |
| B站弹幕 | `x/v2/dm/web/seg.so` protobuf，`x/v1/dm/list.so` XML 兜底 | 段数按 `ceil(时长/360)+1` **推算**，非接口权威值 |
| B站评论 | `x/v2/reply/wbi/main`（WBI 签名）+ `x/v2/reply/reply` 二级回复 | 三级以上回复被并入二级，`parent` 用接口原值 |
| B站批量 | space / favorites / collection / channel 四类来源 | 单来源最多翻 200 页 |
| 断点续爬 | `data/state/<md5>.json` 记录已采 BV | 仅批量任务 |
| 抖音评论 | `comment/list/` + `comment/list/reply/`，X-Bogus 签名 | 抖音无弹幕概念 |
| 抖音批量 | 用户主页遍历 | 串行（`concurrency` 参数为预留） |
| Web 面板 | 4 页 + 暂停/恢复/取消/导出 | 任务元信息落 `data/state/tasks.json` |
| 导出 | JSON（UTF-8 BOM）/ CSV（utf-8-sig） | 评论表头中文，弹幕走中文映射 |

### 工程化现状

- **无 CI**（无 `.github/`），无 `conftest.py`，`pyproject.toml` 无 `[tool.pytest.ini_options]`。
- 测试是**两个独立脚本**，不是 pytest 用例：
  - `tests/smoke.py`：protobuf 编解码、URL 解析、模型 `to_dict`、导出 BOM、包导入（5 组）
  - `tests/douyin_smoke.py`：X-Bogus 确定性/格式/变化性、输入解析、模型、mock HTTP 采集器（24 项断言）
- Dockerfile + docker-compose（`BILI_WEB_HOST=0.0.0.0`，5000 端口）。
- `config.example.yaml` 注释详实，包含风控冷却、代理、UA 池等参数。

---

## 二、可重复的离线基线（实测结果）

环境：项目内 `.venv`（Python 3.13.5，`requests 2.34.2` / `PyYAML 6.0.4` / `Flask 3.1.3` / `Werkzeug 3.1.9` / `pytest 9.2.0`）。`.venv` 与 `.pytest_cache` 均被 `.gitignore` 覆盖，未进入版本控制。

| 命令 | 结果 |
| --- | --- |
| `python tests/smoke.py` | **全部通过**（含 `import web.app (Flask)`） |
| `python tests/douyin_smoke.py` | **全部通过**（24 项） |
| `pytest tests/smoke.py` | **5 passed** |
| `pytest tests/` | **collected 0 items**（见问题 6） |
| 系统 Python（无 flask）跑 smoke.py | 1 项 FAIL：`No module named 'flask'`，其余通过 |

补充只读验证（均不联网、不落盘到仓库）：

- **WBI 置换表**：用官方测试向量 `img_key+sub_key` → `mixin_key`，实测得到 `ea1db124af3c7062474693fa704f4ff8`，与 `bilibili-API-collect` 文档一致。**通过**。
- **Flask 应用离线启动**（test_client）：`/video` `/batch` `/tasks` `/export` 均 200；`/api/tasks` 返回 `{"ok":true,"tasks":[]}`；空输入与"抖音+弹幕"均正确返回 400。
- **protobuf 段数可行性**：手工构造 `DmWebViewReply{field4: DmSegConfig{pageSize=360, total=7}}`，用现有 `parse_protobuf` 直接解出 `total=7`。**说明改用权威段数无需新依赖**。

---

## 三、只读调查发现的问题（按严重度）

### 1. 导出接口路径穿越 —— 高（已实测复现）

`bili_crawler/web/app.py:225` `api_export(task_id)` → `task_manager.py:224 export()` → `_load_raw()` → `_raw_path()`：

```python
# task_manager.py:352
return os.path.join(raw_dir, f"{task_id}.json")
```

`task_id` 直接来自 URL 路径段，**无任何校验**。实测：

```
GET /api/export/..%5Csecret?format=json
→ 200 OK, Content-Disposition: attachment; filename=secret_comment.json
→ 返回了 raw_dir 之外的文件内容
```

同理 `export()` 的 `prefix = f"{task_id}_{sub or kind}"` 也用于**写**路径，构成越权写。

影响面取决于部署：默认 `127.0.0.1` 时仅本机；但 `docker-compose.yml` 设 `BILI_WEB_HOST=0.0.0.0` 会暴露到局域网。同时 `_load_raw` 未校验读到的是 dict，非预期结构会抛 `AttributeError` 变成 500 HTML（已实测）。

### 2. 限速下限静默漂移 —— 中（已实测量化）

`utils/anti_crawl.py:47` `adapt(False)` 每次成功请求把区间乘 `0.95`，地板硬编码 `0.3 / 0.6`，**完全不参考 `config.yaml` 的 `delay_min: 2.0`**：

| 连续成功请求 | 延迟区间 |
| --- | --- |
| 0（配置值） | [2.00, 4.00] s |
| 10 | [1.20, 2.39] s |
| 20 | [0.72, 1.43] s |
| **37** | **[0.30, 0.60] s**（触底） |

而 `config.example.yaml` 明确写着"B站评论接口对高频极敏感，建议 2~4 秒（参考成熟项目 BiliSpider），别贪快"。这是配置意图与运行时行为直接冲突，且**静默**——用户看不到日志提示。

### 3. JSON BOM 导致下游解析失败 —— 中

`exporters/json_exporter.py` 写 UTF-8 BOM。实测：

```python
json.load(open(p, encoding="utf-8"))   # → JSONDecodeError: Unexpected UTF-8 BOM
json.loads(raw_bytes)                  # → OK（bytes 路径能识别 BOM）
```

项目内部读的是 raw JSON（无 BOM），所以没炸；但**导出的 `.json` 交给任何按 `encoding="utf-8"` 打开的 Python 工具都会失败**。README 的理由是 Excel 兼容——这个理由成立，但需要在文档里写明"下游请用 `utf-8-sig`"。

### 4. 任务元信息持久化非原子 —— 中（已实测）

`task_manager.py:366` `_persist()` 直接 `open(path, "w")` 覆盖写。实测并发读 200 次中 **17 次**读到截断 JSON。虽然 `_load_persisted` 捕获 `JSONDecodeError` 后直接 `return`，但代价是**静默丢掉整个任务列表**。

### 5. 配置文件中的开关未接线 —— 低

以下键在源码中**零读取**（grep 计数 0），但 `config.example.yaml` 承诺其生效：

| 配置键 | 代码读取点 |
| --- | --- |
| `http.concurrency` | 0（Web 端硬编码默认 3，与配置注释"建议 1"相反） |
| `douyin.signer` | 0 |
| `douyin.with_a_bogus` | 0 |
| `douyin.a_bogus_worker` | 0 |
| `cookie.expire_days` | 0 |

`utils/exceptions.py` 定义了 `ConfigError` 但全项目无人使用。

### 6. pytest 无法收集现有测试 —— 低

`pytest tests/` → `collected 0 items`。原因是文件名 `smoke.py` / `douyin_smoke.py` 不匹配 pytest 默认的 `test_*.py` / `*_test.py`。必须显式 `pytest tests/smoke.py` 才能跑（5 passed）。CI 一旦按常规写 `pytest` 就会"绿灯空跑"。

### 7. 弹幕段数靠时长推算 —— 低 / 设计权衡

`crawlers/danmaku.py:105` `_seg_count(duration) = max(1, ceil(duration/360)) + 1`。权威值是 `x/v2/dm/web/view` 的 `DmWebViewReply.dm_sge.total`。源码注释说明了弃用该接口的原因（"现返回 protobuf 非 JSON"），但**实测现有 `parse_protobuf` 能直接解出该字段**，注释的假设已不成立。多请求 1 次/分P 换精确段数，是否值得需权衡。

### 8. 其他

- `utils/http.py:129` 处理 412/429 时不读 `Retry-After` 响应头，固定走指数退避。
- 无 CI、无类型检查、无 lint 配置。

---

## 四、开源对标（3 个，均真实同领域、活跃维护）

### ① Evil0ctal/Douyin_TikTok_Download_API

- 链接：https://github.com/Evil0ctal/Douyin_TikTok_Download_API
- ★21,712 / fork 3,015 ｜ **Apache-2.0** ｜ Python ｜ 最近推送 **2026-12-01** ｜ 未归档
- 同领域度：高（自托管抖音/B站/TikTok 数据采集 API，README 明确覆盖 B站评论）
- **与本项目已有渊源**：`utils/douyin_sign.py` 的 X-Bogus 即移植自该项目（源码已标注 Apache-2.0 + Contributor）。**许可证兼容**（Apache-2.0 → Apache-2.0）。
- 核心借鉴点（工程化，非功能）：
  - `tests/fixtures/<platform>/*.json` 存真实响应快照，单测跑 fixture，不联网。
  - `tests/contract/` 专测"平台是否变了"，且**明确声明不 gate merge**（理由写得很好：平台抖动导致的红叉会训练大家忽略红叉）。改为定时跑 + 连续两次失败告警。
  - 断言分两级：结构严格（字段齐全）+ 数值宽松（只验不变量，不验具体值）。

### ② HengXin666/BiLiBiLi_DanMu_Crawling

- 链接：https://github.com/HengXin666/BiLiBiLi_DanMu_Crawling
- ★113 / fork 13 ｜ **MIT** ｜ TypeScript ｜ 最近推送 **2026-11-28** ｜ 未归档（3.0 重构中，很活跃）
- 同领域度：**最高**（B站历史全弹幕 + 实时监听，与本项目弹幕模块直接对标）
- 核心借鉴点：
  - `packages/core/src/bili/proto.ts` 走 `dm/web/view` 拿权威分段数，而非按时长猜。
  - 2026-11-28 的提交 `fix(core): 遇到 HTTP 412 时换 UA 重试一次`——针对机房 IP 用浏览器 UA 被风控的实战经验。
  - CI（`.github/workflows/ci.yml`）只跑 `test + typecheck + build + docker build`，**不推送不部署**，仅 PR 与手动触发。
- 注意：TS 项目，**只借思路，不借代码**（语言栈不匹配，且移植成本高于收益）。

### ③ yutto-dev/yutto

- 链接：https://github.com/yutto-dev/yutto
- ★2,191 / fork 187 ｜ **GPL-3.0** ｜ Python ｜ 最近推送 **2026-12-02** ｜ 未归档
- 同领域度：中高（B站视频/弹幕下载器，`src/yutto/api/danmaku.py` 与本项目弹幕采集同源）
- 核心借鉴点：
  - `biliass` 的 `get_danmaku_meta_size(buffer)` 实现就是 `DmWebViewReply.dm_sge.total`，可作为"权威段数"的交叉验证参考。
  - 明确区分 `xml` 与 `protobuf` 两种弹幕源，并说明"未登录时 protobuf 弹幕会少非常多"——这条经验本项目目前没有（本项目无条件优先 protobuf）。
- ⚠️ **许可证是 GPL-3.0，本项目是 Apache-2.0。只能读思路，绝不可复制代码。**

### 已排除的候选（不为数量硬凑）

| 项目 | 排除理由 |
| --- | --- |
| Nemo2011/bilibili-api ★4,146 | **已归档**（archived=true），最后提交 2026-07-06 |
| SocialSisterYi/bilibili-API-collect ★20,103 | **已归档**，默认分支 `deprecated`；但仍是 WBI/接口规范的权威参考（本项目已对齐） |
| Ghauster/BilibiliCommentScraper ★487 | 最后提交 **2023-04**，两年多未维护 |
| 1dyer/bilibili-comment-crawler ★204 | **无 LICENSE**，仓库内直接放了 `bili_cookie.txt`，工程化差 |
| BACNext/BACNext ★205 | 只是 OpenAPI **文档**仓库，无实现代码 |
| sansan0/bilibili-comment-analyzer ★539 | 定位是"评论可视化分析"，与本项目"采集工具"定位不同 |

---

## 五、建议本轮 1—3 项兼容性增量（待审查批准后实施）

排序依据：收益 ÷ 集成成本，且**全部适配现有技术栈、不新增依赖、不破坏现有 API 形状**。

### P1 · 导出/落盘安全与原子性（建议本轮）

- **改动文件**
  - `bili_crawler/web/task_manager.py`：`_raw_path()` 与 `export()` 的 `prefix` 对 `task_id` 做白名单校验（`^[A-Za-z0-9_-]{1,64}$`）+ `os.path.realpath` 前缀校验；`_persist()` / `_save_raw()` 改"写临时文件 + `os.replace()`"。
  - `bili_crawler/web/app.py`：`api_export` 捕获 `AttributeError` 等结构异常，统一回 JSON 而非 500 HTML（与现有"任何异常均以 JSON 返回"的注释保持一致）。
- **收益**：堵住已实测的越权读/写；消除 17/200 的截断丢列表风险；补齐 app.py 自身的错误处理承诺。
- **成本**：低（约 30 行，纯标准库）。
- **风险**：低。不改变任何路由或返回结构；仅拒绝非法 task_id。
- **复用依据**：`tempfile` + `os.replace` 是 Python 标准库的原子替换通行做法，无需引入 `atomicwrites` 等依赖。

### P2 · 限速器尊重配置下限 + Retry-After（建议本轮）

- **改动文件**
  - `bili_crawler/utils/anti_crawl.py`：`RateLimiter` 构造时记下 `_floor_min` / `_floor_max`，`adapt(False)` 回落到该地板而非硬编码 `0.3/0.6`。
  - `bili_crawler/utils/http.py`：412/429 时若响应带 `Retry-After`，优先按其秒数休眠（仍受 `max_retries` 与取消/暂停钩子约束）。
- **收益**：让 `config.yaml` 的 `2~4 秒` 真正生效，直接降低风控概率；这也是 `config.example.yaml` 注释里的原始设计意图。
- **成本**：低（约 20 行）。
- **风险**：低。行为变化仅是"不再偷偷加速"，采集变慢但不改变正确性。
- **复用依据**：`Retry-After` 是 HTTP 标准头；HengXin666 项目对 412 的处理经验佐证了"风控需要更保守而非更快"。

### P3 · 测试基线可被 pytest 收集 + 最小 CI（建议本轮）

- **改动文件**
  - 新增 `tests/test_smoke.py`（把现有断言包装成 pytest 用例；或 `pyproject.toml` 加 `[tool.pytest.ini_options] python_files = ["test_*.py", "smoke.py", "*_smoke.py"]`）
  - 新增 `tests/fixtures/bilibili/`（放 2~3 个脱敏的评论/弹幕响应快照）
  - 新增 `.github/workflows/ci.yml`（`pip install -r requirements.txt pytest` → `pytest`，**不部署不发布**）
- **收益**：让现有 5+24 项断言进入标准入口，防止回归；CI 一旦按常规写 `pytest` 不再"绿灯空跑"。
- **成本**：中（要新增 CI 文件与 fixture）。
- **风险**：低。CI 只读不写，不影响现有使用。
- **复用依据**：Evil0ctal 的 `tests/fixtures/` 目录结构与"contract 不 gate merge"原则；HengXin666 的 CI 只 test+build。

### 明确排除（不建议本轮）

| 项 | 排除理由 |
| --- | --- |
| 改用 `dm/web/view` 权威段数 | 改动小（现有 parser 已能解），但**每个分P 多一次请求**，且必须真机验证；建议单列一轮，不在安全修复轮混入 |
| 接入 `bilibili-api` / `biliass` 等第三方库 | 现有手写实现已验证正确（WBI 测试向量通过），引入 GPL 库有许可证污染风险，且违背"零依赖"设计 |
| 抖音 `a_bogus` 真实现 | 需 Node.js + JSVMP 逆向，依赖重、长期维护成本高，且属于绕过平台校验的范畴，超出本项目定位 |
| 补 `http.concurrency` / `douyin.*` 配置接线 | 属"配置诚实性"修复，价值低于 P1-P3；可在 P3 之后单独处理 |

---

## 六、风险与未验证项

1. **所有联网行为均未验证**：真实 B站/抖音接口调用、风控响应、WBI 密钥获取、X-Bogus 是否仍被接受——本轮全部离线，一条线上请求都没发。
2. **路径穿越的实际危害取决于部署方式**：默认 `127.0.0.1` 时仅本机可触发；`docker-compose.yml` 的 `BILI_WEB_HOST=0.0.0.0` 会暴露到局域网，此时危害显著上升。
3. **未验证 Python 3.9 行为**（`pyproject.toml` 声明 `>=3.9`）；本轮在 3.13.5 上运行。代码用了 `str | None` 等 3.10+ 语法，但都带 `from __future__ import annotations`，理论上兼容——**未实测**。
4. **未验证 Windows 之外的路径穿越变体**（`..%5C` 是 Windows 分隔符；POSIX 下 `../` 同样适用，逻辑上成立但未跑）。
5. **未评估抖音 X-Bogus 实现是否已过期**——签名算法会随平台更新失效，离线测试只能证明"确定性"，不能证明"仍被接受"。
6. **Star 数与维护证据为 2026-12-04 快照**，后续会变。

---

## 七、目录、注册与远端状态

### 精确路径与 selector

| 项 | 值 |
| --- | --- |
| 代码目录 | `F:\Code\Orca-Projects\Bots-WorkSpace\xiao-git\BiliCrawler` |
| Orca project id | `github:cv-superding/bilicrawler` |
| Orca displayName | `BiliCrawler` |
| repo / setup id | `5a683330-d267-4755-b12c-85e0aee48bad` |
| host | `local` |
| git remote identity | `github.com/cv-superding/BiliCrawler`（remoteName `origin`） |

**导入过程说明**：先按指南用 `orca project setup-clone --destination "F:/Code/Orca-Projects/Bots-WorkSpace/xiao-git" --folder-name BiliCrawler`，克隆**成功落地**到目标路径，但注册步骤报 `runtime_error`：`Imported folder resolves to project "github:cv-superding/bilicrawler", not the selected project "github:cv-superding/BiliCrawler"`（大小写不一致）。随后用 `orca project setup-existing-folder --project github:cv-superding/bilicrawler --kind git` 注册成功，`setupState: ready`，`setupMethod: imported-existing-folder`。**未回退到任何默认路径**。

### 本地产物（均在项目目录内，均被 `.gitignore` 覆盖）

| 路径 | 说明 |
| --- | --- |
| `.venv/` | 项目内虚拟环境（Python 3.13.5 + 上述依赖） |
| `.pytest_cache/` | pytest 缓存 |
| `bili_crawler/**/__pycache__/` | 字节码 |
| `docs/investigation-2026-12-04.md` | **本文件（untracked）** |

`git status --porcelain` 输出为空（上述产物全部被 ignore），`git status --porcelain --ignored=matching` 可见它们均为 `!!`。

### 远端未改动声明

- 未 commit、未 push、未创建分支、未创建 PR、未修改任何远端设置、未删除任何文件。
- 未运行仓库的任何 setup hook 或未知安装脚本；仅执行了 `pip install -r requirements.txt`（公开 PyPI 包）到项目内 `.venv`。
- 未读取或泄露本机凭据、Cookie、私有数据；仓库内 `B站cookie.example.txt` / `抖音cookie.example.txt` 为占位样例，未接触真实凭据。
