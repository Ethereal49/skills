#!/usr/bin/env python3
"""Read-only DNS and DNSSEC inspector for Cloudflare onboarding via DoH JSON."""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


DEFAULT_RESOLVER = "https://cloudflare-dns.com/dns-query"
FALLBACK_RESOLVER = "https://dns.google/resolve"
DEFAULT_UA = "ShipDnsCheck/1.0"
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(?:\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))+$")

RCODE_NAMES = {
    0: "NOERROR",
    1: "FORMERR",
    2: "SERVFAIL",
    3: "NXDOMAIN",
    4: "NOTIMP",
    5: "REFUSED",
}


def normalize_domain(raw: str) -> str:
    cleaned = raw.strip().lower()
    if "://" in cleaned:
        cleaned = urllib.parse.urlsplit(cleaned).hostname or ""
    cleaned = cleaned.rstrip(".")
    if not DOMAIN_RE.fullmatch(cleaned):
        raise ValueError(f"无效的域名格式：{raw}")
    return cleaned


def doh_query(resolver: str, name: str, rrtype: str, timeout: int, user_agent: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"name": name, "type": rrtype})
    sep = "&" if "?" in resolver else "?"
    url = f"{resolver}{sep}{query}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/dns-json",
            "User-Agent": user_agent,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def query_with_fallback(
    resolvers: list[str],
    name: str,
    rrtype: str,
    timeout: int,
    user_agent: str,
) -> tuple[dict[str, Any], str]:
    last_error: Exception | None = None
    for resolver in resolvers:
        try:
            return doh_query(resolver, name, rrtype, timeout, user_agent), resolver
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as error:
            last_error = error
    raise RuntimeError(f"所有 DoH 解析器查询 {name} ({rrtype}) 均失败：{last_error}")


def extract_records(response: dict[str, Any], rrtype_code: int) -> list[dict[str, Any]]:
    answers = response.get("Answer") or []
    return [
        {"name": item.get("name", ""), "ttl": int(item.get("TTL", 0)), "data": str(item.get("data", "")).strip()}
        for item in answers
        if isinstance(item, dict) and item.get("type") == rrtype_code
    ]


def apex_candidates(domain: str) -> list[str]:
    """Return domain and parent suffixes down to 2 labels so subdomains still find their zone's NS/DS."""
    labels = domain.split(".")
    return [".".join(labels[i:]) for i in range(0, max(1, len(labels) - 1))]


def find_zone_ns_and_ds(
    resolvers: list[str],
    domain: str,
    timeout: int,
    user_agent: str,
) -> tuple[str, dict[str, Any], dict[str, Any], str]:
    zone = domain
    ns_resp: dict[str, Any] = {}
    used_resolver = resolvers[0]
    for candidate in apex_candidates(domain):
        ns_resp, used_resolver = query_with_fallback(resolvers, candidate, "NS", timeout, user_agent)
        if ns_resp.get("Status") == 2:
            zone = candidate
            break
        if extract_records(ns_resp, 2):
            zone = candidate
            break
    ds_resp, _ = query_with_fallback(resolvers, zone, "DS", timeout, user_agent)
    return zone, ns_resp, ds_resp, used_resolver


def inspect_domain(domain: str, resolvers: list[str], timeout: int, user_agent: str) -> dict[str, Any]:
    zone, ns_resp, ds_resp, used_resolver = find_zone_ns_and_ds(resolvers, domain, timeout, user_agent)
    mx_resp, _ = query_with_fallback(resolvers, zone, "MX", timeout, user_agent)
    a_resp, _ = query_with_fallback(resolvers, domain, "A", timeout, user_agent)
    aaaa_resp, _ = query_with_fallback(resolvers, domain, "AAAA", timeout, user_agent)
    cname_resp, _ = query_with_fallback(resolvers, domain, "CNAME", timeout, user_agent)

    ns_status = int(ns_resp.get("Status", -1))
    ds_status = int(ds_resp.get("Status", -1))
    ns_records = extract_records(ns_resp, 2)
    ds_records = extract_records(ds_resp, 43)
    mx_records = extract_records(mx_resp, 15)
    a_records = extract_records(a_resp, 1)
    aaaa_records = extract_records(aaaa_resp, 28)
    cname_records = extract_records(cname_resp, 5)

    ns_hosts = sorted(rec["data"].lower().rstrip(".") for rec in ns_records)
    ns_on_cloudflare = bool(ns_hosts) and all(host.endswith(".ns.cloudflare.com") for host in ns_hosts)
    has_ds = bool(ds_records)
    ds_max_ttl = max((rec["ttl"] for rec in ds_records), default=0)
    dnssec_validated = bool(ns_resp.get("AD")) and ns_status == 0
    servfail = (ns_status == 2) or (ds_status == 2)

    warnings: list[str] = []
    if servfail:
        warnings.append("检测到 SERVFAIL：常见原因为换 NS 前未删除旧 DNSSEC DS 记录或新 DS 配置错误")
    if not ns_on_cloudflare and has_ds:
        warnings.append(f"切换 NS 到 Cloudflare 前必须先在注册商删除旧 DS 记录，并等待旧缓存过期（当前 TTL 约 {ds_max_ttl} 秒）")
    if not ns_on_cloudflare and mx_records:
        warnings.append("检测到存量 MX 邮件记录：在 Cloudflare 添加站点后务必核对并保留原有 MX/SPF/DKIM/DMARC 记录")
    if ns_on_cloudflare and not has_ds:
        warnings.append("权威 NS 已指向 Cloudflare，但尚未检测到 DS 记录；若该 TLD 支持 DNSSEC，建议在 Cloudflare 启用并把新 DS 填回注册商")

    if servfail:
        next_action = "先在域名注册商移除错误或旧的 DNSSEC DS 记录并等待恢复，再核验 NS"
    elif not ns_on_cloudflare:
        if has_ds:
            next_action = "先在注册商删旧 DS 并等 TTL 过期，再在 Cloudflare 加站点（保留 MX/TXT）并替换 NS"
        else:
            next_action = "在 Cloudflare 添加站点（如有邮件先核对 MX/TXT），再将注册商 NS 替换为 Cloudflare 分配的两个地址"
    elif not has_ds:
        next_action = "NS 已切至 Cloudflare，确认控制台为 Active 后可按需启用 DNSSEC 并继续第 3 步托管配置"
    else:
        next_action = "权威 NS 已指向 Cloudflare 且已存在 DS 记录，可确认控制台 Active 并继续后续上线步骤"

    return {
        "domain": domain,
        "zone": zone,
        "resolver": used_resolver,
        "ns_status": RCODE_NAMES.get(ns_status, str(ns_status)),
        "ds_status": RCODE_NAMES.get(ds_status, str(ds_status)),
        "servfail": servfail,
        "nameservers": ns_hosts,
        "ns_on_cloudflare": ns_on_cloudflare,
        "has_ds_record": has_ds,
        "ds_max_ttl": ds_max_ttl,
        "ds_records": [rec["data"] for rec in ds_records],
        "dnssec_validated": dnssec_validated,
        "has_mx_records": bool(mx_records),
        "mx_records": [rec["data"] for rec in mx_records],
        "records": {
            "A": [rec["data"] for rec in a_records],
            "AAAA": [rec["data"] for rec in aaaa_records],
            "CNAME": [rec["data"] for rec in cname_records],
        },
        "ready_for_cloudflare_hosting": ns_on_cloudflare and not servfail,
        "warnings": warnings,
        "next_action": next_action,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="只读核验域名的权威 NS、DNSSEC DS 与存量 MX 状态")
    parser.add_argument("domain", help="要检查的域名（如 example.com 或 docs.example.com）")
    parser.add_argument("--expect-cloudflare", action="store_true", help="要求权威 NS 已全部指向 Cloudflare 且无 SERVFAIL，否则返回非 0")
    parser.add_argument("--require-dnssec", action="store_true", help="要求同时存在 DS 记录且 DNSSEC 校验通过（AD=true），否则返回非 0")
    parser.add_argument("--resolver", help="自定义 DoH JSON 查询地址（默认 Cloudflare DoH，失败回退 Google DoH）")
    parser.add_argument("--timeout", type=int, default=12, help="单次 DoH 查询超时秒数")
    parser.add_argument("--user-agent", default=DEFAULT_UA, help="自定义 User-Agent")
    parser.add_argument("--pretty", action="store_true", help="格式化输出 JSON")
    args = parser.parse_args(argv)

    try:
        domain = normalize_domain(args.domain)
    except ValueError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2

    resolvers = [args.resolver] if args.resolver else [DEFAULT_RESOLVER, FALLBACK_RESOLVER]
    try:
        report = inspect_domain(domain, resolvers, args.timeout, args.user_agent)
    except RuntimeError as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2

    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None))

    if report["servfail"]:
        return 1
    if args.expect_cloudflare and not report["ns_on_cloudflare"]:
        return 1
    if args.require_dnssec and not (report["has_ds_record"] and report["dnssec_validated"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
