# 安全、费用防线与回退手册

在第 3 步配置安全与成本护栏、或在第 4 步验证回退路径与线上故障处置时读取本文件。

## 1. HTTPS 与安全响应头

### TLS 与重定向
- 开启 **Always Use HTTPS**（HTTP 自动跳 HTTPS）；
- **Minimum TLS Version** 设为 TLS 1.2，启用 **TLS 1.3**；
- 配好 `www.<domain>` → `https://<domain>` 的 301 永久重定向（保留路径与查询参数）。

### `_headers` 与 Worker 响应头基线
静态资产通过发布根目录的 `_headers` 下发，经由 Worker 动态生成的响应需在 Worker 中同步附加同等安全头：

```text
/*
  Strict-Transport-Security: max-age=31536000; includeSubDomains
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  X-Frame-Options: DENY
```

### CSP（Content-Security-Policy）注意事项
- `script-src` 尽量避免 `'unsafe-inline'`；少量必须的内联初始化脚本（如暗色主题防闪烁脚本）改用 `'sha256-...'` 哈希，并把哈希一致性写进自动化测试，防止改脚本漏改头。
- 接入前端访问统计（如 Cloudflare Web Analytics）时，只在 CSP 精准放行统计脚本域与上报域（例如 `script-src` 加 `https://static.cloudflareinsights.com`，`connect-src` 加 `https://cloudflareinsights.com`），不整体放宽策略。
- **已知现象**：Cloudflare 免费域名套餐的 Bot JS 检测会在 HTML 中自动注入一次性内联脚本（`/cdn-cgi/challenge-platform/scripts/jsd/main.js`）。在严格哈希 CSP 下，浏览器控制台会出现一条内联脚本拦截提示。这不影响正常业务，不要为此添加 `'unsafe-inline'` 或削弱 XSS 防护。

## 2. 费用硬上限与告警（Spending Cap）

凡涉及按量计费的 Cloudflare 产品（Workers Paid、R2、D1、KV、Queues、Images 等），上线前**必须**设置成本边界：

1. **支出硬上限**：在 Cloudflare 控制台「账单（Billing）→ 支出管理 / 支出限额」为 Workers 等按量服务设置单计费周期硬上限（例如个人项目设为 US$5–$10），并配置分级邮件预警（如 20%、50%、80%）。
2. **停服后果认知与缓解**：Workers 达到硬上限后，Cloudflare 会拒绝所有 Worker 路由直至下个计费周期，静态资产仍可直出。因此必须配合：
   - 最小化 `run_worker_first`（静态页与静态资源不走 Worker）；
   - 启用下方单 IP 速率限制，防止单个异常 IP 把额度刷到硬上限导致全站 Worker 停摆；
   - 在代码中对用户输入的搜索词长度、批量查询数量和请求体大小（如 ≤ 64 KiB）做前置拒绝，在读取存储或外部资源前返回 400/413。

## 3. 单 IP 速率限制（Rate Limiting）

为所有动态计算路径（`run_worker_first`、`/api/*`、`/mcp`、表单提交）配置单 IP 速率限制，避免爬虫或死循环刷爆额度：

- **规则范围**：仅匹配动态/Worker 路径，**不要覆盖纯静态资源**（浏览器单次首屏可能并发拉取十余个静态文件）。
- **表达式示例**（Cloudflare WAF Rate Limiting 规则）：
  ```text
  (http.request.uri.path in {"/api/search" "/mcp"}) or starts_with(http.request.uri.path, "/api/")
  ```
- **起始参数参考**：同一 IP 每 10 秒超过 50 次请求时阻止 10 秒（返回 HTTP 429）。可根据正常页面单次加载发出的动态请求数乘以安全系数微调。
- **同步维护**：每当调整 `wrangler.jsonc` 中的 `run_worker_first` 路径时，同步更新该限流规则表达式。
- **上线验证**：向目标路径突发发送略超阈值的并发请求，确认触发 429 且窗口期结束后自动恢复 200，同时纯静态文件不受影响。

## 4. Bot Fight Mode 与 WAF 兼容性核对

- **风险点**：Cloudflare 免费套餐的 **Bot Fight Mode** 会对来自云机房 IP（AWS、GCP、GitHub Actions、云端 AI Agent、远程 MCP 客户端）的非浏览器请求返回 `403`（`cf-mitigated: challenge`），且免费套餐不支持按路径豁免。
- **判断规则**：
  - 若项目需要向云端 MCP 客户端、Webhook 调用方、AI 抓取器、命令行工具或 GitHub Actions 外部巡检提供服务：从非住宅机房 IP 实测 `curl` 请求；若被质询拦截，应在「安全性 → Bots」关闭 Bot Fight Mode，改由**托管 WAF 规则 + 单 IP 速率限制 + 请求体与输入校验**承担防护。
  - 若项目仅服务真实人类浏览器且无需机房客户端访问：可保留 Bot Fight Mode，并确认外部巡检不误报。

## 5. 一键回退与应急部署

### 立即回退线上版本
Cloudflare Workers 每个部署版本绑定对应的代码与静态资产快照：

```bash
# 查看最近部署版本列表与 version ID
wrangler deployments list

# 回退到已验收的稳定版本（执行前须用户确认）
wrangler rollback <version-id>
```

或在 Cloudflare 控制台「Workers & Pages → `<worker>` → Deployments」选择上一个稳定版本回退。

### 回退后必做的两件事
1. **同步 Git 生产分支**：线上回退后，尽快在 Git 生产分支通过 `git revert` 提交撤销改动，否则下一次推送会触发自动构建，把有问题的版本重新推上线。
2. **数据层兼容检查**：Worker 代码回退不会回退 D1/R2 中的数据变更。涉及数据库表结构修改时，遵循“先扩后缩（Expand-and-Contract）”原则：新增字段/表与旧代码兼容，确认稳定后再删旧列。

### 应急绕过云端构建
若 Git 自动构建故障且需紧急修复，获用户确认后可从本机运行 `wrangler deploy`（先通过本地门禁检查）应急发布，故障恢复后再同步推送 Git 仓库保持两边一致。
