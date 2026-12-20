# Ethereal49 Skills

遵循 **Agent Skills 开放标准**的跨 Agent 通用技能集，兼容 **Claude Code**、**Codex**、**Antigravity (AGY)**、**Pi** 及其他支持 Agent Skills 的客户端，不依赖单一客户端专属扩展字段或触发语法。

## Skills

| Skill | 解决的问题 | 适用边界 |
| --- | --- | --- |
| [`ship`](skills/ship/SKILL.md) | 面向**本地 Demo 已写好且已买好域名**的项目，按实际形态与域名现状裁剪并推进从**接入 Cloudflare DNS 与无中断 DNSSEC 迁移**到**托管配置与 CI/CD 门禁、HTTPS/安全头/费用硬上限与限流、首次部署与公网真实验收、统计与 SEO 收尾、持续外部巡检与回退**的全流程。 | 覆盖买好域名后的全部 Cloudflare DNS 接入、发布上线与持续运维；不处理买域名本身、业务功能开发或非 Cloudflare 平台部署。 |
| [`ship-check`](skills/ship-check/SKILL.md) | 面向准备上线或演进中的软件项目（含 AI 辅助生成的原型与应用），先读取真实代码与配置建立产品画像并裁剪不适用项，再对照覆盖认证授权、数据完整性、安全合规、基础设施、可观测性、测试、计费、集成、AI 治理、前端韧性、代码健康与责任归属的 160 项清单逐域检查，基于代码证据按严重度输出 **Top 10 优先修复清单**与**无法确认清单**。 | 默认严格只读不改代码，获用户确认后再逐项修复；不执行云平台实际部署（Cloudflare 上线请使用 `ship`），也不替代正式法务或第三方渗透测试。 |
| [`multi-model-workflow`](skills/multi-model-workflow/SKILL.md) | 面向**跨多个文件或模块的非简单代码改动**，让多个本机 AI 编码代理分工协作：开工前与用户确认分工方式（单人做完 / 按功能切片 / 按前后端拆）及每个角色的模型、effort/thinking 和替补；方案者出方案、协调者评估；实现者在 git worktree 中实现，后端按复杂度交给 `pi`（简单）或 Codex（复杂）；独立新开的检查者只读审查整体改动并复核；协调者收尾合并。任一代理（Claude Code、Codex、Antigravity）都可以做协调者，所有代理通过 herdr（`hc`）通信，并用 `mmw-check.py` 机械核对每个代理改了什么。 | 只读角色只给只读权限，实现者才给完全访问；非前端小改动也直接交给 `pi`（不走完整多角色流程），前端小改动、文档、调查和问答由协调者直接做；依赖本机已安装并登录的 `hc`、`codex`、`agy`、`claude` 或 `pi`。 |

## 安装

### 通用一键安装（推荐）

使用 `skills` CLI 安装到本机已配置的 Agent 客户端（支持 Claude Code、Codex、Antigravity、Pi 等）：

```bash
npx -y skills add Ethereal49/skills -g --all
```

按需安装单个 Skill：

```bash
npx -y skills add Ethereal49/skills --skill ship -g
npx -y skills add Ethereal49/skills --skill ship-check -g
npx -y skills add Ethereal49/skills --skill multi-model-workflow -g
```

### 手动安装（按客户端目录）

将仓库中的 `skills/<skill-name>` 目录（如 `skills/ship`、`skills/ship-check`、`skills/multi-model-workflow`）复制到对应客户端的全局或项目级 skills 目录即可：

- **通用 / Codex / Antigravity**：`~/.agents/skills/<skill-name>` 或项目 `.agents/skills/<skill-name>`
- **Claude Code**：`~/.claude/skills/<skill-name>` 或项目 `.claude/skills/<skill-name>`
- **Pi**：`~/.pi/agent/skills/<skill-name>`

## 使用示例

安装后，在任意目标项目中直接用自然语言触发（无需绑定特定斜杠或前缀符号）：

- “Demo 写好了，域名刚买好准备接入 Cloudflare 上线，用 ship 带我走完整流程。”
- “用 ship 给这个已接好 Cloudflare DNS 的 Workers + D1 API 补齐门禁、安全防线、外网验收和外部巡检。”
- “用 ship-check 当我的软件工程审查员，先读真实代码和配置，给我列出最值得修复的 Top 10 风险，先不要改代码。”
- “这个功能前后端都要改，用 multi-model-workflow 让 Codex 写后端、我来写前端，最后让 Codex 只读审一遍。”

## 运行依赖

- 支持 Agent Skills 标准的任意 AI 编码客户端（Claude Code / Codex / Antigravity / Pi 等）
- **Python 3**（用于运行零第三方依赖的只读脚本：`ship` 的 `inspect_project.py` / `check_dns.py` / `smoke_check.py`，`ship-check` 的 `scan_repo.py`，以及 `multi-model-workflow` 的 `mmw-check.py`）
- **可选 CLI**：`wrangler`、`gh`、`node`（用于 `ship` 获确认后的自动化配置与部署；缺少时自动降级为精确控制台步骤）
- **`multi-model-workflow` 需要**：`git`、herdr 的 `hc`，以及要参与协作的代理 CLI（`codex`、`agy`、`claude`、`pi` 中的至少一个，已登录）

## 隐私与安全说明

- `ship` 对所有远端写操作、Secrets 写入、计费限额修改、Git 推送与生产部署均设明确确认闸门；
- `ship-check` 默认只读不修改任何项目文件，扫描到疑似密钥时仅报告路径、行号与凭据类型，不打印明文值；
- `multi-model-workflow` 开工前必须由用户确认模型分配；方案者与检查者以只读权限启动，只有实现者以完全访问权限在各自的 git worktree 中工作，协调者用 `mmw-check.py` 核对越界改动后才提交；部署仍需用户确认；
- 本仓库仅包含运行 Skill 所需的指令、参考文档与只读脚本，不包含任何密钥、本机路径或私有评测材料。
