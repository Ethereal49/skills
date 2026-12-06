# Ethereal49 Skills

遵循 **Agent Skills 开放标准**的跨 Agent 通用技能集，兼容 **Claude Code**、**Codex**、**Antigravity (AGY)**、**Pi** 及其他支持 Agent Skills 的客户端，不依赖单一客户端专属扩展字段或触发语法。

## Skills

| Skill | 解决的问题 | 适用边界 |
| --- | --- | --- |
| [`ship`](skills/ship/SKILL.md) | 面向**本地 Demo 已写好且已买好域名**的项目，按实际形态与域名现状裁剪并推进从**接入 Cloudflare DNS 与无中断 DNSSEC 迁移**到**托管配置与 CI/CD 门禁、HTTPS/安全头/费用硬上限与限流、首次部署与公网真实验收、统计与 SEO 收尾、持续外部巡检与回退**的全流程。 | 覆盖买好域名后的全部 Cloudflare DNS 接入、发布上线与持续运维；不处理买域名本身、业务功能开发或非 Cloudflare 平台部署。 |

## 安装

### 通用一键安装（推荐）

使用 `skills` CLI 安装到本机已配置的 Agent 客户端（支持 Claude Code、Codex、Antigravity、Pi 等）：

```bash
npx -y skills add Ethereal49/skills -g --all
```

只安装 `ship`：

```bash
npx -y skills add Ethereal49/skills --skill ship -g
```

### 手动安装（按客户端目录）

将仓库中的 `skills/ship` 目录复制到对应客户端的全局或项目级 skills 目录即可：

- **通用 / Codex / Antigravity**：`~/.agents/skills/ship` 或项目 `.agents/skills/ship`
- **Claude Code**：`~/.claude/skills/ship` 或项目 `.claude/skills/ship`
- **Pi**：`~/.pi/agent/skills/ship`

## 使用示例

安装后，在任意目标项目中直接用自然语言触发（无需绑定特定斜杠或前缀符号）：

- “Demo 写好了，域名刚买好准备接入 Cloudflare 上线，用 ship 带我走完整流程。”
- “用 ship 给这个已接好 Cloudflare DNS 的 Workers + D1 API 补齐门禁、安全防线、外网验收和外部巡检。”

## 运行依赖

- 支持 Agent Skills 标准的任意 AI 编码客户端（Claude Code / Codex / Antigravity / Pi 等）
- **Python 3**（用于运行零第三方依赖的只读脚本：`inspect_project.py`、`check_dns.py`、`smoke_check.py`）
- **可选 CLI**：`wrangler`、`gh`、`node`（用于获确认后的自动化配置与部署；缺少时自动降级为精确控制台步骤）

## 隐私与安全说明

- `ship` 对所有远端写操作、Secrets 写入、计费限额修改、Git 推送与生产部署均设明确确认闸门；
- 本仓库仅包含运行 Skill 所需的指令、参考文档与只读脚本，不包含任何密钥、本机路径或私有评测材料。
