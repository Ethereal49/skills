# 审查清单（域 10–13）：AI 治理、前端韧性、代码健康与责任归属

按第 1 步生成的**产品画像**逐域判断是否适用。注意：域 13（人员与责任归属）属于代码之外的工程现实，通常应明确归入报告的**无法确认清单（需团队/负责人核实）**，帮助用户看见“代码跑起来之后谁来兜底”。

---

## 域 10：AI 与模型集成治理（M01–M08）

**适用条件**：仅当项目调用大语言模型、向量检索、外部 AI API 或内置自主 Agent 时适用。不含 AI 功能的项目直接跳过本域。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| M01 | 全入口防提示注入（`protection against prompt injection in every field that reaches the model`） | 检查用户文本、上传文档、网页抓取内容、数据库记录拼接进 Prompt 的方式：是否与系统指令结构化隔离、限制工具调用权限、对模型输出做 Schema 校验而非直接执行。 | 无模型输入时标 `不适用`。 |
| M02 | 禁止把受保护客户/患者数据发往外部模型（`customer and patient data kept out of prompts that leave your network`） | 检查发往外部模型 API 前的字段白名单与 PII/PHI 脱敏机制，以及是否配置供应商零数据留存（ZDR）/不用于训练协议。 | 协议条款与 ZDR 控制台开关需在“无法确认”注明人工核实。 |
| M03 | 单客户模型消费上限（`a model spend cap per customer, so one heavy user can't run up your bill`） | 检查是否按用户/租户统计 Token 或费用配额、限制单次 `max_tokens` 与最大工具循环步数，防止重度用户或恶意循环刷爆账单。 | 无外部按量计费模型调用时标 `不适用`。 |
| M04 | 自动化模型评测 Evals（`evals, so you find out when a model update makes your answers worse`） | 检查仓库是否存在评测数据集、自动化评分脚本或回归评测流程，用于发现模型/提示词变更导致的质量退化。 | 无模型质量依赖时标 `不适用`。 |
| M05 | 模型供应商故障降级方案（`a fallback for the afternoon your model provider goes down`） | 检查模型调用超时设置、限流/5xx 重试、备用模型/备用提供商切换或功能优雅降级（不拖垮整站）。 | 仅非关键可选 AI 辅助且已做优雅隐藏时按实际判定。 |
| M06 | 模型废弃下线迁移预案（`a migration plan for the day your model gets deprecated`） | 检查模型名称是否集中配置（环境变量/配置表而非散落硬编码）、是否隔离供应商专属参数与结构化输出适配层。 | 无模型调用标 `不适用`。 |
| M07 | 可排障且合规的提示与输出日志（`prompt and output logs for debugging, minus whatever you're not allowed to keep`） | 检查模型请求耗时、Token 消耗、错误码与脱敏后的调试追踪日志，同时确认不违规留存敏感隐私。 | 确认留存期与隐私条款一致性。 |
| M08 | AI 不可逆动作的人工审批闸门（`a human approval step for anything the AI does that can't be undone`） | 检查 AI/Agent 能否调用删除数据、发外部邮件/消息、付款、改权限或发生产部署等不可逆工具；凡涉及不可逆动作必须存在显式人工确认或双人审批拦截。 | 仅只读问答/草稿生成且无副作用工具调用时标 `不适用`。 |

---

## 域 11：前端韧性、交互边界与多语言（U01–U10）

**适用条件**：项目包含 Web、移动端或桌面端用户界面。纯后端 API / CLI 工具跳过本域（其中 U05 错误可读性可转用于 API 错误响应检查）。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| U01 | 弱网环境（酒店 Wi-Fi）可快速加载（`pages that load on hotel wifi`） | 检查首屏 JS/CSS 打包体积、未压缩大图、代码分割（lazy loading）、关键字体策略与非必要同步阻塞请求。 | 纯 API 服务标 `不适用`。 |
| U02 | 每个界面具备空态、加载态与错误态（`empty states, loading states and error states on every screen`） | 检查列表、详情与异步面板是否均处理 `loading`、`empty`、`error`（含 Error Boundary），排查数据为空或接口失败时白屏/卡死。 | 纯静态无动态数据页仅核对错误页。 |
| U03 | 客户可照着行动的错误提示（`error messages a customer can act on, instead of "something went wrong"`） | 检查全局与表单错误处理文案，排查笼统的 `"Something went wrong"` 或直接把底层堆栈/数据库报错暴露给终端用户。 | API 项目同样适用错误码与可操作提示检查。 |
| U04 | 单字段校验失败时保留用户已填内容（`forms that keep what people typed when one field fails validation`） | 检查表单提交失败（前端或后端返回 400/422）后是否保留用户输入状态，避免整页刷新或重置清空长表单。 | 无表单交互标 `不适用`。 |
| U05 | 邮件在主流客户端正常渲染（`emails that render in every mail client your customers use`） | 检查邮件模板（MJML/React Email/HTML）是否使用表格兼容布局、内联样式、纯文本回退版本（`text/plain`）与明确发件人。 | 不发送 HTML 邮件标 `不适用`；跨客户端真实显示需标 `无法确认`。 |
| U06 | 用户可自主关闭的通知设置（`notifications people can turn off`） | 检查邮件、推送或站内非安全类通知是否提供退订链接（`List-Unsubscribe`）或通知偏好开关并在发信前校验。 | 不发非必要通知标 `不适用`。 |
| U07 | 撤销能力 Undo（`undo`） | 检查破坏性或高频编辑操作（批量删除、移动、归档、画布/文档编辑）是否提供撤销、回收站或二次确认保护。 | 纯只读展示站标 `不适用`。 |
| U08 | 键盘导航与屏幕阅读器支持（`keyboard navigation and screen reader support`） | 检查交互控件是否使用原生 `<button>`/`<a>`、弹窗焦点管理与 `Esc` 关闭、可见焦点样式、`aria-label` 与表单关联标签。 | 纯 API 项目标 `不适用`。 |
| U09 | 多语言翻译及本地化日期与数字格式（`translations, with dates and numbers formatted for each locale`） | 若面向多语言/跨地区用户，检查硬编码文案、`Intl.DateTimeFormat`/`Intl.NumberFormat` 使用与复数/币种本地化。 | 明确只服务单一语言与地区的产品标 `不适用`。 |
| U10 | 符合直觉的浏览器后退按钮行为（`a back button that does what people expect`） | 检查筛选条件、分页、标签页、弹窗与登录跳转是否合理同步 URL 历史记录，避免点击后退回到错误状态、丢失上下文或陷入重定向死循环。 | 非浏览器应用按对应返回导航检查。 |

---

## 域 12：代码质量、运维工具、法务与组织可持续性（E01–E16）

**适用条件**：所有持续维护的软件项目适用；运营后台、客服工具、对外法务条款按产品商业阶段裁剪。

| ID | 清单原文与中文含义 | 代码与配置核查点 | 跳过 / 无法确认边界 |
| --- | --- | --- | --- |
| E01 | 人类工程师可读懂的代码（`code a human can read`） | 检查核心模块职责划分、命名清晰度、过度嵌套、重复拷贝粘贴逻辑与隐藏副作用。 | 必查项。 |
| E02 | 每次变更经过代码审查（`code review on every change`） | 检查是否存在 `CODEOWNERS`、PR 模板、分支保护说明或协作记录。 | GitHub 分支保护规则仓库内不可见，标 `无法确认`；单人开发标注单人自审风险。 |
| E03 | 清晰的分支协作策略（`a branching strategy, so two people can work without overwriting each other`） | 检查 Git 历史与贡献文档是否避免多人直接强推 `main`，是否具备清晰的分支/PR 与合并规范。 | 仅个人临时原型可标 P3；团队协作必查。 |
| E04 | 定期（按月）依赖升级机制（`monthly dependency upgrades, so you're never two major versions behind`） | 检查是否配置 Dependabot/Renovate 等定期更新配置，以及当前核心依赖是否已落后多个主版本。 | 依赖外部配置未入库时标 `无法确认`。 |
| E05 | 框架在安全支持截止（EOL）前升级（`framework upgrades before the old version stops getting security patches`） | 检查运行时（Node/Python/Go 等）与核心框架版本是否已接近或超出官方安全维护周期（EOL）。 | 必查项。 |
| E06 | 清理 AI 前几次尝试遗留的死代码（`deleting the dead code the AI left behind from its first three attempts`） | 查找未被任何入口引用的旧组件、废弃接口、重复工具函数、注释掉的大段代码与遗留备份文件（如 `*.bak`/`*_old`/`v2` 并存）。 | 必查项。 |
| E07 | 拆分 AI 不断追加出来的 2000 行巨型文件（`splitting up the 2,000-line file the AI kept appending to`） | 结合 `scan_repo.py` 的超大文件清单，审查超过 800–1000 行的高耦合单文件，评估变更爆炸半径与测试难度。 | 排除自动生成文件（如锁文件、OpenAPI 生成产物）。 |
| E08 | 记录架构决策及其原因（`architecture decisions written down, with the reasons`） | 检查是否存在 `docs/adr/`、架构说明或关键权衡文档，而不只有“怎么跑”。 | 早期单人小工具可标 P3 或 `不适用`。 |
| E09 | 新工程师一小时内可在本地跑起来的 README（`a README that gets a new engineer running locally in under an hour`） | 审查 `README.md` 与 `.env.example`：是否写清前置依赖、环境变量说明、数据库初始化、本地启动与测试命令，且与当前代码一致。 | 必查项。 |
| E10 | 面向接手者的维护文档（`documentation for whoever inherits this`） | 检查部署拓扑、外部依赖清单、定时任务、核心数据流与常见故障入口是否有文档可循。 | 必查项。 |
| E11 | 面向运营团队的管理后台（`an admin panel for your ops team`） | 若有真实外部付费/活跃客户，检查日常审核、封禁、退款、配额调整是否无需工程师直连生产数据库手改 SQL。 | 无运营场景的个人工具标 `不适用`。 |
| E12 | 客服与客户成功排障工具（`support tooling, so customer success can answer questions without pinging engineering`） | 检查只读查询客户状态、账单、操作日志、任务失败原因的受控工具，避免客服每次查单都找研发。 | 无独立客服/客户成功角色时标 `不适用`。 |
| E13 | 面向客户的更新日志 Changelog（`a changelog customers can read`） | 检查是否存在公开 Changelog 页面或发布说明流程。 | 内部工具或未公开发布项目标 `不适用`。 |
| E14 | 服务条款与隐私政策与代码真实行为一致（`terms and a privacy policy that match what the code does`） | 对照站点条款/隐私页与代码实际采集的 Cookie、埋点分析、第三方数据共享（含 AI 模型商）及留存行为，检查是否矛盾或缺失。 | 内部非公开工具标 `不适用`；法务充分性标 `无法确认`。 |
| E15 | 所有账号、域名与仓库归属公司主体而非原型个人（`every account, domain and repo in the company's name, not the name of whoever built the prototype`） | 检查仓库 `origin` 归属、包发布者、配置中的项目/账号名是否绑在个人名下。 | 域名、云账号与支付商户主体无法仅凭代码核实，标 `无法确认`；纯个人项目标 `不适用`。 |
| E16 | 巴士系数大于 1（`a bus factor higher than one`） | 参考 Git 贡献者集中度与文档完备度，评估关键知识、凭据与发布权是否全部系于一人。 | 纯个人业余项目标 `不适用`；团队/商业项目必提示并标 `无法确认`。 |

---

## 域 13：人员与责任归属（H01–H13）

**审查定位**：即使上述 147 项技术与工程条目全部落位，持续稳定运行仍依赖明确的工程角色与责任人。代码仓库只能提供间接线索（如贡献者数量、测试、文档与 CI 门禁），本域条目默认归入报告的**无法确认清单（人员与责任归属）**，按产品规模裁剪后交由用户确认责任人。

| ID | 清单原文与中文含义 | 对应角色 | 结合代码的核实问题 |
| --- | --- | --- | --- |
| H01 | 上线前逐行审读 AI 编写的代码（`reading every line the AI wrote before it ships`） | 资深工程师（Senior Engineer） | 本次改动与历史核心模块是否有人逐行审读并理解其边界？ |
| H02 | 在第二个客户把它撑破前把数据模型设计对（`designing the data model before your second customer breaks it`） | 后端工程师（Backend Engineer） | 当前 Schema 与迁移是否经过熟悉业务演进的后端工程师把关？ |
| H03 | 解释为何 AI 修一个 Bug 又引入两个新 Bug（`explaining why the AI's fix for one bug created two new ones`） | 资深工程师（Senior Engineer） | 当系统出现级联回归时，是否有人能独立看懂全链路根因？ |
| H04 | 负责部署、回滚、服务器与云账单（`deploys, rollbacks, servers and the cloud bill`） | 运维/DevOps 工程师 | 谁持有生产发布/回滚权限并定期巡检云账单与配额？ |
| H05 | 凌晨三点支付中断时响应告警（`answering the page at 3am when payments stop`） | 值班负责人（On-Call） | 若核心链路（如支付/登录）半夜故障，谁会收到告警并能立即处置？ |
| H06 | 漏洞公开当周及时修补框架（`patching the framework the week a vulnerability goes public`） | 安全负责人（Security） | 谁跟踪核心框架与依赖的 CVE 并在披露当周完成升级验证？ |
| H07 | 向审计员讲清患者/敏感数据流向（`walking an auditor through how patient data moves`） | 安全与合规负责人 | 仅受监管/企业合规产品适用：谁能出具并讲解完整数据流图与控制证据？ |
| H08 | 独立验证 AI 声称已测试过的功能（`testing what the AI says it tested`） | 测试工程师（QA） | 谁在真实环境验证关键路径，而不只信任 AI 自称“测试通过”？ |
| H09 | 在线数据库执行迁移且不丢一行数据（`running a migration on a live database without losing a row`） | 后端工程师（Backend Engineer） | 谁负责评估锁表风险、先备后迁并在生产库执行高风险迁移？ |
| H10 | 拒绝会破坏另外三个功能的新需求（`saying no to the feature that breaks three others`） | 技术负责人（Tech Lead） | 谁负责架构把关，阻止为了短期功能而破坏既有核心契约？ |
| H11 | 把“在我电脑上能跑”变成“所有客户同时能稳定跑”（`turning "works on my laptop" into "works for every customer at once"`） | 架构师（Architect） | 谁对并发、隔离、缓存一致性、限流与容量边界负责？ |
| H12 | 当写代码的 AI 自己修不好时接手排障（`debugging the code when the AI that wrote it can't`） | 资深工程师（Senior Engineer） | 当 AI 陷入反复打补丁死循环时，谁能脱离 AI 直接定位并根治？ |
| H13 | 一年后仍记得当初为何这样设计（`remembering why it's built this way, a year from now`） | 长期维护者 / ADR 文档 | 人员变动或一年后回头看，是否有人或文档能说清关键取舍与历史上下文？ |
