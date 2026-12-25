# History Moments · 历史瞬间

用现有的 OSINT 架构（信源 → 原始条目 → 去重/富化 → 本地图库）抓取“有趣的历史时刻”：老照片、历史人物、事件说明、原始出处和核实提示。

> 这是一个个人研究/收藏工具，不是历史事实认证机构。社媒上的历史照片和说明经常把人物、年份、地点写错；每条详情都保留出处和核实提示。

---

## 1. 功能

- **多源采集**
  - X：`@HistoryInMemes`、`@PastPixels`、`@historydefined`（经 FxTwitter 公共时间线）
  - Wikipedia On This Day：按配置的日期抓取“历史上的今天”
  - Wikimedia Commons：按历史主题搜索图片和许可信息
- **图片本地缓存**
  - 图片下载到 `data/media/`，页面不依赖外站热链
  - 视频帖只存封面缩略图，并保留原帖链接
- **历史图库**
  - 按年份、信源、关键词、是否有图筛选
  - 年代/最近收录排序、随机一张、详情侧栏
- **出处与核实**
  - 每条记录包含信源、原文链接、图片署名、许可、核实提示
  - `档案/百科`、`社媒线索`、`有争议`、`未核实` 四类标记
- **去重**
  - `source_id + external_id + image_url` 生成指纹，重复同步不会重复入库

---

## 2. 快速开始

```bash
cd <WORKSPACE>\agentworkplace3\history-moments
python -m server.app --port 8790
```

打开 <http://127.0.0.1:8790>。

也可以：

```bat
run.bat
```

首次启动会先显示自带的示例“1914 年慕尼黑音乐厅广场”照片；点右上角「同步」抓取 X / Wikipedia / Commons 的新内容。

只读启动（不自动联网）：

```bash
set HISTORY_NO_FETCH=1
python -m server.app --port 8790
```

或：

```bash
python -m server.app --port 8790 --no-fetch
```

---

## 3. 数据模型

```text
sources  信源目录、刷新频率、健康状态
moments  历史瞬间：标题、描述、年份、日期、地点、人物、标签、
         图片 URL/本地路径、署名、许可、原文链接、核实状态、指纹
```

`moments` 的核心字段：

| 字段 | 说明 |
|---|---|
| `year` / `date_text` | 历史年份/日期；未知时留空 |
| `title` / `description` | 卡片标题与完整说明 |
| `image_path` | 本地缓存路径，页面通过 `/media/...` 提供 |
| `image_url` | 原始图片地址，作为回退 |
| `image_credit` / `image_license` | 图片署名与许可 |
| `verification` | `archive` / `social` / `disputed` / `unverified` |
| `verification_note` | 核实提示 |
| `source_url` | 原帖或文件页 |
| `fingerprint` | 去重指纹 |

---

## 4. 信源与边界

- **X 账号**：通过第三方 FxTwitter 公共接口读取，不是 X 官方 API；可能限流或失效。
- **Wikipedia On This Day**：文本来自 Wikipedia，图片来自 Wikipedia/Commons；条目本身可能有争议。
- **Wikimedia Commons**：按搜索词抓取，许可和署名以文件页为准；不同文件许可不同。
- **社媒历史照片**：只作个人研究缓存；版权归原作者，转发/商用前请查原帖和许可。
- **历史照片识别**：人物、日期、地点经常被误传；`verification_note` 只是提醒，不是事实核查结论。

示例“1914 年慕尼黑音乐厅广场”照片就是典型：常见说法是 25 岁的希特勒在庆祝一战爆发，但人物身份和拍摄日期仍有争议，因此标为 `disputed`。

---

## 5. 目录

```text
server/
  app.py            HTTP 服务 + API + 静态文件/媒体
  db.py             SQLite schema、查询、示例种子
  ingest.py         信源同步、图片缓存、调度
  config.py         配置/路径
  fetch.py          HTTP（gzip、重试、代理）
  textutil.py       文本/时间/哈希
  connectors/
    fxtwitter.py    X 历史账号
    wikipedia.py    Wikipedia On This Day
    commons.py      Wikimedia Commons 搜索
web/                index.html / app.js / styles.css
config/sources.json 信源与关键词
data/moments.db     运行时生成
data/media/         图片缓存
tests/test_core.py  离线测试
```

---

## 6. 测试

```bash
python -m unittest discover -s tests -v
```

覆盖：X 帖子解析、视频封面、年份提取、Wikipedia 日期、SQLite 入库/查询/统计。

---

## 7. 下一步可以加

- Bluesky / Mastodon 历史标签
- 图书馆/博物馆 API（Library of Congress、Smithsonian、Europeana、Internet Archive）
- 图片感知哈希去重（同一张图被不同账号重复发布）
- 本地翻译（中文说明 + 原文对照）
- 人工“已核实/存疑/错误”标注与来源链
- 按人物/地点/年代自动生成专题
