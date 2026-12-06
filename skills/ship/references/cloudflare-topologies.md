# Cloudflare 项目形态裁剪与托管配置

在第 1 步完成只读探测、或在第 3 步生成/校准托管配置与上线门禁时读取本文件。根据目标项目真实形态选择对应行，不启用无关能力。

## 1. 项目形态裁剪矩阵

| 项目形态 | 典型特征 | Cloudflare 托管方式 | 动态限流与 CPU 检查 | SEO / 统计 / 收录 | 存储备份 |
| --- | --- | --- | --- | --- | --- |
| 纯静态站 | HTML/CSS/JS、Vite/Astro/Hugo 静态输出，无服务端代码 | Workers Static Assets（无需 `main` 入口，或仅极简 Worker） | 跳过（纯静态资产不占 Worker 请求额度） | 启用（公开站） | 跳过 |
| 静态站 + 轻量 Worker | SPA + `/api/*`、`/mcp`、压缩/Markdown 协商、动态 canonical | Workers Static Assets + `main` Worker + 最小化 `run_worker_first` | 仅覆盖 `run_worker_first` 路径 | 公开页面启用；`/api/*` 跳过 | 有外部库/快照时启用 |
| 现代全栈框架 | Next.js（OpenNext）、Astro、SvelteKit、Nuxt、React Router SSR | Workers + 官方 Cloudflare 适配器，`nodejs_compat` | 覆盖 SSR 与 API 路径；重点查冷启动 CPU | 启用公开页；后台路径设 `noindex` | 按绑定启用 |
| 纯后端 API / MCP / Webhook | 无面向人的 HTML 页，仅 JSON/JSON-RPC/Webhook | Workers（无 `assets`） | 必开限流、请求体大小上限、CPU 监控；必查 Bot Fight 兼容性 | 跳过收录，确保 `noindex` 或无索引入口 | 按绑定启用 |
| 含状态存储（叠加维度） | 绑定 D1、R2、KV、Queues 或 Durable Objects | 在上述形态基础上增加独立生产/预览绑定 | 增加存储读写次数与子请求上限检查（单请求子请求控制留余量） | 沿用主形态 | 必开定时导出/备份与回退前快照 |

## 2. 单仓库 vs 独立发布仓库

- **默认使用单仓库**：普通代码项目直接连接 Git 仓库到 Cloudflare Workers Builds，配置构建命令与部署命令，减少同步复杂度。
- **采用独立发布仓库的条件**：主仓库包含本地大型数据库、原始抓取证据、不可上传的私密目录，或构建产物需在本地从只读数据库导出后再发布。
  - 独立发布仓库只包含：静态产物目录、打包后的单文件 Worker、精简 `wrangler.jsonc`、云端校验脚本 `check-release`、发布元数据 `release.json` 及外部巡检工作流。
  - 同步脚本在打包前必须确认主仓库“待发布源码”无未提交改动，防止把未追踪修改推上生产。

## 3. `wrangler.jsonc` 关键检查项

优先使用 `wrangler.jsonc`（支持注释），核对以下字段：

1. **名称与兼容日期**：`name` 稳定明确；设置合适的 `compatibility_date`（注意本地 `wrangler dev` 所带 `workerd` 版本上限），需要 Node API 时添加 `"compatibility_flags": ["nodejs_compat"]`。
2. **域名路由与跳转**：使用 `routes` 绑定自定义域（`"custom_domain": true`）；明确主域与 `www` 跳转策略（优先由 Redirect Rule 在边缘完成 301 跳转，避免双入口分散权重）。
3. **预览地址隔离**：生产环境按需关闭 `preview_urls: false` 或为 `*.workers.dev` 返回 `X-Robots-Tag: noindex`，防止搜索引擎收录测试域名。
4. **静态资产边界（`assets`）**：
   - 合理设置 `not_found_handling`（多页/静态站用 `"404-page"`，纯单页应用按需用 `"single-page-application"` 并评估 SEO 重复页风险）；
   - `run_worker_first` 仅列出真正需要 Worker 处理的路径，禁止盲写 `["/*"]`（会把所有图片/CSS/JS 都打进 Worker 消耗配额与费用）；
   - 路径规则不写冗余重复项（如已有 `/s/*` 不再重复写 `/s/`，否则 Wrangler 校验报错）。
5. **平台硬限制自查**：
   - 静态资产单文件不超过 **25 MiB**（大快照需压缩并按 ≤ 20 MiB 分块，Worker 内用流式转发 `IdentityTransformStream`，避免在 JS 内存逐块拷贝导致 CPU 超限）；
   - 单版本文件总数留出安全余量（免费版上限 20,000，Workers Paid 上限 100,000，建议在 85%–90% 设构建停止线）。
6. **密钥隔离**：生产 Secrets 绝不写进 `vars` 字段，改由 `wrangler secret put <KEY>` 或 Cloudflare 控制台写入；非敏感公开开关（如分析令牌）可放在独立前端配置模块并支持留空关闭。

## 4. 部署前门禁（CI Gate）设计标准

将 Cloudflare Workers Builds（或本地发布脚本）拆为两阶段：

- **构建/校验命令（如 `npm run check`）**：
  1. 语法与类型检查（`tsc --noEmit` / `node --check` / `python3 -m py_compile`）；
  2. 不依赖外部网络的核心单元测试；
  3. 产物完整性核验：输出目录非空、关键入口文件（`index.html`、`404.html`、品牌图标、清单文件）存在、单文件体积未超 25 MiB；
  4. 动态接口契约自测（有 Worker 时）：本地加载打包后的 Worker 或执行干跑（`wrangler deploy --dry-run`），验证核心路由、分页、错误码（400/404/405）及 MCP 握手/工具列表。
- **部署命令（如 `npm run deploy` → `wrangler deploy`）**：仅在前置检查返回 0 时执行。
- **路径过滤**：在 Cloudflare Workers Builds 中设置合理的构建路径过滤，使仅修改文档、发布记录或监控脚本的提交不会触发无意义的重新部署。
