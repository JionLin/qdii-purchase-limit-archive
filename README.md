# 场外 QDII 申购限额日档

独立的本地 Python CLI：从**第一次执行 `fetch` 起**，按交易日归档固定监视清单（纳斯达克100 / 标普500 相关场外被动 QDII，默认 57 只份额）的代销申购状态与日累计限定金额；并支持导入已采集的**安鑫乐**历史日页。

本仓库是全新项目，**不要**去运行或依赖任何旧的跨境 ETF / cross_border_etf 工程，也不要读取其 `.env`、缓存或 Excel 报告。

## 口径（必读）

| 获取渠道 `source_channel` | 含义 |
|---|---|
| **东财** | AkShare `fund_purchase_em` / 天天基金场外申购状态表。主口径为表中的申购状态 + **日累计限定金额**（代销商快照语义）。 |
| **安鑫乐** | 公告向历史页导入。代销/直销可能分列；主口径取**代销**。出现「**代销暂停**」视为不可申购。 |

**两种来源不是同一口径，禁止静默混用。** 每一行归档都必须带可见的 `source_channel`；查询结果也会展示渠道。  
「不限 / 无限额」视为满足金额阈值；阈值由 `config/watchlist.yaml` 的 `threshold_yuan` 配置，当前为 **≥ 10 元（含 10）**；本地覆盖文件不改该值。直销限额不是东财行的主口径。

东财历史**无法事后回补**：漏抓的交易日即永久缺失。建议在交易日晚上（源站通常已刷新后）跑一次 `fetch`。

## 安装

```bash
cd <本仓库>
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
```

无需 API Key，无密钥配置。

## 本地可视化页（FastAPI）

与「QDII ETF 溢价监控」同风格的**独立**本地页，**不要**合并到溢价监控仓库，也**不要**占用其 `18765` 端口。本页只绑定本机回环地址：

```bash
cd <本仓库>
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
uvicorn qdii_limit.web:app --host 127.0.0.1 --port 18766
```

浏览器打开：<http://127.0.0.1:18766/>  
健康检查：`curl -sS http://127.0.0.1:18766/api/health`

页面读写与 CLI **同一归档目录**（`data/daily_limits.csv` / `data/daily_limits.sqlite3`），渠道切换为「东财 / 安鑫乐」页签，**不会**混算两渠道合计。CLI 语义不变，命令仍可照常使用。

日常路径：页签（东财 / 安鑫乐）→ 视图切换（`每日限额 & 历史` / `四象限选基`）→ 摘要卡片 → 当日表（含管理费、综合费、3年夏普、跟踪误差）→ **历史达标明细表**（基金×日期；上方保留每日摘要，点击某日筛选明细而不只改业务日）。默认历史区间为该渠道**全部已归档**范围，并提供「近 30 / 90 日 / 全部已归档」；默认仅达标，可展开全部历史行。在「四象限选基」中按**指数类型分组**（纳斯达克100 / 标普500 / 标普500等权）比较费率、夏普、跟踪误差、**跟踪偏离**与**成立年限**；综合分与组内排名仅在同指数内计算，不跨组混排。跟踪偏离仅采用东财 F10 官方字段，缺值留空不推算。抓取东财 / 导入 CSV / 刷新 F10 指标 / 编辑监视清单收纳在折叠的「维护」区。

监视清单：页面「保存本地覆盖」写入 **`data/watchlist.local.yaml`（gitignore）**，优先于已提交的 `config/watchlist.yaml`；删除本地覆盖文件即回退默认 57 码。请勿随手改仓库内的 `config/watchlist.yaml`，除非有意提交清单变更。

## 命令

归档默认写到 `data/daily_limits.csv`（UTF-8 BOM，方便 Excel）与 `data/daily_limits.sqlite3`。  
**同一上海日历日、同一 `source_channel` 重复执行会覆盖该日该渠道行，不会删除其他日期或其他渠道。**

### 1. 抓取今日东财快照

```bash
python -m qdii_limit fetch
# 或指定业务日
python -m qdii_limit fetch --as-of-date 2026-12-01
```

写入行的 `source_channel` 恒为「东财」。

### 2. 导入安鑫乐 CSV

```bash
python -m qdii_limit import-anxinle path/to/target_funds_filter.csv --only-watchlist
```

- 若 CSV 已有 `source_channel`，导入入口仍按安鑫乐语义落库为「安鑫乐」。
- **优先采用官方计算列**（若存在）：`limit_amount` / `is_open` / `meets_threshold_50` / `agency_limit_amount` / `agency_paused`。
- 亦支持公告原文：`限额申购` 视为可申购（除非「代销暂停」）；限额文案如 `代销 50元 直销 500元 10×` / `1万元` / `代销暂停 直销 200元` 按**代销**主口径解析。
- 兼容合成样例字段，或代销/直销分列（`agency_status` / `agency_limit` / `direct_*`）。
- 若写入行数 > 0 但达标数为 0，导入结束会打印明确警告。
- `--only-watchlist` 只保留默认 57 码。同日同渠道覆盖不会改动「东财」行。

### 3. 查询「开放且限额达标」

```bash
python -m qdii_limit query
python -m qdii_limit query --from 2026-07-21 --to 2026-12-01 --channel 安鑫乐
python -m qdii_limit query --json
```

条件：`is_open` 且 `meets_threshold_50`（不限 或 限额 ≥ `threshold_yuan`）。输出含 `source_channel`。

### 4. 查看监视清单

```bash
python -m qdii_limit list-watchlist
```

清单在 `config/watchlist.yaml`，可自行增删。默认**不含** `017436` / `017437`（主动/增强）与场内 ETF（如 `513100`）。`096001` / `008401` 为标普500**等权**，已在清单中标注 `index_type`。

### 5. 刷新基金质量指标（管理费 / 夏普率 / 跟踪误差）

```bash
python -m qdii_limit refresh-metrics
```

仓库内置 `config/fund_metrics_seed.json`（24 只被动标普 500 / 纳指 100 母基金基线指标，覆盖全部 57 只份额）；执行 `refresh-metrics` 或点击页面「维护 → 刷新 F10 指标」会在线抓取东财 F10 页面（`jjfl` / `tsdata` / `jbgk`）并原子写入 `data/fund_metrics.json`（gitignore，优先于基线）。

## Mac 上建议的每日抓取

```bash
cd <本仓库>
source .venv/bin/activate
python -m qdii_limit fetch
```

可用 `launchd` 或 cron 在工作日晚间（例如 20:30）执行；漏跑无法用东财补历史。

## 测试

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt && pytest -q
```

默认离线（mock）；`@pytest.mark.live` 的网络烟测默认跳过。可选：

```bash
pytest -q -m live
```

## 样例导入

仓库内 `samples/anxinle_target_funds_filter_sample.csv` 是按安鑫乐字段合成的导入样例（证明 CLI，**不是**东财回补）。真实附件请自行 `import-anxinle`。

```bash
python -m qdii_limit --data-dir data/sample_archive import-anxinle samples/anxinle_target_funds_filter_sample.csv --only-watchlist
```

## 目录

```
config/watchlist.yaml          # 57 码监视清单（仓库默认）
config/fund_metrics_seed.json  # 24 只被动母基金费率/夏普/跟踪误差基线快照
qdii_limit/                    # CLI、归档逻辑、F10 指标与 web 入口
static/                        # 本地可视化页前端（含四象限 SVG 图）
tests/                         # 离线 pytest
data/                          # 本地归档 + watchlist.local.yaml + fund_metrics.json（gitignore）
samples/                       # 安鑫乐导入样例
```

## 核心字段

`as_of_date`, `fund_code`, `fund_name`, `status_raw`, `limit_raw`, `limit_amount`, `limit_unlimited`, `is_open`, `meets_threshold_50`, `source_channel`, `source_api` / `source_url`, `fetched_at`（Asia/Shanghai ISO）；安鑫乐还可保留 `agency_*` / `direct_*`。
