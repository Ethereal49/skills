---
name: ship
description: 将本地 Demo 已开发完成且已买好域名的项目安全发布到 Cloudflare 上线。自动探测项目形态与域名现状，依次推进接入 Cloudflare DNS 与无中断 DNSSEC 迁移、托管配置与 CI/CD 门禁、HTTPS/安全头/费用上限与限流、首次部署与公网真实验收、统计与 SEO 收尾（含域名邮箱和 Agent 就绪）、持续外部巡检与回退。用户说“帮我上线”“买好域名了准备发布”“部署到 Cloudflare”“ship 这个项目”或为 Cloudflare 项目补齐生产防线时使用；不处理买域名本身、业务功能开发或非 Cloudflare 平台部署。
---

# ship：Cloudflare 生产发布与上线

面向**本地 Demo 已完成且已买好域名**的项目，按项目真实形态与域名现状裁剪并推进从“接入 Cloudflare DNS”到“安全上线、公网验收通过、监控与回退就绪”的全流程。

## 不变量

1. **先探测，再裁剪。** 先对本地项目与域名 DNS 做只读探测，以实况为准：已接入 Cloudflare DNS 的跳过换 NS；纯静态、全栈框架、纯 API/MCP 与有状态存储按各自画像裁剪，不适用项显式写明跳过原因。
2. **本地可落盘，外部必确认。** 只读探测、公网只读验收以及修改项目内本地配置文件可直接推进；凡涉及 Cloudflare 远端资源创建或修改（加站点/改记录/绑定/WAF/限流）、Secrets 写入、计费与支出上限设置、Git 远端推送或生产部署切流，先列出完整清单与影响，获用户明确确认后再执行。
3. **CLI 优先，缺权透明。** Cloudflare 侧获确认后优先用 `wrangler`、`gh` 或 Cloudflare API 自动落地；注册商侧（改 NS、删/填 DNSSEC DS）以及缺少令牌权限或仅支持控制台的项（如账单支出上限），给出按顺序的精确操作路径与核验方式，不假装已完成。
4. **构建变绿不等于上线成功。** 未确认 DNS Active、未从公网完成端到端验收且未记录可回退版本 ID 之前，不宣告上线完成。
5. **密钥与 Git 红线。** 绝不把 API Token、数据库密码、本地绝对路径或未审查私密文件写入代码或日志；执行 Git 暂存时只写明具体文件路径，禁止 `git add .` 或 `git add -A`。

## 前置边界检查

开始前先核对请求范围：

- **不在本 Skill 范围内**：购买域名本身（选注册商与付款）、业务功能开发与 UI 设计、部署到 Vercel / AWS / 自建 VPS 等非 Cloudflare 平台。
- **在本 Skill 范围内**：已买好域名后的 Cloudflare DNS 接管、无中断 DNSSEC 迁移、主域/`www` 规划，以及后续全部 Cloudflare 托管、安全、验收、SEO 与运维流程。

定位当前 `SKILL.md` 所在目录（下文记为 `<skill-dir>`），运行内置脚本时使用相对该目录的路径，避免依赖单一 Agent 的专属环境变量。

## 七步上线流程

### 第 1 步：项目画像与域名现状只读探测

并行运行两个只读脚本（零写入副作用）：

```bash
python3 <skill-dir>/scripts/inspect_project.py <project-dir> --pretty
python3 <skill-dir>/scripts/check_dns.py <domain> --pretty
```

结合输出读取 [references/cloudflare-topologies.md](references/cloudflare-topologies.md)，按四个维度生成项目上线画像，并向用户展示**启用项与跳过项**：

- **域名状态**：尚未切至 Cloudflare（需执行第 2 步，同时关注是否存在旧 DS 与存量 MX 记录），或已由 Cloudflare 托管（第 2 步仅复核 DNSSEC 与主域/`www` 入口）。
- **运行形态**：纯静态 / Workers Static Assets + 轻 Worker / 现代全栈框架（Next.js、Astro、SvelteKit、Nuxt、React Router 等）/ 纯 API 或 MCP Worker。
- **数据状态**：无状态，或含 D1 / R2 / KV / Queues / Durable Objects / 本地主库快照。
- **暴露受众与仓库形态**：公开 Web 站 / 公开 API·MCP / 私有内部工具；单仓库直连或独立发布仓库。

画像之外再确认五件事：

- **凭据与权限**：按本次启用的步骤列出需要的 Cloudflare 权限（见 [references/security-and-billing.md](references/security-and-billing.md) 第 0 节），运行 `wrangler whoami` 读当前令牌的权限，逐项对照，缺哪项先标出来，并写明这项从控制台补还是请用户建新令牌。不要等到中途被拒才发现。
- **正文是否不跑 JS 也可读**（公开内容站）：用 `curl` 取首页和一类内容页的原始 HTML，看正文是否在里面。内容只靠 `#` 路由或前端脚本渲染时，搜索引擎和外部抓取器看到的只有外壳；这是公开内容站的上线阻断项，第 5 步必须验收通过。
- **是否计划挂广告**（联盟广告或 AdSense）：问用户并记下。计划挂时，启用第 4、6 步的变现预留项。
- **域名邮箱**：用 `check_dns.py` 的 `has_mx_records` 和 `dig +short TXT _dmarc.<domain>` 看现状，再问用户要不要用域名收信（例如 `hello@<domain>`；站长工具、广告平台、联盟平台和隐私页常要一个联系邮箱）。要收信走第 2 步第 6 项的 Email Routing；不收也不发也要加防冒用记录。两种都要有 DMARC。
- **Agent 就绪**（公开内容站或数据站）：问用户要不要让 AI 助手直接读站点内容或数据。要的话启用第 6 步的 Agent 就绪项；含只读 MCP 时，第 3、4 步按“静态资产 + 轻 Worker”画像处理（`run_worker_first` 只放 `/mcp`，并加限流）。

若探测发现**阻断项**（目标目录无生产构建方式、Git 工作区存在影响发布文件的未提交改动、发现疑似硬编码密钥或 `.env` 未被忽略），先停下处理后再推进远端变更。

依据：Twelve-Factor App（代码库、配置、后端服务与构建运行分离）。
边界：Monorepo 多子应用或未写入本地配置的外部服务容易判漏，发现多候选入口时先向用户确认目标目录与外部服务清单。

### 第 2 步：接入 Cloudflare DNS 与 DNSSEC 安全迁移

若第 1 步已确认 `ns_on_cloudflare: true` 且无 `SERVFAIL`，跳过换 NS，仅核对 DNSSEC 与主域/`www` 入口策略后进入第 3 步。

否则读取 [references/dns-and-domain.md](references/dns-and-domain.md)，严格按无中断顺序推进：

1. **旧 DNSSEC 预清理（仅当 `has_ds_record: true`）**：切 NS 前必须先让用户在注册商删除旧 DS 记录并等待旧缓存过期（参考 `ds_max_ttl`），用 `check_dns.py <domain>` 复验旧 DS 已消失，防止换 NS 后全网 `SERVFAIL`。
2. **Cloudflare 添加站点与存量保护**：获确认后经 Cloudflare API 或精确控制台步骤添加根域站点；若原域名存在邮箱（`has_mx_records: true`）或其他线上记录，必须完整导入并核对（邮件记录保持灰云 DNS only）。
3. **注册商替换 Nameservers**：把 Cloudflare 分配的 2 个 NS 地址交由用户在注册商控制台替换保存。**等待 NS 传播期间，可并行推进第 3 步的本地配置落盘**，但域名未 Active 前不执行第 5 步生产部署。
4. **验证生效并启用新 DNSSEC**：运行 `python3 <skill-dir>/scripts/check_dns.py <domain> --expect-cloudflare --pretty` 确认 NS 指向 Cloudflare 且控制台为 **Active**；随后在 Cloudflare 开启 DNSSEC，引导用户把新 DS 记录填回注册商并用 `check_dns.py` 核对一致（如该 TLD 不支持则显式跳过）。
5. **规划主域与 `www` 入口**：根域公开站确定唯一主域并用 301 跳转 `www`；二级子域或纯 API 站点按需跳过 `www`。
6. **域名邮箱与防冒用**（已在 Cloudflare 的域名也做）：按 [references/dns-and-domain.md](references/dns-and-domain.md) 第 6 节。要收信：开 Cloudflare Email Routing，把 `hello@<domain>` 之类的地址转发到用户已验证的个人邮箱，再加 DMARC。不收也不发：加 null MX（`MX 0 .`）、`v=spf1 -all` 和 DMARC `p=reject`，防止别人冒用域名发诈骗邮件。获确认后再改 DNS；改完用 `dig` 核对记录，收信的还要从外部邮箱发一封测试信，确认转发到了。

依据：IETF RFC 6781（DNSSEC 操作实践）与 RFC 1034/1035（DNS 权威委派与 TTL 缓存语义）。
边界：Cloudflare Registrar 购买的域名免换 NS；少数 TLD 不支持 DNSSEC 只能跳过 DS 步骤；漏导存量 MX/TXT 会中断已有邮箱。

### 第 3 步：托管配置与上线前门禁（CI/CD）

按 [references/cloudflare-topologies.md](references/cloudflare-topologies.md) 完成本地配置并建立上线门禁：

1. **校准 Cloudflare 配置**：生成或检查 `wrangler.jsonc`（优先 JSONC）：确认 `compatibility_date`、必要 `compatibility_flags`、自定义域名与主域跳转、最小化的 `run_worker_first` 路径、404 处理方式及预览域 `noindex`；检查资产体积约束（单文件 ≤ 25 MiB 与版本文件数上限）。
2. **建立部署前门禁（Gate）**：将“构建校验”与“部署”拆开，在项目内落地确定性的上线前校验命令（如 `npm run check` / `check-release`），覆盖语法/类型、核心单测、关键静态资源与产物结构，以及 Worker 核心路由或接口的本地模拟校验；任一失败即阻止部署。
3. **整理 Secrets 清单**：列出生产环境必需的环境变量与 Secrets 键名及来源，禁止把密钥写入 `wrangler.jsonc` 或提交到仓库。
4. **确认闸门**：向用户呈现托管方案（默认优先 Cloudflare Workers Builds 连接 Git 生产分支自动跑 `check` 后部署；如需快速上线或无 Git 集成可选 `wrangler deploy` CLI 直推）、即将写入的 Secrets 键名与远端变更清单，获确认后再通过 `wrangler` / `gh` 执行。

依据：部署流水线与质量门禁（Continuous Delivery）。
边界：离线校验无法完全覆盖真实云端绑定或第三方 OAuth 回调，真实可用性必须由第 5 步核验。

### 第 4 步：安全与费用防线

读取 [references/security-and-billing.md](references/security-and-billing.md)，按项目画像依次落实下列防线（第 5 项按需）：

1. **传输与安全响应头**：确认强制 HTTPS、最低 TLS 1.2 / 启用 TLS 1.3、`www` 301 跳转主域（根域站）；在静态资产 `_headers` 或 Worker 响应中配置 HSTS、`X-Content-Type-Options`、`Referrer-Policy` 与 `Content-Security-Policy`（优先脚本哈希，不轻易放宽 `'unsafe-inline'`）。
2. **费用硬上限与告警**：凡启用 Workers 付费版或按量计费存储（R2/D1 等），上线前在 Cloudflare 账单设置支出硬上限与分级邮件预警。
3. **单 IP 速率限制**：为所有动态 Worker 路径（API、MCP、SSR、表单提交）配置单 IP 速率限制，静态资产免于限流。
4. **Bot / WAF 与统计策略兼容**：
   - 公开 API / MCP / Webhook 项目，核查 Bot Fight Mode 是否对机房 IP 触发质询（403）；
   - 接入前端访问统计的站点，确认统计脚本域名与上报域名已同步放行到 CSP。
5. **变现预留（第 1 步记下计划挂广告时才做）**：严格 CSP 会拦掉广告脚本。按广告网络的官方 CSP 说明放行它的域名，初始化代码放进外部脚本文件或用哈希，不为广告直接开 `'unsafe-inline'`；做法见 [references/security-and-billing.md](references/security-and-billing.md) 第 6 节。

本地 `_headers` 与代码级响应头可直接落盘；涉及 Cloudflare 控制台或 API 修改的防线（支出上限、限流、Bot 设置），先列出具体规则与代价，获确认后执行或交由用户按精确路径操作并复核。

依据：纵深防御与最小权限原则；有界失效模式。
边界：支出硬上限触顶会停止全部 Worker 路径直到下个计费周期；过严的速率限制可能误伤共享 NAT 出口用户。

### 第 5 步：首次部署与外网真实验收

确认第 2 步域名已 Active 且获用户确认后执行首次部署（推送生产分支触发 Workers Builds，或运行 `wrangler deploy`），记录构建 ID 与上线后的 Worker 版本 ID。

构建完成后，从公网运行外网只读验收脚本（按项目画像组合参数）：

```bash
python3 <skill-dir>/scripts/smoke_check.py \
  --base-url https://<domain> \
  --check-www \
  --path / \
  --not-found-path /__ship-smoke-404-check__ \
  --require-security-headers
```

同时按画像补查：

- 动态接口 / MCP：加 `--json-check` 或 `--mcp-path`，必要时用 `wrangler tail` 核对真实请求 `outcome` 与 CPU 耗时，排除 `exceededCpu`。
- 公开 Web 页面：在桌面与手机视口检查首屏、深链刷新、浏览器后退与控制台报错（已知的 Cloudflare 免费版自动注入 JS 检测被严格 CSP 拦截不影响功能，不为此放宽 CSP）。
- **公开内容站：每页专属正文在原始 HTML 里（阻断项）**。“200 + HTML 里有字”不算过。脚本按开启脚本的解析器（浏览器、谷歌、多数抓取器）取正文：去掉 `<head>`、`<title>`、`<script>`、`<style>`、`<template>`、`<noscript>` 和带 `hidden` 的元素，不执行 JS。
  - 每类内容页用 `--path` 断言这一页自己该有的东西（名称和关键事实各一句）：`--path '/<内容页>::<页名>::<关键事实>::!正在加载'`（`::!文本` 表示不能出现）。至少抽 3 个不同内容页。
  - 再加 `--sitemap`：抓全部网址，逐个要求在主域上、返回 200、正文里有非空 `<h1>`、没有“正在加载”“需要启用 JavaScript”等占位文字，且任意两页正文不能完全相同。网址上万时加 `--sitemap-limit 200` 均匀抽查。
  - 正文不要放进 `<noscript>`，也不要用 `hidden` 属性藏：放普通元素，用外部 CSS 默认隐藏，再在 `<head>` 里加 `<noscript><link rel="stylesheet" href="nojs.css"></noscript>` 在无 JS 时显示。部署前在门禁里用 `python3 -c 'from smoke_check import check_local_pages; check_local_pages("<发布目录>")'` 对本地全部页面做同样检查。
  - 任何一个不合格都不进第 6 步。
- 内部路径保护：确认不存在构建配置、备份、源码或调试路径泄露（应返回 404）。
- **回退就绪确认**：记录当前（及上一）部署版本 ID 与回退命令（`wrangler rollback`），确保随时可切回。

任意阻断项失败时立即停止，优先修复或回退，不推进第 6、7 步。

依据：端到端原则与部署后冒烟验证。
边界：本机代理或 CDN 缓存传播延迟可能影响单次探测；含登录态或第三方回调的流程须补一次真实浏览器人工复核。

### 第 6 步：统计、SEO 与收录收尾（按画像触发）

先判断项目是否面向公网搜索索引：

- **非公开站、内部工具、纯 API / MCP**：显式跳过 SEO 与收录提交，确认响应或 `robots.txt` 禁止索引（`noindex`），并确认预览域名关闭或带 `noindex`。
- **公开 Web 站点**：读取 [references/monitoring-and-seo.md](references/monitoring-and-seo.md)，核对 `robots.txt`、`sitemap.xml`、`canonical`、标题/描述/OG 分享图、隐私说明与轻量访问统计；**确认第 5 步外网验收通过后**，再引导或执行 Google Search Console、Bing Webmaster Tools 或 IndexNow 提交。收录细则：sitemap 列出**全部**可收录的内容网址，不列 noindex、跳转和 404 页；撤下已收录的页面用 `noindex` 并保持可抓取，不用 `robots.txt` 的 `Disallow`（禁抓后搜索引擎读不到 `noindex`，网址退不出索引）；提交后在 GSC 给重点网址“请求编入索引”（每个资源每天约 10 次）；记下“已编入索引”页数作为基线，写明数据日期。计划挂广告时，同时在站点根目录放 `ads.txt`（见 [references/security-and-billing.md](references/security-and-billing.md) 第 6 节）。
- **Agent 就绪**（第 1 步记下要做时）：按 [references/monitoring-and-seo.md](references/monitoring-and-seo.md) 第 6 节，让 AI 助手不靠浏览器也能读站：`robots.txt` 的 `Content-Signal`、`/llms.txt`、内容页的 Markdown 版本、`/.well-known/` 下的发现文件和首页 `Link` 响应头；数据站再加只读 MCP（`/mcp`）、`/agent/` 接入页和 skill 索引。做完用 isitagentready.com 扫描，按报告补到满分；再从机房 IP 用 `curl` 抓一遍，确认没有被 Bot Fight Mode 挡住（第 4 步第 4 节）。

依据：IETF RFC 9309（Robots 协议）与 RFC 6596（规范链接标准）。
边界：提交 sitemap 或 IndexNow 收到 200/202 仅代表通知送达，不保证收录；无预渲染的纯客户端页面可能无法被完整索引。

### 第 7 步：持续监控、备份与日常迭代闭环

读取 [references/monitoring-and-seo.md](references/monitoring-and-seo.md) 完成长期运维收尾：

1. **外部定时巡检**：在仓库生成独立于本机的定时巡检工作流（如 GitHub Actions 定期调用外网检查脚本，配置失败后延迟复测一次防抖，必要时校验线上版本与最新发布记录一致）；对稳定性要求高的项目，可叠加 Worker Cron 触发 `workflow_dispatch` 规避 GitHub 原生定时跳过。涉及新增远端工作流或令牌写入前须经用户确认。
2. **有状态存储备份（仅含 D1 / R2 / KV / 本地主库时启用）**：落盘定时导出/备份命令与恢复核验步骤。
3. **交付《上线验收与运维卡》**：简明汇总线上地址、DNS/DNSSEC 状态、当前版本 ID、发布门禁命令、回退命令、已落位防线、外部巡检状态，以及因项目画像跳过的步骤与原因。

依据：黑盒合成监控与症状导向告警（Google SRE）。
边界：GitHub Actions 原生定时可能延迟或跳过；外部巡检只覆盖显式登记的路径，不能替代核心业务监控。

## 停止条件

出现以下任一情况立即停止当前推进，向用户说明现状与下一步选项：

- 即将执行远端写操作、Secrets 写入、计费限额变更、Git 推送或生产部署，尚未获得明确确认；
- 需要用户在域名注册商删旧 DS、替换 NS 或填回新 DS，或等待 DNS 传播/Active（期间仅可并行准备本地配置文件）；
- 前置或安全阻断项未解除（域名尚未购买、存在疑似硬编码密钥或未忽略 `.env`、发布源码有未提交冲突、必需 CLI 未登录且无替代途径）；
- 上线前门禁或外网验收出现阻断性失败；
- 用户请求落在本 Skill 边界之外（买域名本身、业务功能开发、非 Cloudflare 平台部署）；
- 全部适用阶段完成并交付《上线验收与运维卡》。
