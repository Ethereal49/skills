---
name: ship
description: 将已接入 Cloudflare DNS 的项目安全发布到 Cloudflare 上线。按项目实际形态自动探测并推进托管配置与 CI/CD 门禁、HTTPS/安全头/费用上限与限流、首次部署与外网真实验收、统计与 SEO 收尾、持续外部巡检与回退。用户说“帮我上线”“部署到 Cloudflare”“接入 DNS 后怎么发版”“ship 这个项目”或为 Cloudflare 项目补齐生产发布防线时使用；不处理买域名、换 NS/DNSSEC 迁移、业务功能开发或非 Cloudflare 平台部署。
---

# ship：Cloudflare 生产发布与上线

将已经完成本地开发、且域名已接入 Cloudflare DNS 的项目，按项目真实形态裁剪并推进到“安全上线、公网验收通过、监控与回退就绪”的生产稳态。

## 不变量

1. **先探测，再裁剪。** 以目标项目的真实拓扑为准，不把纯静态、全栈框架、纯 API/MCP 或有状态存储的配置互相硬套；不适用项必须显式说明跳过原因。
2. **本地可落盘，外部必确认。** 只读扫描、公网只读验收以及修改项目内本地配置文件可直接推进；凡涉及 Cloudflare 远端资源创建或修改、Secrets 写入、计费与支出上限设置、WAF/限流规则、Git 远端推送或生产部署切流，先列出完整清单与影响，获用户明确确认后再执行。
3. **CLI 优先，缺权透明。** 获确认后优先使用 `wrangler`、`gh` 或 Cloudflare API 自动完成配置与部署；若缺少 CLI 登录、令牌权限，或该项仅支持 Cloudflare 控制台（如部分账单与支出上限设置），直接给出精确控制台路径、参数与核验方式，不假装已完成。
4. **构建变绿不等于上线成功。** 未从公网完成端到端验收并记录可回退版本 ID 之前，不宣告上线完成。
5. **密钥与 Git 红线。** 绝不把 API Token、数据库密码、本地绝对路径或未审查私密文件写入代码或日志；执行 Git 暂存时只写明具体文件路径，禁止 `git add .` 或 `git add -A`。

## 前置边界检查

开始前先核对请求范围：

- 域名购买、注册商修改 NS 或 DNSSEC 迁移属于“接入 DNS 之前”，不在本 Skill 处理范围内。若域名尚未托管到 Cloudflare DNS，先暂停部署并告知前置条件。
- 业务功能开发、页面设计或部署到 Vercel / AWS / 自建 VPS 等非 Cloudflare 平台，不在本 Skill 处理范围内；仅承接其中属于 Cloudflare 上线的部分。

定位当前 `SKILL.md` 所在目录（下文记为 `<skill-dir>`），运行内置脚本时使用相对该目录的绝对路径或当前工作路径，避免依赖单一 Agent 的专属环境变量。

## 六步上线流程

### 第 1 步：项目画像与拓扑探测

在目标项目根目录运行只读探测脚本：

```bash
python3 <skill-dir>/scripts/inspect_project.py <project-dir> --pretty
```

结合脚本输出读取 [references/cloudflare-topologies.md](references/cloudflare-topologies.md)，按四个维度生成项目上线画像，并向用户展示**启用项与跳过项**：

- **运行形态**：纯静态 / Workers Static Assets + 轻 Worker / 现代全栈框架（Next.js、Astro、SvelteKit、Nuxt、React Router 等）/ 纯 API 或 MCP Worker。
- **数据状态**：无状态，或含 D1 / R2 / KV / Queues / Durable Objects / 本地主库快照。
- **暴露受众**：公开 Web 站点（需浏览器渲染与搜索引擎索引）、公开 API / MCP（机房与 AI 客户端访问）、私有或内部工具（需禁止索引与鉴权）。
- **仓库形态**：单仓库直接部署，或独立发布仓库（仅在主仓库含本地大库、原始证据或私密数据时采用）。

若探测发现**阻断项**（目标目录无生产构建方式、Git 工作区存在影响发布文件的未提交改动、发现疑似硬编码密钥或 `.env` 未被忽略），先停下处理再进入下一步。

依据：Twelve-Factor App（代码库、配置、后端服务与构建运行分离）。
边界：Monorepo 多子应用或未写入本地配置的云端绑定容易判漏，发现多候选入口时先向用户确认目标目录与外部服务清单。

### 第 2 步：托管配置与上线前门禁（CI/CD）

按 [references/cloudflare-topologies.md](references/cloudflare-topologies.md) 完成本地配置并建立上线门禁：

1. **校准 Cloudflare 配置**：生成或检查 `wrangler.jsonc`（优先 JSONC）：确认 `compatibility_date`、必要 `compatibility_flags`、自定义域名与主域跳转、最小化的 `run_worker_first` 路径、404 处理方式及预览域 `noindex`；检查资产体积约束（单文件 ≤ 25 MiB 与版本文件数上限）。
2. **建立部署前门禁（Gate）**：将“构建”与“部署”拆开，在项目内落地确定性的上线前校验命令（如 `npm run check` / `check-release`），覆盖语法/类型、核心单测、关键静态资源与产物结构，以及 Worker 核心路由或接口的本地模拟校验；任一失败即阻止部署。
3. **整理 Secrets 清单**：列出生产环境必需的环境变量与 Secrets 键名及来源，禁止把密钥写入 `wrangler.jsonc` 或提交到仓库。
4. **确认闸门**：向用户呈现托管方案（默认优先 Cloudflare Workers Builds 连接 Git 生产分支自动跑 `check` 后部署；如需快速上线或无 Git 集成可选 `wrangler deploy` CLI 直推）、即将写入的 Secrets 键名与远端变更清单，获确认后再通过 `wrangler` / `gh` 执行。

依据：部署流水线与质量门禁（Continuous Delivery）。
边界：离线校验无法完全覆盖真实云端绑定或第三方 OAuth 回调，存在“假绿”风险，真实可用性必须由第 4 步核验。

### 第 3 步：安全与费用防线

读取 [references/security-and-billing.md](references/security-and-billing.md)，按项目画像依次落实四道防线：

1. **传输与安全响应头**：确认强制 HTTPS、最低 TLS 1.2 / 启用 TLS 1.3、`www` 301 跳转主域；在静态资产 `_headers` 或 Worker 响应中配置 HSTS、`X-Content-Type-Options`、`Referrer-Policy` 与 `Content-Security-Policy`（优先使用脚本哈希，不轻易放宽 `'unsafe-inline'`）。
2. **费用硬上限与告警**：凡启用 Workers 付费版或按量计费存储（R2/D1 等），上线前在 Cloudflare 账单设置支出硬上限与分级邮件预警。
3. **单 IP 速率限制**：为所有动态 Worker 路径（API、MCP、SSR、表单提交）配置单 IP 速率限制，静态资产免于限流。
4. **Bot / WAF 与统计策略兼容**：
   - 公开 API / MCP / Webhook 项目，核查 Bot Fight Mode 是否对机房 IP 触发质询（403）；
   - 接入前端访问统计的站点，确认统计脚本域名与上报域名已同步放行到 CSP。

本地 `_headers` 与代码级响应头可直接落盘；涉及 Cloudflare 控制台或 API 修改的防线（支出上限、限流、Bot 设置），先列出具体规则与代价，获确认后执行或交由用户按精确路径操作并复核。

依据：纵深防御与最小权限原则；有界失效模式。
边界：支出硬上限触顶会停止全部 Worker 路径直到下个计费周期；过严的速率限制可能误伤共享 NAT 出口用户。

### 第 4 步：首次部署与外网真实验收

获用户确认后执行首次部署（推送生产分支触发 Workers Builds，或运行 `wrangler deploy`），记录构建 ID 与上线后的 Worker 版本 ID。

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
- 公开 Web 页面：在桌面与手机视口检查首屏、深链刷新、浏览器后退与控制台报错（已知的 Cloudflare 免费版自动注入 JS 检测被严格 CSP 拦截不影响功能，可记录说明但不放宽 CSP）。
- 内部路径保护：确认不存在构建配置、备份、源码或调试路径泄露（应返回 404）。
- **回退就绪确认**：记录当前（及上一）部署版本 ID 与回退命令（`wrangler rollback`），确保随时可切回。

任意阻断项失败时立即停止，优先修复或回退，不推进第 5、6 步。

依据：端到端原则与部署后冒烟验证。
边界：本机代理或 CDN 缓存传播延迟可能影响单次探测；含登录态或第三方回调的流程须补一次真实浏览器人工复核。

### 第 5 步：统计、SEO 与收录收尾（按画像触发）

先判断项目是否面向公网搜索索引：

- **非公开站、内部工具、纯 API / MCP**：显式跳过 SEO 与收录提交，确认响应或 `robots.txt` 禁止索引（`noindex`），并确认预览域名关闭或带 `noindex`。
- **公开 Web 站点**：读取 [references/monitoring-and-seo.md](references/monitoring-and-seo.md)，核对 `robots.txt`、`sitemap.xml`、`canonical`、标题/描述/OG 分享图、隐私说明与轻量访问统计；**确认第 4 步外网验收通过后**，再引导或执行 Google Search Console、Bing Webmaster Tools 或 IndexNow 提交。

依据：IETF RFC 9309（Robots 协议）与 RFC 6596（规范链接标准）。
边界：提交 sitemap 或 IndexNow 收到 200/202 仅代表通知送达，不保证收录；无预渲染的纯客户端页面可能无法被完整索引。

### 第 6 步：持续监控、备份与日常迭代闭环

读取 [references/monitoring-and-seo.md](references/monitoring-and-seo.md) 完成长期运维收尾：

1. **外部定时巡检**：在仓库生成独立于本机的定时巡检工作流（如 GitHub Actions 定期调用外网检查脚本，配置失败后延迟复测一次防抖，必要时校验线上版本与最新发布记录一致）；对稳定性要求高的项目，可叠加 Worker Cron 触发 `workflow_dispatch` 规避 GitHub 原生定时跳过。涉及新增远端工作流或令牌写入前须经用户确认。
2. **有状态存储备份（仅含 D1 / R2 / KV / 本地主库时启用）**：落盘定时导出/备份命令与恢复核验步骤。
3. **交付《上线验收与运维卡》**：简明汇总线上地址、当前版本 ID、发布门禁命令、回退命令、已落位防线、外部巡检状态，以及因项目画像跳过的步骤与原因。

依据：黑盒合成监控与症状导向告警（Google SRE）。
边界：GitHub Actions 原生定时可能延迟或跳过；外部巡检只覆盖显式登记的路径，不能替代核心业务监控。

## 停止条件

出现以下任一情况立即停止当前推进，向用户说明现状与下一步选项：

- 即将执行远端写操作、Secrets 写入、计费限额变更、Git 推送或生产部署，尚未获得明确确认；
- 前置条件缺失（域名未接入 Cloudflare DNS、存在未清理硬编码密钥、发布源码有未提交冲突、必需 CLI 未登录且无替代途径）；
- 上线前门禁或外网验收出现阻断性失败；
- 用户请求落在本 Skill 边界之外（买域名、DNS 迁移、业务开发、非 Cloudflare 平台部署）；
- 全部适用阶段完成并交付《上线验收与运维卡》。
