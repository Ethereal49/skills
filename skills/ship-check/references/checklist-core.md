# 审查清单（域 1–4）：认证授权、数据完整性、安全与合规

按第 1 步生成的**产品画像**逐域判断是否适用。每项保留原始排查要点、代码核查位置与常见判定边界。

---

## 域 1：身份认证、会话与访问控制（A01–A13）

**适用条件**：产品存在用户账号、登录态、受保护资源或管理后台。纯公开只读静态站跳过本域。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| A01 | 支持邮箱含 `+` 号登录（`login that still works when someone puts a plus sign in their email`） | 检查注册、登录、找回密码接口与前端的邮箱正则及表单校验，确认允许 `user+tag@example.com` 且未错误做 URL 解码把 `+` 变空格。 | 无邮箱登录时标 `不适用`。 |
| A02 | 密码重置链接限时且一次性有效（`password reset links that expire and work once`） | 检查重置令牌生成、过期时间校验、使用后立即作废（单次消费）与不可预测随机熵。 | 仅第三方 OAuth/无密码登录时标 `不适用`。 |
| A03 | 多因素认证（MFA）及丢失手机恢复路径（`MFA, plus a recovery path for the user who lost their phone`） | 检查是否支持 TOTP/WebAuthn，以及一次性恢复码（recovery codes）或受控人工解绑流程。 | 非敏感个人工具或无登录时标 `不适用`。 |
| A04 | 会话超时与单用户全会话注销（`sessions that time out, and a way to kill every session for one user`） | 检查 Session/JWT 有效期与刷新机制；若使用无状态 JWT，确认是否存在服务端撤销表、版本号或黑名单以踢掉该用户全部会话。 | 无会话机制时标 `不适用`。 |
| A05 | 面向企业客户的单点登录（`SSO for the enterprise customer who won't sign without it`） | 检查 OIDC/OAuth 企业身份提供商接入与按域名/租户路由配置。 | 非 B2B 企业客户产品标 `不适用`。 |
| A06 | 支持 SAML 协议（`SAML, because that customer's IT team doesn't do magic links`） | 检查 SAML 2.0 断言验签、证书轮换、防重放与受众（Audience）校验。 | 非 B2B 企业客户产品标 `不适用`。 |
| A07 | 支持 SCIM 自动离职停权（`SCIM, so a fired employee loses access the moment IT offboards them`） | 检查 SCIM 2.0 同步端点及成员停用时是否同步撤销活跃会话与 API 密钥。 | 非 B2B 企业客户产品标 `不适用`。 |
| A08 | 细粒度角色与权限模型（`roles and permissions deeper than "admin" and "everyone else"`） | 检查 RBAC/ABAC 权限表与服务端鉴权中间件，确认非仅靠 `isAdmin` 布尔值粗判。 | 单用户或无角色差异产品标 `不适用`。 |
| A09 | 防对象级越权 IDOR/BOLA（`checks that stop user A from reading user B's data by changing one number in the URL`） | 检查所有按 ID 查询、修改、删除的后端接口，确认在服务端用当前登录用户/所属组织过滤数据，而非只信任路径或请求体中的 ID。 | 无私有用户数据时标 `不适用`。 |
| A10 | 多租户数据隔离（`tenant isolation, so one customer's bug never shows another customer's records`） | 检查数据库查询、缓存键、文件存储路径、搜索索引与后台任务是否强制绑定 `tenant_id`/`org_id`（或启用数据库 RLS）。 | 单租户或非多组织产品标 `不适用`。 |
| A11 | 支持团队“以用户身份登录”及全量审计（`an admin "log in as this user" button for support, with an audit trail on every use`） | 检查管理员代登/模拟登录功能是否限制权限、提示状态，并把操作者、目标用户、时间与动作写入不可篡改审计日志。 | 无运营支持代登需求时标 `不适用`。 |
| A12 | 登录防暴力破解限流（`rate limits on login, so nobody can guess passwords at scale`） | 检查登录、注册、重置密码、验证码端点是否按 IP + 账号维度限流。 | 若仅依赖外部网关/WAF 限流且仓库无配置，标 `无法确认`。 |
| A13 | 合理账号锁定策略，防误锁正常高管（`lockouts that stop attackers without locking out your CFO the night before the board meeting`） | 检查失败锁定策略是否避免永久封锁或易被恶意撞库触发的全局拒服（如改用退避延迟、风险验证或安全解锁路径）。 | 无密码认证时标 `不适用`。 |

---

## 域 2：数据模型、数据库与数据完整性（D01–D22）

**适用条件**：项目持久化业务数据（关系型/文档型数据库、对象存储或本地主库）。纯无状态静态站跳过本域。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| D01 | 经过设计的 Schema，而非 AI 逐表拼凑（`a schema someone designed, instead of one the AI improvised table by table`） | 检查表结构、外键约束、唯一约束、非空约束、字段命名与范式一致性，识别重复冗余字段与无约束自由 JSON 滥用。 | 无数据库时标 `不适用`。 |
| D02 | 可前滚与可回滚的数据库迁移（`database migrations that run forward and roll back`） | 检查迁移目录（Prisma/Drizzle/Alembic/Flyway/SQL）是否有版本序列、可重复执行以及回滚策略（或显式前向兼容策略）。 | 无结构化存储时标 `不适用`。 |
| D03 | 在线无锁表迁移（`migrations that don't lock the main table at 2pm on a Tuesday`） | 检查迁移 SQL 是否在热点大表上直接执行阻塞 DDL（如不带 `CONCURRENTLY` 建索引、带非空默认值重写整表、长事务改列类型）。 | 仅单机嵌入式库或无在线流量时标 `不适用`。 |
| D04 | 生产规模查询索引（`indexes, because the query that was instant on 50 test rows times out on 5 million real ones`） | 对照核心 `WHERE`/`JOIN`/`ORDER BY` 查询与 Schema 索引定义，检查高频过滤列、外键与复合查询是否缺索引或存在 `LIKE '%x%'` 全表扫描。 | 无数据库查询时标 `不适用`。 |
| D05 | 数据库连接池配置（`connection pooling, so a traffic spike doesn't exhaust the database`） | 检查 ORM/驱动连接池上限、空闲超时，以及 Serverless 环境下是否经由连接池代理（PgBouncer/Hyperdrive/RDS Proxy）或单请求复用连接。 | 托管无连接限制 KV/D1 等按实际架构判定。 |
| D06 | 每日自动备份（`backups every night`） | 检查 IaC（Terraform/Pulumi）、托管配置或定时备份脚本是否配置每日备份策略。 | 仓库无 IaC 且在云控制台配置时标 `无法确认`。 |
| D07 | 已验证的备份恢复演练（`a restore from those backups, tested, because a backup you've never restored is a hope`） | 检查是否存在恢复脚本、演练文档或自动化恢复校验任务。 | 实际演练记录通常在仓库外，未见证据时标 `无法确认`。 |
| D08 | 时间点恢复 PITR（`point-in-time recovery for the day someone runs a delete without a where clause`） | 检查数据库托管 IaC/WAL 归档/PITR 开启配置。 | 仓库无基础设施定义时标 `无法确认`。 |
| D09 | 关键业务数据软删除（`soft deletes, so "I deleted it by accident" is a support ticket and not an incident`） | 检查核心业务表是否有 `deleted_at`/归档状态，以及删除接口、唯一索引和查询是否一致过滤已软删记录。 | 仅缓存或临时日志数据标 `不适用`。 |
| D10 | 服务端强校验，不只靠前端表单（`validation on the server, not just in the form`） | 检查全部写接口是否使用 Schema 校验库（Zod/Pydantic/Joi 等）校验类型、长度、枚举与业务约束，而非直接透传 `req.body`。 | 无写接口时标 `不适用`。 |
| D11 | 正确的时区存储与换算（`timezones stored right, so the 9am reminder doesn't fire at 4am`） | 检查数据库时间列是否使用带时区类型或统一 UTC 存储，定时提醒是否记录用户 IANA 时区（如 `Asia/Shanghai`）并处理夏令时。 | 无跨时区或定时提醒逻辑时按实际降级。 |
| D12 | 姓名与输入支持撇号等合法特殊字符（`the customer with an apostrophe in their last name`） | 检查姓名校验正则是否误拦截 `O'Brien`、连字符、空格，以及字符串拼接是否存在转义破坏。 | 无文本输入表单时标 `不适用`。 |
| D13 | 全字段支持 Emoji、重音符与 RTL 文本（`emoji, accents and right-to-left text in every field`） | 检查数据库字符集（如 MySQL `utf8mb4` 而非 `utf8`）、截断逻辑（不截断代理对）及前端布局对多字节/RTL 文本的处理。 | 纯数值内部服务可按实际标注。 |
| D14 | 金额用整数最小货币单位或定点数存储（`money stored as integers, because 0.1 + 0.2 doesn't equal 0.3 in floating point`） | 检查金额、价格、余额、税额在数据库列、API DTO 与计算代码中是否使用整数分（cents）或高精度 Decimal，严禁 `FLOAT`/`DOUBLE`/JS 二进制浮点直算。 | 无资金或金额字段时标 `不适用`。 |
| D15 | 多国币种、舍入与税务规则（`currency, rounding and tax rules for every country you sell into`） | 检查币种字段存储（含无小数币种如 JPY）、舍入模式（银行家舍入/向上取整）与各销售区域税率规则或专业计税服务集成。 | 仅免费产品或单一免税区业务标 `不适用`。 |
| D16 | 可演进的数据模型，扛得住第二个客户的“小改动”（`a data model that survives your second customer asking for "one small change"`） | 检查是否把单客户硬编码常量、枚举或一对一死绑定写进主表结构，评估多租户/多角色/多配置扩展成本。 | 一次性内部脚本可标 `不适用`。 |
| D17 | 关键写操作与支付支持幂等键（`idempotency keys, so a retried payment doesn't charge the card twice`） | 检查支付下单、扣款、发券、创建资源等非幂等接口是否要求并持久化 `Idempotency-Key` 及唯一约束防重复执行。 | 无资金或外部副作用写操作时按需裁剪。 |
| D18 | 防连续点击重复提交（`deduplication for the user who clicks submit four times`） | 检查前端提交按钮禁用态与后端请求去重/唯一键约束，防止连点产生多条重复订单或记录。 | 无用户提交操作时标 `不适用`。 |
| D19 | 深度分页依然可用（`pagination that still works on page 400`） | 检查列表接口是否限制单页最大 `limit`、是否存在大 `OFFSET` 性能退化，大数据集是否采用游标分页（cursor/keyset pagination）。 | 仅固定少量配置列表时标 `不适用`。 |
| D20 | 数据导出能力（`exports, because sooner or later every customer wants their data in a spreadsheet`） | 若业务涉及客户数据管理，检查导出是否流式分批（防 OOM）、防 CSV 公式注入（`=`, `+`, `-`, `@` 开头单元格）并校验导出权限。 | 明确无数据导出需求的场景标 `不适用`。 |
| D21 | 健壮的 CSV/数据导入（`imports that survive the CSV someone saved in 2009`） | 若支持导入，检查编码处理（BOM/GBK/Latin-1）、换行符（CRLF/LF）、引号转义、行级错误报告、体积限制与事务/幂等策略。 | 无导入功能时标 `不适用`。 |
| D22 | 数据保留期与合同约定自动清理（`retention rules, and code that deletes what your contract says you'll delete`） | 检查日志、审计记录、临时表与已注销用户数据是否有明确的保留策略及实际可执行的清理任务。 | 若依赖外部法务合同要求，仓库未见条款时标 `无法确认`。 |

---

## 域 3：应用安全、密钥与供应链（S01–S16）

**适用条件**：几乎所有准备上线的项目均适用；其中企业安全问卷、渗透测试等流程项按产品受众判定。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| S01 | 密钥绝不留在代码、仓库与 AI 对话历史中（`secrets out of the code, out of the repo and out of the AI chat history`） | 核查代码、配置文件、`.env*`、`.gitignore` 与 Git 历史提交是否曾落盘密钥/Token/私钥（报告只给位置与类型，严禁输出明文）。 | AI 历史对话记录仓库不可见，需在“无法确认”提醒人工核查。 |
| S02 | 轮换曾被 AI 粘贴进配置的密钥（`rotating every key the AI pasted into a config file last month`） | 若在代码或 Git 历史中发现任何曾提交的真实密钥/凭据，必须标记为需立即轮换；若无历史泄露则核查是否具备凭据轮换机制。 | 是否已在云端完成轮换无法仅凭代码确认，标 `无法确认`。 |
| S03 | 核验 AI 安装的每个依赖包真实存在且未被拼写劫持（`confirming every package the AI installed exists and is the one you meant`） | 审查 `package.json`/`requirements.txt`/`pyproject.toml`/`go.mod` 等依赖列表与锁文件，排查冷门、拼写相近（typosquatting/slopsquatting）或未经验证的包。 | 无第三方依赖时标 `不适用`。 |
| S04 | 依赖漏洞扫描（`dependency scanning, because the AI pulled in libraries nobody reviewed`） | 检查 CI 或仓库配置是否集成 `npm audit`/`pip-audit`/Dependabot/Renovate/Trivy/Snyk 等自动扫描与锁文件。 | 若在 GitHub 仓库设置中开启而未写配置文件，标 `无法确认`。 |
| S05 | 全用户输入点消毒与边界控制（`input sanitization everywhere a user can type`） | 检查富文本、Markdown 渲染、文件名、搜索词、Webhook 负载与动态模板是否过滤危险标签/路径遍历并限制长度。 | 无任何外部输入时标 `不适用`。 |
| S06 | 防御 SQL 注入、XSS、CSRF 及 OWASP 常见漏洞（`protection against SQL injection, XSS, CSRF and the rest of the OWASP list`） | 检查原始 SQL 拼接、`dangerouslySetInnerHTML`/`v-html`/模板未转义、Cookie `SameSite`/CSRF Token、SSRF（用户提供 URL 发起服务端请求）与开放重定向。 | 全栈与后端项目必查；纯静态页重点查 XSS 与外链安全。 |
| S07 | 文件上传扫描、限大小且不可执行（`file uploads that get scanned, size-limited and stored where they can't execute`） | 检查上传接口的体积上限、真实 MIME/魔数校验、随机化存储文件名、独立对象存储域与 `Content-Disposition: attachment`、恶意软件扫描策略。 | 无文件上传功能时标 `不适用`。 |
| S08 | 严格 CORS 规则，禁止全放开（`CORS rules that aren't "allow everything"`） | 检查 `Access-Control-Allow-Origin: *` 尤其是与 `Access-Control-Allow-Credentials: true` 或反射任意 `Origin` 头并存的高危配置。 | 无跨域 API 时按需裁剪。 |
| S09 | 全部响应携带安全头（`security headers on every response`） | 检查 `_headers`、Nginx/反向代理、框架中间件是否下发 HSTS、CSP、`X-Content-Type-Options: nosniff`、`Referrer-Policy`、`X-Frame-Options`/frame-ancestors。 | 若由外部 CDN/WAF 注入且仓库无配置，标 `无法确认`。 |
| S10 | 静态与传输中加密（`encryption at rest and in transit`） | 检查是否强制 HTTPS/TLS（含数据库连接 TLS、Cookie `Secure` 标志），以及敏感字段（如第三方密钥/证件号）应用层或存储层加密。 | 托管云盘/数据库默认落盘加密若无 IaC 定义，标 `无法确认`。 |
| S11 | 全员最小权限原则，含持有生产凭据的 AI Agent（`least-privilege access for everyone, including the AI agent holding production credentials`） | 检查数据库账号、云 IAM 策略、API Token 权限范围、CI/CD 令牌及 MCP/Agent 工具配置，排查过度宽泛的管理员/全库读写权限。 | 云端 IAM 人工配置部分标 `无法确认`。 |
| S12 | 操作日志记录“谁做了什么”且不泄露敏感信息（`logs that record who did what, without recording passwords, tokens or card numbers`） | 检查日志中间件与 `console.log`/`logger` 调用，排查直接打印完整 `req.body`、`req.headers`（含 `Authorization`/`Cookie`）、密码、Token 或卡号。 | 必查项。 |
| S13 | 企业安全评估前的渗透测试（`a penetration test before your enterprise customer's security team runs their own`） | 检查仓库是否存有安全测试记录或待验证高风险暴露面清单。 | 属外部安全活动，仓库内未见报告时标 `无法确认`；非企业级产品可标 `不适用`。 |
| S14 | 企业采购安全问卷答复与证据包（`answers to the security questionnaire every enterprise buyer sends, with evidence behind each one`） | 检查是否存在安全架构文档、控制措施证据索引。 | 非 B2B 企业销售标 `不适用`；B2B 项目若仓库无资料标 `无法确认`。 |
| S15 | 外部漏洞披露流程（`a disclosure process for the day a stranger emails you a vulnerability`） | 检查是否存在 `SECURITY.md`、`/.well-known/security.txt` 或明确的安全联系邮箱与响应流程。 | 内部私有小工具可标 `不适用`。 |
| S16 | 含生产权限笔记本电脑失窃应急预案（`a plan for the day a laptop with production access gets stolen`） | 检查是否存在凭据集中撤销脚本/手册、全盘加密与短期凭据策略，减少本机长期静态密钥依赖。 | 组织制度与 MDM 策略在仓库外，标 `无法确认`。 |

---

## 域 4：合规、隐私与审计（C01–C08）

**适用条件**：按产品受众与数据类型严格裁剪。个人免费无敏感数据工具跳过不适用合规框架，绝不强加负担。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| C01 | SOC 2（制度、证据与外部审计，非口头勾选）（`SOC 2, which means policies, evidence and an auditor, not a checkbox`） | 检查访问控制、变更审批（PR 保护）、日志留存等技术控制是否有代码/配置落地。 | 仅面向有此要求的 B2B 企业客户适用；审计与制度归 `无法确认`。 |
| C02 | 触及患者数据即触发 HIPAA（`HIPAA, the moment a single patient record touches your system`） | 检查是否采集、存储或传输医疗健康/患者信息（PHI），及对应的隔离、加密、访问审计与脱敏实现。 | 不涉及医疗健康数据标 `不适用`。 |
| C03 | 与所有接触敏感数据的供应商签 BAA（含 AI 模型商）（`a BAA with every vendor that touches that data, including your AI model provider`） | 盘点代码中调用的第三方 SDK、数据库、日志平台与 AI 模型 API 供应商列表，对照受监管数据流向。 | 不涉及 HIPAA/受监管医疗数据标 `不适用`；合同签署状态标 `无法确认`。 |
| C04 | 审计追踪同时记录“谁查看了记录”与“谁修改了记录”（`audit trails that show who viewed a record, not just who changed it`） | 检查敏感记录（医疗、金融、高敏企业数据）的读取接口与写接口是否均写审计日志。 | 非高敏受监管或企业合规场景可标 `不适用`。 |
| C05 | 最小化 PCI 范围，数据库严禁存银行卡号（`PCI scope, and card numbers kept out of your database`） | 检查支付集成是否使用 Stripe Elements/Checkout 等托管令牌化方案，核查 Schema 与日志中绝不出现卡号（PAN）、CVV。 | 无银行卡支付业务标 `不适用`。 |
| C06 | GDPR 删除请求穿透所有表、备份与日志（`GDPR deletion requests that reach every table, backup and log`） | 检查账号注销/数据删除逻辑是否级联清理关联表、对象存储、搜索索引、分析平台与队列任务，并记录备份过期与日志匿名化方案。 | 不面向欧盟个人数据且无删除义务时标 `不适用`；备份清理多为 `无法确认`。 |
| C07 | 合同约定的数据驻留区域（如仅限 EU）（`data residency for the customer whose contract says EU only`） | 检查数据库、对象存储、CDN 边缘节点、日志与第三方 API（含 AI 端点）区域配置是否写死或支持按租户选区。 | 无数据驻留要求标 `不适用`；未写入 IaC 的云区标 `无法确认`。 |
| C08 | 季度权限复核与签字确认（`quarterly access reviews someone signs off on`） | 检查成员权限导出机制或角色清单。 | 属组织运维流程，仓库内不可见时标 `无法确认`；单人项目标 `不适用`。 |
