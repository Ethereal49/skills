# 审查清单（域 5–9）：基础设施、可观测性、测试、计费与外部集成

按第 1 步生成的**产品画像**逐域判断是否适用。每项保留原始排查要点、代码核查位置与常见判定边界。

---

## 域 5：基础设施、部署、异步任务与成本（I01–I20）

**适用条件**：面向公网或团队持续运行的在线服务。本地一次性脚本跳过本域。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| I01 | 开发、预发与生产环境保持一致（`dev, staging and production environments that match each other`） | 检查 Dockerfile、环境变量模板、部署配置（`wrangler`、K8s、Compose、CI 环境定义）是否存在环境配置漂移或写死本地假定。 | 极简个人静态站可降级；云控制台手工差异标 `无法确认`。 |
| I02 | 基础设施即代码 IaC（`infrastructure written as code, so the setup lives somewhere other than one person's memory`） | 检查是否存在 Terraform/Pulumi/CDK/Wrangler/Fly/Dockerfile 等声明式配置，而非全靠人工点控制台。 | 若基础设施全在控制台未入库，标 `存在风险` 或 `无法确认`。 |
| I03 | 部署流水线先跑测试再发生产（`a deploy pipeline that runs the tests before anything reaches customers`） | 检查 `.github/workflows/`、GitLab CI、构建脚本是否在发布步骤前强制执行类型检查、Lint 与测试且失败阻断。 | 若用托管平台自动部署且未配置门禁，确认其构建命令或标 `无法确认`。 |
| I04 | 一键回滚能力（`one-click rollbacks, because Friday deploys happen`） | 检查部署流程与文档是否记录版本回滚命令/方式，以及数据库变更是否兼容上一版应用代码。 | 云平台控制台回滚能力仓库外不可见时标 `无法确认`。 |
| I05 | 零停机部署（`zero-downtime deploys, because your customers don't have maintenance windows`） | 检查健康检查端点（`/healthz`/`/readyz`）、优雅停机（`SIGTERM` 处理）、滚动更新或蓝绿发布配置。 | 纯静态托管/Serverless 平台自带原子切换时可据配置判 `通过`。 |
| I06 | 功能开关 Feature Flags（`feature flags, so you can ship the code without shipping the feature`） | 检查是否具备环境变量或特性开关机制，使高风险功能可灰度发布或即时关闭而无需重新部署。 | 极小单体/无灰度需求产品可标 `不适用`。 |
| I07 | 应对流量高峰的自动扩缩容（`autoscaling for the Monday morning spike`） | 检查应用是否保持无状态（不把关键会话/文件锁在单机内存）、部署配置是否有并发与扩缩容参数。 | 低流量内部工具可标 `不适用`；托管平台限额标 `无法确认`。 |
| I08 | 全球 CDN 静态加速（`a CDN, so the app loads fast in Singapore too`） | 检查静态资源缓存头（`Cache-Control` 带内容哈希不可变缓存）与 CDN/边缘配置。 | 单区域内部工具或纯后端内网服务标 `不适用`。 |
| I09 | DNS、SSL 证书与自动续期（`DNS, SSL certificates, and renewals that don't expire on a Sunday`） | 检查域名配置、自签/ACME 续期脚本或托管证书配置。 | 外部 DNS 与证书状态仓库不可见，标 `无法确认`。 |
| I10 | 后台任务队列，不让慢操作卡死请求（`background job queues, so slow work doesn't freeze the page`） | 检查发送邮件、生成报表、视频/AI 长耗时处理、批量导入是否放进异步队列，而非阻塞 HTTP 同步响应。 | 无耗时外部调用或重计算任务时标 `不适用`。 |
| I11 | 带退避的重试机制（`retries with backoff, so one flaky API call doesn't become a lost order`） | 检查外部 API 调用与异步消费者是否配置超时、指数退避重试与最大重试次数，且只对可重试错误重试。 | 无外部网络依赖或任务队列时标 `不适用`。 |
| I12 | 失败任务死信队列 DLQ（`a dead-letter queue for the jobs that fail every retry`） | 检查队列配置或任务表是否保留最终失败的任务、错误上下文与人工重放能力，而非静默丢弃。 | 无后台任务队列时标 `不适用`。 |
| I13 | 定时任务防多实例重复执行（`cron jobs that don't run twice the day you add a second server`） | 检查应用内 `node-cron`/APScheduler 等定时任务在多副本部署时是否有分布式锁、租约或独立单点调度器。 | 无定时任务时标 `不适用`。 |
| I14 | 缓存及数据变更后的缓存失效策略（`caching, and clearing that cache when the data changes`） | 检查 Redis/内存/HTTP 缓存的 TTL、缓存键隔离（含租户/用户维度）以及写操作后的精准失效逻辑，防止读到旧数据或跨用户脏读。 | 无缓存层时标 `不适用`。 |
| I15 | 邮件认证 SPF、DKIM 与 DMARC（`SPF, DKIM and DMARC, so your password resets don't land in spam`） | 检查发信发件人域名与邮件服务商集成配置。 | DNS TXT 记录不在仓库中，凡发系统邮件均应标 `无法确认` 并提示查 DNS；不发邮件标 `不适用`。 |
| I16 | 事务邮件退信与投诉处理（`bounce and complaint handling on every transactional email`） | 检查是否接入邮件服务商的退信（bounce）与垃圾投诉（complaint）Webhook，自动抑制无效或投诉地址，保护发信信誉。 | 不发送邮件时标 `不适用`。 |
| I17 | 对象存储生命周期与清理规则（`storage rules, so you stop paying to keep 2021's temp files`） | 检查临时上传、导出文件、构建产物与备份桶是否配置过期删除策略或清理任务。 | 无对象存储或文件落盘时标 `不适用`。 |
| I18 | 费用上限与异常消费告警（`cost alerts, so a runaway agent loop shows up the same day and not on the invoice (we learned this one for $1,382.59)`） | 检查循环调用/重试上界、单请求/单日配额限制、IaC 预算告警配置。 | 云账单与 API 平台支出硬上限不在仓库中，标 `无法确认` 并重点提醒人工配置。 |
| I19 | 书面化且每年演练的灾备计划（`a disaster recovery plan, written down and tested once a year`） | 检查是否存在灾备恢复文档（RTO/RPO、关键凭据托管与恢复步骤）。 | 演练情况无法从代码证实，标 `无法确认`；非关键个人玩具可标 `不适用`。 |
| I20 | 跨区域多活或容灾（`a second region, if your contract promises uptime one region can't deliver`） | 检查 IaC 与数据库复制配置是否支持跨区域切换。 | 无高 SLA 合同承诺时标 `不适用`。 |

---

## 域 6：可观测性、告警与应急响应（O01–O10）

**适用条件**：所有生产线上服务均需按规模评估；值班与公开状态页按业务关键度裁剪。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| O01 | 凌晨三点可检索的结构化日志（`structured logs you can search at 3am`） | 检查日志是否输出结构化字段（JSON、时间戳、级别、`request_id`/`trace_id`、用户/租户 ID、耗时与错误栈），而非零散纯文本 `print`/`console.log`。 | 必查项。 |
| O02 | 自动聚合归类的错误追踪（`error tracking that groups the same bug instead of sending you 4,000 emails`） | 检查是否接入 Sentry/Bugsnag/Rollbar/Honeybadger 等错误监控及源码映射（sourcemap），避免异常被静默吞掉或邮件风暴。 | 确认客户端与服务端是否均捕获未处理异常。 |
| O03 | 外部网络可用性探活（`uptime checks from outside your own network`） | 检查健康检查端点及外部监控工作流/配置（如 GitHub Actions 外部巡检、Better Stack、Pingdom、Cloudflare Health Checks）。 | 若外部探活配置在第三方平台未入库，标 `无法确认`。 |
| O04 | 精准降噪的人工告警（`alerts that page a human, tuned until they stop paging for nothing`） | 检查告警规则配置（Prometheus/CloudWatch/Datadog/Grafana），排查缺失告警或易产生噪音的阈值。 | 若告警在云端配置，标 `无法确认`。 |
| O05 | 延迟、错误率与吞吐量看板（`dashboards for latency, error rate and throughput`） | 检查指标埋点（RED 指标：Rate/Errors/Duration）与看板定义文件。 | 若仅靠云平台默认指标，标 `无法确认`。 |
| O06 | 跨服务分布式链路追踪（`tracing for one slow request across every service it touches`） | 检查 OpenTelemetry/`traceparent` 透传、跨服务与数据库查询 Span 埋点。 | 单体且无多服务调用的小项目可标 `不适用`。 |
| O07 | 值班轮换与明确响应人（`an on-call rotation, and a person who picks up`） | 检查运维手册中是否定义联系人与响应升级路径。 | 组织安排不在代码中，标 `无法确认`；个人项目说明单人值守风险即可。 |
| O08 | 面向常见故障的排障手册 Runbooks（`runbooks, so the engineer on call knows what "queue depth critical" means`） | 检查 `docs/runbooks/` 或运维文档是否覆盖队列堆积、数据库满载、第三方宕机、回滚等高频处置步骤。 | 非关键演示项目可降级。 |
| O09 | 能推动改进的故障复盘机制（`postmortems that change something`） | 检查是否存在复盘模板或历史复盘改进记录。 | 属团队工程流程，仓库不可见时标 `无法确认`。 |
| O10 | 客户自助查看的服务状态页（`a status page customers check before they email you`） | 检查文档、页脚链接或配置是否指向外部独立状态页（如 Statuspage/Instatus/Better Stack）。 | 内部工具或早期小范围测试项目可标 `不适用`。 |

---

## 域 7：测试与质量保证（T01–T08）

**适用条件**：全部上线项目适用；压测、老旧设备测试与无障碍合规按产品形态裁剪。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| T01 | 验证真实业务意图而非敷衍断言的单元测试（`unit tests written by someone who knows what the logic should do`） | 阅读实际测试代码，检查是否覆盖核心业务逻辑与边界条件，排查“空断言”“只测 mock 返回值”“大面积 `skip`”的假测试。 | 必查项。 |
| T02 | 覆盖关键第三方 API 依赖的集成测试（`integration tests for every third-party API you depend on`） | 检查支付、鉴权、邮件、存储、模型等第三方集成是否有契约测试、录制回放或沙箱集成测试，含超时与异常响应分支。 | 无第三方 API 依赖时标 `不适用`。 |
| T03 | 覆盖核心创收路径的端到端测试（`end-to-end tests for signup, checkout and the other flows that make you money`） | 检查 Playwright/Cypress 等 E2E 测试是否真正跑通注册、登录、核心操作与结账路径。 | 纯后端库或命令行工具按核心端到端流程替代。 |
| T04 | 上线发布前的负载与压力测试（`load testing before the launch email goes out`） | 检查 k6/Locust/Artillery 等压测脚本或容量测试结果。 | 低并发内部工具可标 `不适用`；未见记录时标 `无法确认` 或 `存在风险`。 |
| T05 | 贴近生产分布但不含真实生产数据的测试数据（`test data that looks like production without being production data`） | 检查 fixtures/seed 脚本是否模拟真实规模与脏数据边界，同时排查是否把真实生产库转储或真实用户 PII 放进测试文件。 | 必查项（如存在测试数据）。 |
| T06 | 防止历史缺陷复发的回归测试（`regression tests, so fixing bug 41 doesn't bring back bug 12`） | 检查测试集与 CI 是否每次提交自动运行完整回归测试，覆盖已知边界 Bug。 | 必查项。 |
| T07 | 低配老旧设备与弱环境兼容性验证（`testing on the five-year-old laptop your biggest customer's ops team still uses`） | 检查前端包体积、重渲染/内存泄漏风险、浏览器兼容目标（`browserslist`）及性能预算。 | 纯服务端项目标 `不适用`；真机实测结果标 `无法确认`。 |
| T08 | 无障碍访问合规（`accessibility compliance, because the enterprise contract requires it`） | 检查是否配置 axe/eslint-plugin-jsx-a11y 自动化检查、对比度、表单 `label` 与语义化标签。 | 无前端界面标 `不适用`；无合规要求时标 P3 或 `不适用`。 |

---

## 域 8：计费、订阅与财务对账（B01–B08）

**适用条件**：仅当产品涉及收费、订阅、按量计费、发票或退款时适用。纯免费产品直接跳过本域。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| B01 | 订阅生命周期、升降级与按比例折算（`subscriptions, upgrades, downgrades and proration`） | 检查订阅状态机（trialing/active/past_due/canceled）、升降级即时生效或周期末生效、proration 折算及权限同步。 | 无订阅制标 `不适用`。 |
| B02 | 扣款失败自动重试与催款邮件（`failed-payment retries and dunning emails`） | 检查支付失败 Webhook（如 `invoice.payment_failed`）处理、宽限期策略、自动重试与催款提醒，防止首次扣款失败即误封客户或无限放行白嫖。 | 无周期扣款标 `不适用`；若托管在 Stripe 配置需标 `无法确认`。 |
| B03 | 支持采购订单号 PO 的企业发票（`invoices with the customer's PO number on them, because procurement won't pay without it`） | 检查客户账单资料与发票生成逻辑是否支持填写抬头、税号与 PO Number。 | 仅面向 C 端个人消费者标 `不适用`。 |
| B04 | 销售税与增值税 VAT 计算（`sales tax and VAT`） | 检查是否接入 Stripe Tax/Paddle/Lemon Squeezy/Avalara 或正确按买家所在地与企业税号处理反向征税与税率。 | 免税或由 MoR（如 Paddle）全权代征时查对应集成配置。 |
| B05 | 退款、账户抵扣与部分退款（`refunds, credits and partial refunds`） | 检查退款/部分退款 Webhook 与内部账本更新，确认退款后及时回收对应额度/权限且不重复入账。 | 无在线收款标 `不适用`。 |
| B06 | 精确到分的用量计量与账单对齐（`usage metering that matches what you bill, to the cent`） | 检查用量采集事件是否幂等去重、防丢失、与计费周期对齐且具备对账明细，不出现多扣或漏计。 | 非按量计费产品标 `不适用`。 |
| B07 | 支持自定义条款的年度合同（`annual contracts with custom terms your billing logic never planned for`） | 检查计费与权益控制是否把套餐档位与价格写死在代码里，能否承载自定义限额、线下电汇与人工开票周期。 | 仅标准化自助小额订阅时标 `不适用`。 |
| B08 | 财务可核对的收入报表（`revenue reports your finance team can reconcile`） | 检查订单、支付、退款、税费与手续费记录是否保留外部交易流水号（如 `payment_intent_id`）及不可变账本时间戳以便财务对账。 | 无商业收款标 `不适用`。 |

---

## 域 9：API、Webhook 与第三方集成（W01–W08）

**适用条件**：项目接收/发送 Webhook、提供开放 API 或集成外部第三方 API / OAuth 时按子项启用。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| W01 | Webhook 签名校验（`webhooks that verify signatures`） | 检查全部 Webhook 接收端点是否基于原始请求体（raw body）做 HMAC/非对称签名验签与时间戳防重放，且使用常量时间比较。 | 无 Webhook 接收端标 `不适用`。 |
| W02 | 外发 Webhook 重试与投递失败日志（`webhooks that retry, with a log of every failed delivery`） | 检查对外推送 Webhook 的超时、退避重试、幂等事件 ID、投递历史日志与失败告警。 | 不对外发送 Webhook 标 `不适用`。 |
| W03 | 带版本控制的对外 API（`a versioned API, so you can change it without breaking your customers' integrations`） | 检查对外 API 是否包含路径或请求头版本号（如 `/v1/`）与变更兼容契约。 | 无外部集成方调用的内部专用接口可标 `不适用`。 |
| W04 | 客户自助创建与吊销的 API 密钥（`API keys customers can create and revoke`） | 检查 API Key 是否单向哈希存储（不存明文）、带可识别前缀、支持过期与随时吊销、支持最小作用域（scopes）。 | 不向客户提供 API Key 标 `不适用`。 |
| W05 | 保护服务且不误伤正常集成的 API 限流（`API rate limits that protect you without blocking real integrations`） | 检查是否按 API Key/租户分级限流，并返回标准 `429`、`Retry-After` 与 `X-RateLimit-*` 响应头。 | 无对外 API 标 `不适用`。 |
| W06 | 应对第三方 API 无通知变更响应格式的防御（`a plan for the day a third-party API changes its response format without telling you`） | 检查第三方 API 返回是否经过运行时 Schema 校验、防御性解析、明确错误日志与降级处理，避免嵌套字段缺失直接让整个服务崩溃。 | 无第三方 API 依赖标 `不适用`。 |
| W07 | OAuth 令牌自动刷新与并发处理（`OAuth token refresh, because tokens expire at the worst possible moment`） | 检查第三方 OAuth `access_token`/`refresh_token` 加密存储、过期前自动刷新、并发刷新防竞态（防止一次性 refresh token 被覆写失效）及失效重授权提示。 | 不调用需 OAuth 授权的第三方 API 标 `不适用`。 |
| W08 | 供客户联调的集成沙箱环境（`a sandbox where customers can test their integration`） | 检查是否支持测试模式密钥/沙箱数据隔离，避免客户在生产环境测试产生真实扣款或脏数据。 | 不提供面向客户的集成平台标 `不适用`。 |
