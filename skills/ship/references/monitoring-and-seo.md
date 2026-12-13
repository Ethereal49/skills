# 统计、SEO 收录与持续外部监控

在第 6 步完成统计与 SEO 收尾、或在第 7 步搭建独立于本机的外部定时巡检与备份方案时读取本文件。

## 1. SEO 与公开索引检查（仅面向公网搜索的站点）

> 纯 API、MCP 服务、私有后台或测试环境请跳过收录提交，并确保返回 `X-Robots-Tag: noindex` 或在 `robots.txt` 中禁止抓取。

公开 Web 站点在第 5 步外网验收通过后，逐项核对：

1. **基础抓取文件**：
   - `/robots.txt`：允许抓取公开路径，屏蔽内部或无意义参数页，末尾指向完整 `Sitemap: https://<domain>/sitemap.xml`。
   - `/sitemap.xml`：列出核心公开 URL，均为规范的 HTTPS 主域名地址；页面量较大时使用 sitemap index 拆分。
2. **元数据与规范链接**：
   - 每个公开页面拥有清晰的 `<title>`、`<meta name="description">`、Open Graph（`og:title` / `og:description` / `og:image`）与 `favicon`。
   - 为每个页面声明 `canonical` 指向唯一主网址。若同时存在 SPA 动态路径与预渲染静态页（例如 `/item/foo` 与 `/p/foo`），在 Worker 中对重复路径下发 `Link: <https://domain/p/foo>; rel="canonical"` 响应头，避免搜索引擎报“重复网页，未选择规范网页”。
   - 预览域名（`*.workers.dev` 或预览分支）始终附加 `X-Robots-Tag: noindex`。
3. **主动提交收录（外网验收通过后再做）**：
   - **Google Search Console**：通过 Cloudflare DNS TXT 验证域名所有权并提交 `sitemap.xml`。
   - **Bing Webmaster Tools**：验证域名并提交 `sitemap.xml`。
   - **IndexNow（可选，适合高频更新的内容站）**：生成 32 位十六进制公开密钥文件部署在 `https://<domain>/<key>.txt`，每次上线且核验密钥文件返回 200 后，增量提交变动的 URL 到 `https://api.indexnow.org/indexnow`（返回 200/202 仅代表接收，不代表已收录）。
4. **收录细则（公开内容站）**：
   - `sitemap.xml` 列出**全部**可收录的内容网址（每个内容单元一个真实网址，不用 `#` 片段），不列 noindex、跳转和 404 页。第 5 步的 `smoke_check.py --sitemap` 会逐个核对。
   - 撤下已收录的页面：返回 `noindex`（`<meta name="robots">` 或 `X-Robots-Tag`）并保持可抓取，等它退出索引后再从 sitemap 去掉。不要用 `robots.txt` 的 `Disallow` 撤页：禁抓后搜索引擎读不到 `noindex`，网址会留在索引里。
   - 提交 sitemap 后，在 GSC 用「网址检查 → 请求编入索引」提交首页和最重要的几个内容页。每个资源每天约 10 次配额，超出后次日再提交。
   - 记下基线：GSC「网页 → 已编入索引」的页数，写明报告的数据日期（这个报告常滞后几天），作为之后比较的起点。

## 2. 轻量访问统计

- 优先选择无 Cookie、低性能开销的方案（如 **Cloudflare Web Analytics 手动安装 JS 片段**、Plausible、Umami）。
- 推荐手动挂载 beacon 而非开启平台自动注入，这样可按环境变量/配置文件开关（空值即完全关闭），并与严格 CSP 精确配合。
- 单页应用（SPA）采用标准历史路由（`/path`）并开启 `spa: true`，确保页内切换可正常计数。
- 若启用访问统计，在网站隐私或关于页面如实交代统计工具及是否尊重 Do Not Track。

## 3. 外部定时健康巡检（独立于本机）

不要只在本机配置 `cron` / `launchd` 监控（电脑休眠或断网时无法发现故障）。推荐使用仓库自带的 **GitHub Actions** 定时从云端外部探测站点，复用内置 `smoke_check.py` 或项目内独立巡检脚本：

### 最小 GitHub Actions 工作流模板（`.github/workflows/site-check.yml`）

```yaml
name: Site check
on:
  schedule:
    - cron: '43 * * * *'
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: site-check
  cancel-in-progress: false
jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 8
    steps:
      - uses: actions/checkout@v4
      - name: Check live site
        run: |
          python3 scripts/smoke_check.py \
            --base-url https://<domain> \
            --check-www \
            --path / \
            --not-found-path /__ship-smoke-404-check__ \
            --require-security-headers \
            --retry-delay 120
```

### 巡检设计要点
1. **失败防抖**：通过 `--retry-delay 120` 对失败项等待 2 分钟复测一次，连续两次失败才退出非 0 并触发告警，过滤瞬时网络抖动。
2. **检测“推送了但未部署”**：如果站点暴露当前构建版本或数据 `revision`（例如 `/api/health` 或 `release.json`），在提交超过 20 分钟后校验线上版本与最近发布记录一致，防止云端构建静默失败。
3. **机房 IP 探测红利**：GitHub Actions Runner 来自云机房 IP，与云端 MCP 客户端、AI 抓取器属同类网络出口；若巡检突然报 403，能第一时间暴露 Bot Fight Mode 误拦。
4. **解决 GitHub 原生 cron 跳过问题（重要站点可选）**：GitHub Actions 的 `schedule` 在高峰期可能延迟或跳过。可在 Cloudflare Worker 中配置 `triggers.crons`（如每小时第 13 分），在 `scheduled()` 中调用 GitHub `workflow_dispatch` 接口做第二路触发：
   - 使用细粒度 PAT，仅授权目标仓库的 `Actions: Read and write`（及必需的 Metadata 只读）；
   - 通过 `wrangler secret put SITE_CHECK_TOKEN` 写入密钥，绝不写进代码或日志，并记录令牌到期日以便提前轮换。
5. **告警通路**：确认 GitHub 账户设置「Notifications → Actions」已开启失败邮件通知，或在工作流失败步骤对接飞书/Slack/Telegram Webhook。

## 4. 有状态存储备份（仅含存储时启用）

- **Cloudflare D1**：配置定时导出（`wrangler d1 export <db-name> --remote --output backup.sql`）并上传至独立对象存储或异地归档；重大 schema 变更前手动导出一次。
- **Cloudflare R2**：对关键桶开启版本控制或生命周期保护，必要时建立异地备份同步任务。
- **本地主库（独立发布仓模式）**：在数据入库与发布前执行完整性检查（如 SQLite `PRAGMA quick_check`）并留存独立磁盘快照。

## 5. 日常迭代闭环

每次后续更新遵循同一短闭环：

`本地改动与自测 → 提交并推送主仓库 → 门禁通过并自动部署 → 核对线上版本与受影响入口 →（公开内容变更时）增量提交 IndexNow → 记录发布日志`

## 6. Agent 就绪（第 6 步，第 1 步记下要做时）

目标：AI 助手和抓取器不靠浏览器、不跑 JS，也能读到站点内容，知道去哪里查数据。按站点形态取用，静态站不为了这一项加 Worker。

1. **`robots.txt` 加内容信号**：在 `User-agent: *` 组里加 `Content-Signal: search=yes, ai-input=yes, ai-train=<yes/no，问用户>`。不要为挡 AI 写 `Disallow`。
2. **`/llms.txt`**：Markdown 写站点一句话简介、内容范围、数据日期和出处原则，再列主要入口（目录页、sitemap、`/agent/`、MCP 地址）。内容由构建脚本生成，和 sitemap 同步。
3. **内容页的 Markdown 版本**：
   - 静态站：构建时给每个内容页写一份 `.md`（例如 `/route/<id>/index.md`），HTML 的 `<head>` 加 `<link rel="alternate" type="text/markdown" href="...">`。
   - 已有 Worker 的站：可以按 `Accept: text/markdown` 返回 Markdown，两种响应都带 `Vary: Accept`，HTML 字节不变。
4. **发现文件**（放在 `/.well-known/`，在 `_headers` 里设对 `Content-Type`，加 `Access-Control-Allow-Origin: *`）：
   - `/.well-known/api-catalog`：RFC 9727 linkset（`application/linkset+json`），指向数据接口、说明页和 MCP。
   - 有 MCP 时：`/.well-known/mcp/server-card.json`，内容和 MCP 握手、`tools/list` 用同一份定义生成，不另写。
   - 有 skill 时：`/.well-known/agent-skills/index.json`（带 `SKILL.md` 的 sha256），`npx skills add https://<domain>` 读这里。
   - 首页响应头加 `Link: <https://<domain>/.well-known/api-catalog>; rel="api-catalog"`。静态站用 `_headers` 加，不需要 Worker。
5. **只读 MCP**（数据站按需）：`/mcp` 用 Streamable HTTP、无会话、每个 POST 一条 JSON-RPC 消息；工具带 `title` 和 `readOnlyHint`（ChatGPT、VS Code 对没有只读标记的工具每次都要确认）；每条事实带出处；不收、不存个人资料。`run_worker_first` 只放 `/mcp`；请求体设上限（例如 64 KiB）并加单 IP 限流（[security-and-billing.md](security-and-billing.md) 第 2、3 节）。Workers 免费套餐每请求 10 ms CPU：一次调用只读几个预先切好的小文件，不在请求里解析整份数据。
6. **`/agent/` 接入页**：写清各助手的接入方法（远程 MCP 地址、`claude mcp add --transport http …`、`codex mcp add …`、`npx skills add https://<domain>`），只写实测过的步骤，没测过的标出来。
7. **验收**：
   - 用 isitagentready.com 扫描站点，按报告补缺，目标满分；记下分数和日期。
   - `curl` 逐个核对上面每个文件的状态码和 `Content-Type`；`curl -X POST https://<domain>/mcp` 发 `initialize` 和 `tools/list`，确认返回正确。
   - 从机房 IP（GitHub Actions 或云主机）再抓一遍。被 `cf-mitigated: challenge` 挡住时，按 [security-and-billing.md](security-and-billing.md) 第 4 节处理 Bot Fight Mode。
