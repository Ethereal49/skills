# 接入 Cloudflare DNS 与 DNSSEC 安全迁移

在第 1 步探测域名现状后、或在第 2 步把已购买域名接入 Cloudflare DNS 时读取本文件。若第 1 步确认域名权威 NS 已指向 Cloudflare 且状态为 Active，跳过换 NS 流程，仅核对 DNSSEC 与主域/`www` 入口策略。

## 1. 先查现状，禁止盲目换 NS

先运行内置只读脚本：

```bash
python3 <skill-dir>/scripts/check_dns.py <domain> --pretty
```

重点看三个信号：
- **`ns_on_cloudflare`**：若已为 `true`，说明权威 DNS 已在 Cloudflare，直接跳到第 4 节复核 DNSSEC 与入口规划。
- **`has_ds_record` 与 `ds_max_ttl`**：若注册商目前启用了旧 DNSSEC（上级区存在 DS 记录），**严禁直接更换 Nameservers**——换 NS 后旧 DS 与 Cloudflare 侧密钥不匹配，全网支持 DNSSEC 校验的解析器会立刻返回 `SERVFAIL` 导致域名不可达。
- **`has_mx_records`**：若域名已有企业邮箱或收信服务（存在 MX / SPF / DKIM / DMARC 记录），更换 NS 前必须在 Cloudflare 完整导入并核对这些记录，否则切换瞬间会切断收发邮件。

> **特殊情况**：如果域名原本就是在 **Cloudflare Registrar** 购买的，权威 DNS 默认就在 Cloudflare，无需修改 NS，直接跳到第 4 节核对 DNSSEC 与入口规则。

## 2. 无中断接入安全顺序

按以下顺序推进，**不可颠倒第 1～4 步**：

1. **移除旧 DNSSEC（仅当 `has_ds_record: true` 时）**
   - 在域名注册商控制台（如 Spaceship、Porkbun、Namecheap、GoDaddy 等）删除现有 DNSSEC DS 记录（或关闭 DNSSEC）。
   - 等待旧 DS 记录缓存过期（参考 `ds_max_ttl` 秒数；若刚删除不久，可用 `check_dns.py <domain>` 确认 `has_ds_record` 变为 `false` 后再继续）。
   - 若 `has_ds_record` 本来就是 `false`，直接进入下一步，不必空等。
2. **在 Cloudflare 添加站点（Zone）并导入存量记录**
   - **API/CLI 方式**（若已具备 Cloudflare Zone 写权限令牌且获用户确认）：通过 Cloudflare API `POST /client/v4/zones` 创建站点并读取返回的 `name_servers`。
   - **控制台方式**（最常用，或令牌无 Zone 创建权限时）：进入 Cloudflare 控制台「添加域（Add a domain）」→ 输入根域名（如 `example.com`，不填子域）→ 选择免费 DNS 套餐（Free Plan 即可满足权威 DNS 与 DNSSEC）。
   - **核对存量记录**：检查 Cloudflare 自动扫描到的记录；若原域名有邮箱（MX、TXT 含 SPF/DKIM/DMARC）或其他线上子域（A/AAAA/CNAME），务必核对齐全、把仅用于邮件的记录设为 **DNS only（灰云）**，避免代理破坏邮件协议。
3. **在域名注册商替换 Nameservers**
   - 记录 Cloudflare 分配的 2 个权威名称服务器（例如 `xxx.ns.cloudflare.com`、`yyy.ns.cloudflare.com`）。
   - 前往域名注册商控制台的域名 DNS / Nameservers 设置，切换为自定义 Nameservers，填入这 2 个地址并保存。
   - **并行提示**：等待 NS 传播期间（通常几分钟到数小时），可以同步执行第 3 步的本地配置准备（`wrangler.jsonc`、门禁脚本、`_headers`），但**在域名确认 Active 之前不执行第 5 步正式部署与证书验收**。
4. **只读核验接管生效**
   - 运行：
     ```bash
     python3 <skill-dir>/scripts/check_dns.py <domain> --expect-cloudflare --pretty
     ```
   - 确认输出 `ns_on_cloudflare: true` 且退出码为 0，同时确认 Cloudflare 控制台站点状态已变为 **Active**。

## 3. 接管后启用新 DNSSEC（按 TLD 支持情况）

1. 在 Cloudflare 控制台进入该站点「DNS → 设置（Settings）→ DNSSEC」，点击启用（或通过 Cloudflare API 启用），获取新生成的 **DS 记录参数**（Key Tag、Algorithm、Digest Type、Digest）。
2. 前往域名注册商控制台的 DNSSEC 管理页，登记这套新 DS 记录并保存。
3. 等待片刻后再次运行 `check_dns.py <domain> --expect-cloudflare --pretty`，确认 `has_ds_record: true` 且 `dnssec_validated: true`（AD 标记为真，解析无 `SERVFAIL`）。
4. **失效边界**：少数顶级域（TLD）或注册商不支持自定义 DS 记录；遇到时如实记录并跳过 DNSSEC，不阻断后续上线。

## 4. 主域名与 `www` 入口规划

在进入第 3 步写 `wrangler.jsonc` 前先明确入口拓扑：

- **根域公开网站（如 `example.com`）**：
  - 确定 `https://example.com` 为唯一主地址（避免裸域与 `www` 内容重复分散搜索权重和浏览器本地存储）；
  - 将 `www.example.com` 通过 Cloudflare Workers 自定义域或 Redirect Rule（Single Redirects）做 **301 永久重定向**到 `https://example.com`（勾选保留路径与查询参数）；
  - 如使用 Redirect Rule 跳转 `www`，确保 DNS 中存在一条已开启橙云代理（Proxied）的占位记录（如 `AAAA www -> 100::`），规则才会生效。
- **二级子域或纯 API 站点（如 `docs.example.com`、`api.example.com`）**：
  - 直接绑定子域本身，通常跳过 `www.<subdomain>` 跳转。

## 5. 常见接入故障速查

| 症状 | 常见原因 | 处理方式 |
| --- | --- | --- |
| 换 NS 后 `check_dns.py` 报 `SERVFAIL` | 换 NS 前未删旧 DNSSEC DS，或新 DS 填错字段 | 立刻去注册商删除错误/旧 DS 记录，待 TTL 过期恢复后再重填 Cloudflare 提供的正确 DS |
| 超过 1 小时仍未 Active | 注册商仍残留第 3 个旧 NS，或拼写错误，或存在域名转移锁 | 在注册商核对只保留 Cloudflare 给出的 2 个 NS，无多余条目 |
| 接入后网站能开但收不到邮件 | 未导入原有 MX/TXT，或误将 mail 子域开了橙云代理 | 补齐原有 MX/SPF/DKIM/DMARC，邮件相关 A/CNAME 切回灰云（DNS only） |

## 6. 域名邮箱与防冒用（第 2 步第 6 项）

先看现状：`dig +short MX <domain>`、`dig +short TXT <domain>`（找 `v=spf1`）、`dig +short TXT _dmarc.<domain>`。再按用户要不要收信二选一。

### 要收信：Cloudflare Email Routing

1. 控制台「域名 → 电子邮件 → 电子邮件路由」启用。Cloudflare 自动加三条 MX（`route1/2/3.mx.cloudflare.net`）和 SPF `v=spf1 include:_spf.mx.cloudflare.net ~all`，都是灰云。已有 null MX 或其他邮件服务的 MX 时先删掉，不要两套并存。
2. 「目标地址」填用户的个人邮箱。目标地址是账户级的：同一账户的其他域名已验证过就直接选；没验证过，用户要在自己的邮箱点一次验证链接。
3. 「自定义地址」加 `hello@<domain>` 之类的地址，动作选转发到上面的目标地址。是否开「全部捕获」由用户定（开了会收到更多垃圾信）。
4. DMARC：控制台「电子邮件 → DMARC 管理」启用，它会给出带 Cloudflare 报告地址的 `_dmarc` 记录。域名只收不发时直接用 `p=reject`：`v=DMARC1; p=reject; rua=mailto:<Cloudflare 给的地址>`。以后要从域名发信（接发信服务并配 DKIM），先改成 `p=none` 观察报告，SPF、DKIM 都对齐后再回到 `reject`。
5. 验收：`dig` 看到 MX、SPF、DMARC；从另一个外部邮箱给 `hello@<domain>` 发一封测试信，确认转发到了目标邮箱（垃圾箱也看一下）。

Email Routing 只收信。要用域名发信，另接发信服务，按它的说明加 DKIM 和 SPF `include`。

### 不收也不发：防冒用三条记录

- `MX 0 .`（null MX，RFC 7505）：告诉对方本域名不收信。
- 根域 TXT `v=spf1 -all`：本域名不发信。
- `_dmarc` TXT `v=DMARC1; p=reject;`（想看报告时加 `rua=`）：冒用本域名的信直接拒收。

三条都是 DNS only，不影响网站。改完用 `dig` 核对。
